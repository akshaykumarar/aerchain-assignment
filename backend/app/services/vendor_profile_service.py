"""Org-wide vendor memory, behavioral persona, rough-to-clean feedback notes & quote ledger.

Non-negotiables:
- Vendors, internal notes, categories, catalog items, and quote history belong to the
  ENTIRE organization — never deleted when an individual RFx is soft-deleted.
- Untrusted vendor documents/emails NEVER write to this module. Only buyer-authored
  inputs flow here.
- Rough buyer notes are preserved verbatim; every edit/clean appends an immutable row to
  `vendor_note_revisions`.
- AI note cleaning uses ZERO tools and strict Pydantic JSON schema. Fields not explicitly
  stated in the rough note remain None (never invented).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.tools.openai_client import call_structured, resolve_models

CLEAN_NOTE_SYSTEM_PROMPT = """You are an experienced procurement operations analyst cleaning a buyer's rough internal vendor note into structured vendor profile attributes.
Rules:
- Read the buyer's note carefully. Extract ONLY facts explicitly stated or unmistakably implied in the note. NEVER guess or invent values that are not mentioned — leave unmentioned fields null.
- Produce a concise, crisp, plain-English cleaned_summary suitable for a category manager scanning a vendor card.
- Normalize shipping_responsibility to one of: vendor_delivered | buyer_ex_works | fob_port | cif_port | shared | null.
- Normalize typical_tax_basis to one of: ex_tax | inclusive | null.
- Normalize default_currency to a 3-letter ISO code (e.g. INR, USD, EUR) if stated, else null.
- Extract origin_city, origin_state, origin_country (2-letter code like IN, CN, DE, US) only if mentioned.
- Extract typical_lead_time_days and typical_credit_days as integers only if mentioned.
- Extract typical_toll_duty_pct or typical_toll_duty_fixed_inr as numeric strings only if explicitly stated.
- Keep quirks, strengths, and watchouts short and actionable. Never perform arithmetic.
"""


class CleanedVendorNotePayload(BaseModel):
    """Strict structured output from zero-tool AI cleaning of a rough buyer vendor note."""

    cleaned_summary: str
    default_currency: str | None = None
    shipping_responsibility: str | None = None
    includes_shipping_usually: bool | None = None
    origin_city: str | None = None
    origin_state: str | None = None
    origin_country: str | None = None
    typical_lead_time_days: int | None = None
    typical_credit_days: int | None = None
    typical_tax_basis: str | None = None
    requires_tolls_or_duties: bool | None = None
    typical_toll_duty_pct: str | None = None
    typical_toll_duty_fixed_inr: str | None = None
    quirks: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    watchouts: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


_VALID_SHIPPING = {"unknown", "vendor_delivered", "buyer_ex_works", "fob_port", "cif_port", "shared"}
_VALID_TAX = {"unknown", "ex_tax", "inclusive"}
_VALID_QUOTE_KINDS = {"last_awarded", "last_quoted", "contract_active", "imported_benchmark"}


def _ser(val: Any) -> Any:
    if isinstance(val, Decimal):
        return str(val.normalize()) if val != 0 else "0"
    if isinstance(val, UUID):
        return str(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return val


def _ser_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: _ser(v) for k, v in row.items()}


def _insert_audit(
    cur: Any,
    *,
    entity_type: str,
    entity_id: UUID | None,
    event_type: str,
    actor: str = "buyer",
    reason: str = "",
    rfx_id: UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    cur.execute(
        """
        INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
        """,
        (rfx_id, entity_type, entity_id, event_type, actor, reason, json.dumps(metadata or {})),
    )


def _slug_code(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", raw.strip().lower()).strip("_")
    return s or "item"


def _dec_or_none(raw: Any) -> Decimal | None:
    if raw is None or raw == "":
        return None
    try:
        d = Decimal(str(raw).replace(",", "").strip())
        return d if d >= 0 else None
    except Exception:
        return None


def list_org_vendors(search: str | None = None) -> list[dict[str, Any]]:
    """List all org-wide vendors with participation counts, note counts, and logistics summary."""
    conditions = ["v.deleted_at IS NULL"]
    params: list[Any] = []
    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append(
            "(v.name ILIKE %s OR v.vendor_code ILIKE %s OR v.city ILIKE %s OR v.origin_city ILIKE %s OR v.origin_state ILIKE %s OR v.notes ILIKE %s)"
        )
        params.extend([like, like, like, like, like, like])
    where_sql = " AND ".join(conditions)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT v.*,
                       (SELECT COUNT(*) FROM rfx_vendors rv
                        JOIN rfx r ON r.id = rv.rfx_id AND r.deleted_at IS NULL
                        WHERE rv.vendor_id = v.id AND rv.deleted_at IS NULL) AS rfx_count,
                       (SELECT COUNT(*) FROM vendor_feedback_notes n
                        WHERE n.vendor_id = v.id AND n.status = 'active' AND n.deleted_at IS NULL) AS active_notes_count,
                       (SELECT COUNT(*) FROM vendor_quote_history qh
                        WHERE qh.vendor_id = v.id AND qh.deleted_at IS NULL) AS history_count
                FROM vendors v
                WHERE {where_sql}
                ORDER BY v.vendor_code ASC, v.name ASC
                """,
                params,
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def create_org_vendor(payload: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    """Create a new org-wide vendor record with optional logistics & behavioral profile."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Vendor name is required.")
    vendor_code = str(payload.get("vendor_code") or "").strip().upper()
    if not vendor_code:
        vendor_code = _slug_code(name)[:12].upper()

    shipping = str(payload.get("shipping_responsibility") or "unknown").lower()
    if shipping not in _VALID_SHIPPING:
        shipping = "unknown"
    tax_basis = str(payload.get("typical_tax_basis") or "unknown").lower()
    if tax_basis not in _VALID_TAX:
        tax_basis = "unknown"

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO vendors (
                    vendor_code, name, city, state, contact_name, email, gstin, notes,
                    origin_city, origin_state, origin_country, default_currency,
                    shipping_responsibility, includes_shipping_usually,
                    typical_lead_time_days, typical_credit_days, typical_tax_basis,
                    requires_tolls_or_duties, typical_toll_duty_pct, typical_toll_duty_fixed_inr,
                    structured_persona_jsonb, profile_updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW())
                RETURNING *
                """,
                (
                    vendor_code,
                    name,
                    str(payload.get("city") or "").strip(),
                    str(payload.get("state") or "").strip(),
                    str(payload.get("contact_name") or "").strip(),
                    str(payload.get("email") or "").strip(),
                    str(payload.get("gstin") or "").strip(),
                    str(payload.get("notes") or "").strip(),
                    str(payload.get("origin_city") or payload.get("city") or "").strip(),
                    str(payload.get("origin_state") or payload.get("state") or "").strip(),
                    str(payload.get("origin_country") or "IN").strip().upper() or "IN",
                    str(payload.get("default_currency") or "INR").strip().upper() or "INR",
                    shipping,
                    payload.get("includes_shipping_usually"),
                    payload.get("typical_lead_time_days"),
                    payload.get("typical_credit_days"),
                    tax_basis,
                    payload.get("requires_tolls_or_duties"),
                    _dec_or_none(payload.get("typical_toll_duty_pct")),
                    _dec_or_none(payload.get("typical_toll_duty_fixed_inr")),
                    json.dumps(payload.get("structured_persona_jsonb") or {}),
                ),
            )
            row = dict(cur.fetchone())
            _insert_audit(
                cur,
                entity_type="vendor",
                entity_id=row["id"],
                event_type="vendor_profile_updated",
                actor=actor,
                reason="Vendor created in org directory",
                metadata={"vendor_code": row["vendor_code"], "name": row["name"]},
            )
            return _ser_row(row)


def get_org_vendor_detail(vendor_id: UUID) -> dict[str, Any]:
    """Return full org-wide vendor profile, active/archived feedback notes, RFx history, and quote ledger."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM vendors WHERE id = %s AND deleted_at IS NULL", (vendor_id,))
            vendor = cur.fetchone()
            if not vendor:
                raise KeyError("Vendor not found.")

            cur.execute(
                """
                SELECT n.*, r.rfx_number
                FROM vendor_feedback_notes n
                LEFT JOIN rfx r ON r.id = n.rfx_id
                WHERE n.vendor_id = %s AND n.deleted_at IS NULL
                ORDER BY (CASE WHEN n.status = 'active' THEN 0 WHEN n.status = 'draft' THEN 1 ELSE 2 END),
                         n.updated_at DESC
                """,
                (vendor_id,),
            )
            notes = [_ser_row(dict(r)) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT rv.rfx_id, r.rfx_number, r.title, r.status AS rfx_status,
                       rv.response_status, rv.qualification_status,
                       rv.quoted_lead_time_days, rv.quoted_credit_days,
                       rv.shipping_responsibility, rv.cross_border_kind,
                       rv.updated_at
                FROM rfx_vendors rv
                JOIN rfx r ON r.id = rv.rfx_id AND r.deleted_at IS NULL
                WHERE rv.vendor_id = %s AND rv.deleted_at IS NULL
                ORDER BY r.rfx_number DESC
                """,
                (vendor_id,),
            )
            rfx_history = [_ser_row(dict(r)) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT qh.*, r.rfx_number
                FROM vendor_quote_history qh
                LEFT JOIN rfx r ON r.id = qh.rfx_id
                WHERE qh.vendor_id = %s AND qh.deleted_at IS NULL
                ORDER BY qh.effective_date DESC, qh.created_at DESC
                LIMIT 200
                """,
                (vendor_id,),
            )
            quote_history = [_ser_row(dict(r)) for r in cur.fetchall()]

    return {
        "vendor": _ser_row(dict(vendor)),
        "notes": notes,
        "rfx_history": rfx_history,
        "quote_history": quote_history,
    }


def update_org_vendor_profile(vendor_id: UUID, patch: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    """Update org-wide vendor profile attributes and log an immutable audit event."""
    allowed_str = {
        "name", "city", "state", "contact_name", "email", "gstin", "notes",
        "origin_city", "origin_state", "origin_country", "default_currency",
        "shipping_responsibility", "typical_tax_basis",
    }
    allowed_bool = {"includes_shipping_usually", "requires_tolls_or_duties"}
    allowed_int = {"typical_lead_time_days", "typical_credit_days"}
    allowed_dec = {"typical_toll_duty_pct", "typical_toll_duty_fixed_inr"}

    updates: dict[str, Any] = {}
    for k, v in patch.items():
        if k in allowed_str and v is not None:
            sv = str(v).strip()
            if k == "shipping_responsibility":
                sv = sv.lower() if sv.lower() in _VALID_SHIPPING else "unknown"
            elif k == "typical_tax_basis":
                sv = sv.lower() if sv.lower() in _VALID_TAX else "unknown"
            elif k in ("default_currency", "origin_country"):
                sv = sv.upper()
            updates[k] = sv
        elif k in allowed_bool:
            updates[k] = None if v is None else bool(v)
        elif k in allowed_int:
            if v is None or v == "":
                updates[k] = None
            else:
                iv = int(v)
                if iv < 0:
                    raise ValueError(f"{k} must be non-negative.")
                updates[k] = iv
        elif k in allowed_dec:
            updates[k] = _dec_or_none(v)
        elif k == "structured_persona_jsonb" and isinstance(v, dict):
            updates[k] = json.dumps(v)

    if not updates:
        return get_org_vendor_detail(vendor_id)["vendor"]

    set_parts = []
    params: list[Any] = []
    for k, v in updates.items():
        if k == "structured_persona_jsonb":
            set_parts.append(f"{k} = %s::jsonb")
        else:
            set_parts.append(f"{k} = %s")
        params.append(v)
    set_parts.append("profile_updated_at = NOW()")
    params.append(vendor_id)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE vendors SET {', '.join(set_parts)} WHERE id = %s AND deleted_at IS NULL RETURNING *",
                params,
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("Vendor not found.")
            _insert_audit(
                cur,
                entity_type="vendor",
                entity_id=vendor_id,
                event_type="vendor_profile_updated",
                actor=actor,
                reason="Buyer updated org vendor profile",
                metadata={"fields": list(updates.keys()), "vendor_code": row["vendor_code"]},
            )
            return _ser_row(dict(row))


def clean_vendor_feedback_note(raw_note: str, *, vendor_name: str = "") -> dict[str, Any]:
    """Use zero-tool OpenAI structured output to clean rough buyer feedback into editable traits.

    Honest degradation: if the API call fails, returns a deterministic failure status without
    fabricating any structured traits or summaries.
    """
    text = (raw_note or "").strip()
    if len(text) < 3:
        raise ValueError("Please enter a rough feedback note before cleaning.")

    user_prompt = (
        f"Vendor: {vendor_name or 'Unspecified'}\n"
        f"Buyer's rough internal note:\n\"\"\"\n{text}\n\"\"\"\n\n"
        "Clean this note and extract ONLY explicitly mentioned structured traits."
    )
    try:
        model_id = resolve_models().copilot
        parsed, _meta = call_structured(
            model=model_id,
            system_prompt=CLEAN_NOTE_SYSTEM_PROMPT,
            user_content=user_prompt,
            response_model=CleanedVendorNotePayload,
            max_output_tokens=800,
        )
        data = parsed.model_dump()
        if data.get("shipping_responsibility") not in _VALID_SHIPPING:
            data["shipping_responsibility"] = None
        if data.get("typical_tax_basis") not in _VALID_TAX:
            data["typical_tax_basis"] = None
        if data.get("default_currency"):
            data["default_currency"] = str(data["default_currency"]).strip().upper()[:3]
        if data.get("origin_country"):
            data["origin_country"] = str(data["origin_country"]).strip().upper()[:2]
        return {
            "ok": True,
            "model_id": model_id,
            "raw_note": text,
            "cleaned_summary": data["cleaned_summary"],
            "structured_traits": {
                k: data[k]
                for k in (
                    "default_currency",
                    "shipping_responsibility",
                    "includes_shipping_usually",
                    "origin_city",
                    "origin_state",
                    "origin_country",
                    "typical_lead_time_days",
                    "typical_credit_days",
                    "typical_tax_basis",
                    "requires_tolls_or_duties",
                    "typical_toll_duty_pct",
                    "typical_toll_duty_fixed_inr",
                    "quirks",
                    "strengths",
                    "watchouts",
                )
            },
            "tags": data.get("tags") or [],
        }
    except Exception as exc:
        return {
            "ok": False,
            "model_id": None,
            "error": f"AI cleaner unavailable ({exc}). You can still save and edit the note manually.",
            "raw_note": text,
            "cleaned_summary": "",
            "structured_traits": {},
            "tags": [],
        }


def create_vendor_note(
    vendor_id: UUID,
    *,
    raw_note: str,
    cleaned_summary: str = "",
    structured_traits: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    source: str = "buyer_manual",
    rfx_id: UUID | None = None,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Create a new internal buyer note for a vendor and record revision 1 immutably."""
    text = (raw_note or "").strip()
    if not text:
        raise ValueError("Note text is required.")
    if source not in ("buyer_manual", "post_rfx_feedback", "ai_cleaned_confirmed"):
        source = "buyer_manual"
    traits = structured_traits or {}
    tag_list = [str(t).strip() for t in (tags or []) if str(t).strip()]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, vendor_code FROM vendors WHERE id = %s AND deleted_at IS NULL", (vendor_id,))
            v = cur.fetchone()
            if not v:
                raise KeyError("Vendor not found.")
            cur.execute(
                """
                INSERT INTO vendor_feedback_notes (
                    vendor_id, rfx_id, raw_note, cleaned_summary, structured_traits_jsonb,
                    tags_jsonb, source, status, created_by
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, 'active', %s)
                RETURNING *
                """,
                (vendor_id, rfx_id, text, cleaned_summary.strip(), json.dumps(traits), json.dumps(tag_list), source, actor),
            )
            note = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO vendor_note_revisions (
                    note_id, vendor_id, revision_num, raw_note, cleaned_summary,
                    structured_traits_jsonb, tags_jsonb, change_reason, actor
                )
                VALUES (%s, %s, 1, %s, %s, %s::jsonb, %s::jsonb, 'Initial note created', %s)
                """,
                (note["id"], vendor_id, text, cleaned_summary.strip(), json.dumps(traits), json.dumps(tag_list), actor),
            )
            _insert_audit(
                cur,
                entity_type="vendor_feedback_note",
                entity_id=note["id"],
                event_type="vendor_note_created",
                actor=actor,
                rfx_id=rfx_id,
                reason="Internal vendor note saved",
                metadata={"vendor_code": v["vendor_code"], "source": source},
            )
            return _ser_row(note)


def update_vendor_note(
    vendor_id: UUID,
    note_id: UUID,
    patch: dict[str, Any],
    *,
    change_reason: str = "Updated by buyer",
    actor: str = "buyer",
) -> dict[str, Any]:
    """Edit/clean/archive an existing vendor note while appending an immutable revision."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM vendor_feedback_notes WHERE id = %s AND vendor_id = %s AND deleted_at IS NULL",
                (note_id, vendor_id),
            )
            existing = cur.fetchone()
            if not existing:
                raise KeyError("Vendor note not found.")

            raw_note = str(patch["raw_note"]).strip() if patch.get("raw_note") is not None else existing["raw_note"]
            cleaned_summary = str(patch["cleaned_summary"]).strip() if patch.get("cleaned_summary") is not None else existing["cleaned_summary"]
            traits = patch["structured_traits"] if isinstance(patch.get("structured_traits"), dict) else (existing["structured_traits_jsonb"] or {})
            tags = [str(t).strip() for t in patch["tags"] if str(t).strip()] if isinstance(patch.get("tags"), list) else (existing["tags_jsonb"] or [])
            status = str(patch.get("status") or existing["status"])
            if status not in ("draft", "active", "archived"):
                status = existing["status"]
            source = str(patch.get("source") or existing["source"])
            if source not in ("buyer_manual", "post_rfx_feedback", "ai_cleaned_confirmed"):
                source = existing["source"]

            cur.execute(
                """
                UPDATE vendor_feedback_notes
                SET raw_note = %s, cleaned_summary = %s, structured_traits_jsonb = %s::jsonb,
                    tags_jsonb = %s::jsonb, status = %s, source = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING *
                """,
                (raw_note, cleaned_summary, json.dumps(traits), json.dumps(tags), status, source, note_id),
            )
            updated = dict(cur.fetchone())

            cur.execute("SELECT COALESCE(MAX(revision_num), 0) AS m FROM vendor_note_revisions WHERE note_id = %s", (note_id,))
            next_rev = int(cur.fetchone()["m"]) + 1
            cur.execute(
                """
                INSERT INTO vendor_note_revisions (
                    note_id, vendor_id, revision_num, raw_note, cleaned_summary,
                    structured_traits_jsonb, tags_jsonb, change_reason, actor
                )
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
                """,
                (note_id, vendor_id, next_rev, raw_note, cleaned_summary, json.dumps(traits), json.dumps(tags), change_reason, actor),
            )
            _insert_audit(
                cur,
                entity_type="vendor_feedback_note",
                entity_id=note_id,
                event_type="vendor_note_updated",
                actor=actor,
                reason=change_reason,
                metadata={"revision_num": next_rev, "status": status},
            )
            return _ser_row(updated)


def get_vendor_note_revisions(vendor_id: UUID, note_id: UUID) -> list[dict[str, Any]]:
    """Return immutable revision history for one vendor feedback note."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM vendor_note_revisions
                WHERE vendor_id = %s AND note_id = %s
                ORDER BY revision_num DESC
                """,
                (vendor_id, note_id),
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def apply_note_traits_to_vendor_profile(vendor_id: UUID, note_id: UUID, actor: str = "buyer") -> dict[str, Any]:
    """Promote explicitly extracted traits from a buyer-reviewed note into the org vendor profile."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM vendor_feedback_notes WHERE id = %s AND vendor_id = %s AND deleted_at IS NULL",
                (note_id, vendor_id),
            )
            note = cur.fetchone()
            if not note:
                raise KeyError("Vendor note not found.")
            traits = dict(note["structured_traits_jsonb"] or {})
            cur.execute("SELECT structured_persona_jsonb FROM vendors WHERE id = %s AND deleted_at IS NULL", (vendor_id,))
            v = cur.fetchone()
            if not v:
                raise KeyError("Vendor not found.")
            existing_persona = dict(v["structured_persona_jsonb"] or {})

    patch: dict[str, Any] = {}
    for key in (
        "default_currency",
        "shipping_responsibility",
        "includes_shipping_usually",
        "origin_city",
        "origin_state",
        "origin_country",
        "typical_lead_time_days",
        "typical_credit_days",
        "typical_tax_basis",
        "requires_tolls_or_duties",
        "typical_toll_duty_pct",
        "typical_toll_duty_fixed_inr",
    ):
        val = traits.get(key)
        if val is not None and val != "":
            patch[key] = val

    # Merge list traits without losing previously confirmed items
    merged_persona = dict(existing_persona)
    for lk in ("quirks", "strengths", "watchouts"):
        new_items = [str(x).strip() for x in (traits.get(lk) or []) if str(x).strip()]
        if new_items:
            prior = [str(x).strip() for x in (merged_persona.get(lk) or []) if str(x).strip()]
            seen = {p.lower() for p in prior}
            for item in new_items:
                if item.lower() not in seen:
                    prior.append(item)
                    seen.add(item.lower())
            merged_persona[lk] = prior
    if merged_persona != existing_persona:
        patch["structured_persona_jsonb"] = merged_persona

    updated_vendor = update_org_vendor_profile(vendor_id, patch, actor=actor)
    update_vendor_note(vendor_id, note_id, {"source": "ai_cleaned_confirmed"}, change_reason="Applied cleaned traits to vendor profile", actor=actor)
    return updated_vendor


def add_vendor_quote_history(vendor_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """Add a longitudinal historical quote record to the org-wide vendor archive."""
    item_desc = str(payload.get("item_description") or "").strip()
    if not item_desc:
        raise ValueError("item_description is required.")
    unit_price = _dec_or_none(payload.get("unit_price"))
    if unit_price is None or unit_price <= 0:
        raise ValueError("unit_price must be a positive number.")
    quote_kind = str(payload.get("quote_kind") or "last_quoted").lower()
    if quote_kind not in _VALID_QUOTE_KINDS:
        quote_kind = "last_quoted"
    price_inr = _dec_or_none(payload.get("price_inr_per_piece"))
    if price_inr is None and str(payload.get("currency") or "INR").upper() == "INR" and str(payload.get("unit_basis") or "per_piece") == "per_piece":
        price_inr = unit_price
    cats = [str(c).strip().lower() for c in (payload.get("category_tags") or []) if str(c).strip()]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO vendor_quote_history (
                    vendor_id, catalog_item_id, rfx_id, rfx_line_item_id,
                    item_description, item_code, category_tags_jsonb, quote_kind,
                    unit_price, currency, unit_basis, pack_size, price_inr_per_piece,
                    effective_date, period_label, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    vendor_id,
                    payload.get("catalog_item_id"),
                    payload.get("rfx_id"),
                    payload.get("rfx_line_item_id"),
                    item_desc,
                    str(payload.get("item_code") or "").strip(),
                    json.dumps(cats),
                    quote_kind,
                    unit_price,
                    str(payload.get("currency") or "INR").strip().upper(),
                    str(payload.get("unit_basis") or "per_piece").strip(),
                    _dec_or_none(payload.get("pack_size")),
                    price_inr,
                    str(payload.get("effective_date") or "").strip(),
                    str(payload.get("period_label") or "FY2025-26").strip(),
                    str(payload.get("notes") or "").strip(),
                ),
            )
            return _ser_row(dict(cur.fetchone()))


def list_item_categories() -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM item_categories WHERE deleted_at IS NULL ORDER BY name ASC")
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def create_item_category(code: str, name: str, description: str = "") -> dict[str, Any]:
    clean_code = _slug_code(code or name)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO item_categories (code, name, description)
                VALUES (%s, %s, %s)
                ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description
                RETURNING *
                """,
                (clean_code, name.strip(), description.strip()),
            )
            return _ser_row(dict(cur.fetchone()))


def list_catalog_items() -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ci.*,
                       COALESCE(
                           ARRAY_AGG(ic.code ORDER BY ic.code) FILTER (WHERE ic.code IS NOT NULL),
                           ARRAY[]::TEXT[]
                       ) AS category_codes
                FROM catalog_items ci
                LEFT JOIN item_category_links icl ON icl.catalog_item_id = ci.id
                LEFT JOIN item_categories ic ON ic.id = icl.category_id AND ic.deleted_at IS NULL
                WHERE ci.deleted_at IS NULL
                GROUP BY ci.id
                ORDER BY ci.sku_code ASC
                """
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def create_catalog_item(sku_code: str, name: str, uom: str = "piece", category_codes: list[str] | None = None) -> dict[str, Any]:
    """Create a canonical org SKU and link it to one or more categories (many-to-many)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO catalog_items (sku_code, name, uom)
                VALUES (%s, %s, %s)
                ON CONFLICT (sku_code) DO UPDATE SET name = EXCLUDED.name, uom = EXCLUDED.uom
                RETURNING *
                """,
                (sku_code.strip().upper(), name.strip(), uom.strip() or "piece"),
            )
            item = dict(cur.fetchone())
            for raw_code in category_codes or []:
                cc = _slug_code(raw_code)
                cur.execute("SELECT id FROM item_categories WHERE code = %s AND deleted_at IS NULL", (cc,))
                cat = cur.fetchone()
                if cat:
                    cur.execute(
                        """
                        INSERT INTO item_category_links (catalog_item_id, category_id)
                        VALUES (%s, %s) ON CONFLICT DO NOTHING
                        """,
                        (item["id"], cat["id"]),
                    )
            item["category_codes"] = [_slug_code(c) for c in (category_codes or [])]
            return _ser_row(item)


def get_rfx_vendor_org_notes_summary(rfx_id: UUID) -> dict[str, dict[str, Any]]:
    """Compact org-wide vendor notes & logistics priors for display in RFx Comparison Grid."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.origin_city, v.origin_state, v.origin_country,
                       v.default_currency, v.shipping_responsibility, v.includes_shipping_usually,
                       v.typical_lead_time_days, v.typical_credit_days, v.requires_tolls_or_duties,
                       v.structured_persona_jsonb,
                       rv.cross_border_kind, rv.quoted_lead_time_days, rv.quoted_credit_days,
                       rv.toll_duty_pct, rv.toll_duty_fixed_inr, rv.toll_duty_status,
                       (
                           SELECT COALESCE(JSONB_AGG(JSONB_BUILD_OBJECT(
                               'id', n.id, 'raw_note', n.raw_note,
                               'cleaned_summary', n.cleaned_summary, 'tags', n.tags_jsonb
                           ) ORDER BY n.updated_at DESC), '[]'::jsonb)
                           FROM (
                               SELECT id, raw_note, cleaned_summary, tags_jsonb, updated_at
                               FROM vendor_feedback_notes
                               WHERE vendor_id = v.id AND status = 'active' AND deleted_at IS NULL
                               ORDER BY updated_at DESC LIMIT 3
                           ) n
                       ) AS recent_notes
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            out: dict[str, dict[str, Any]] = {}
            for r in cur.fetchall():
                d = _ser_row(dict(r))
                out[d["vendor_code"]] = d
            return out


_AREA_LABELS: dict[str, str] = {
    "pricing": "Pricing & Value",
    "quality": "Quality & Defects",
    "delivery": "Delivery & Speed",
    "compliance": "Compliance & Certs",
    "credit_terms": "Credit & Payment",
    "capacity_flex": "Capacity & Flexibility",
    "logistics_freight": "Logistics & Freight",
    "communication": "Communication & Quotes",
    "sustainability": "Sustainability",
}


def _parse_score_signal(raw: Any) -> Decimal | None:
    """Parse structured score_signal strictly in [-2, +2]; return None if absent/invalid."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = Decimal(str(raw).strip())
    except Exception:
        return None
    if val < Decimal("-2") or val > Decimal("2"):
        return None
    return val


def _tier_for_score(avg: Decimal | None) -> str:
    """Map exact Decimal average score (-2..+2) to transparent buyer-facing tier."""
    if avg is None:
        return "Insufficient Data"
    if avg >= Decimal("0.80"):
        return "Preferred"
    if avg >= Decimal("0.00"):
        return "Conditional"
    if avg >= Decimal("-0.75"):
        return "Watch"
    return "High Risk"


def compute_vendor_history_rankings(vendor_codes: list[str] | None = None) -> dict[str, Any]:
    """Deterministically rank active vendors across org-wide feedback notes using pure Decimal math.

    Zero hardcoded vendor names or LLM arithmetic. Vendors with no scored notes report
    overall_avg_score=None and tier='Insufficient Data' (never substituted with zero).
    """
    clean_codes = [c.strip().upper() for c in (vendor_codes or []) if c and c.strip()]
    vendor_sql = """
        SELECT id, vendor_code, name,
               COALESCE(NULLIF(origin_city, ''), city) AS origin_city,
               COALESCE(NULLIF(origin_state, ''), state) AS origin_state,
               origin_country, default_currency, shipping_responsibility,
               typical_lead_time_days, typical_credit_days, typical_tax_basis,
               requires_tolls_or_duties, typical_toll_duty_pct
        FROM vendors
        WHERE deleted_at IS NULL
    """
    v_params: list[Any] = []
    if clean_codes:
        vendor_sql += " AND UPPER(vendor_code) = ANY(%s)"
        v_params.append(clean_codes)
    vendor_sql += " ORDER BY vendor_code ASC"

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(vendor_sql, v_params)
            vendors = [dict(r) for r in cur.fetchall()]
            if not vendors:
                return {
                    "vendors": [],
                    "area_leaders": [],
                    "avoid_or_spot_only": [],
                    "areas_catalog": _AREA_LABELS,
                }
            vendor_ids = [v["id"] for v in vendors]
            cur.execute(
                """
                SELECT vendor_id, raw_note, cleaned_summary, structured_traits_jsonb, tags_jsonb, created_at
                FROM vendor_feedback_notes
                WHERE vendor_id = ANY(%s) AND status = 'active' AND deleted_at IS NULL
                ORDER BY created_at ASC
                """,
                (vendor_ids,),
            )
            notes_by_vendor: dict[UUID, list[dict[str, Any]]] = {vid: [] for vid in vendor_ids}
            for nr in cur.fetchall():
                notes_by_vendor.setdefault(nr["vendor_id"], []).append(dict(nr))

    q2 = Decimal("0.01")
    ranked_rows: list[dict[str, Any]] = []
    # area -> list of (avg_score, count, vendor_code, name, vendor_id)
    area_candidates: dict[str, list[tuple[Decimal, int, str, str, str]]] = {}

    for v in vendors:
        vid: UUID = v["id"]
        vnotes = notes_by_vendor.get(vid, [])
        scores_chronological: list[Decimal] = []
        area_buckets: dict[str, list[Decimal]] = {}
        pos_cnt = 0
        mix_cnt = 0
        neg_cnt = 0
        watchouts: list[str] = []
        seen_watchouts: set[str] = set()
        strengths: list[str] = []
        seen_strengths: set[str] = set()

        for n in vnotes:
            traits = n.get("structured_traits_jsonb") or {}
            if not isinstance(traits, dict):
                traits = {}
            sentiment = str(traits.get("sentiment") or "").strip().lower()
            if sentiment == "positive":
                pos_cnt += 1
            elif sentiment == "mixed":
                mix_cnt += 1
            elif sentiment == "negative":
                neg_cnt += 1

            score = _parse_score_signal(traits.get("score_signal"))
            if score is not None:
                scores_chronological.append(score)

            area_key = str(traits.get("area") or "").strip().lower()
            if area_key and score is not None:
                area_buckets.setdefault(area_key, []).append(score)

            for w in traits.get("watchouts") or []:
                ws = str(w).strip()
                if ws and ws.lower() not in seen_watchouts:
                    watchouts.append(ws)
                    seen_watchouts.add(ws.lower())
            for st in traits.get("strengths") or []:
                ss = str(st).strip()
                if ss and ss.lower() not in seen_strengths:
                    strengths.append(ss)
                    seen_strengths.add(ss.lower())

        overall_avg: Decimal | None = None
        if scores_chronological:
            overall_avg = (sum(scores_chronological, Decimal("0")) / Decimal(len(scores_chronological))).quantize(q2)

        # Trend compares newer half vs older half chronologically (requires >= 4 scored notes)
        trend = "insufficient_data"
        trend_delta: Decimal | None = None
        if len(scores_chronological) >= 4:
            mid = len(scores_chronological) // 2
            older_avg = sum(scores_chronological[:mid], Decimal("0")) / Decimal(mid)
            newer_avg = sum(scores_chronological[mid:], Decimal("0")) / Decimal(len(scores_chronological) - mid)
            trend_delta = (newer_avg - older_avg).quantize(q2)
            if trend_delta >= Decimal("0.35"):
                trend = "improving"
            elif trend_delta <= Decimal("-0.35"):
                trend = "declining"
            else:
                trend = "stable"

        area_scores: dict[str, dict[str, Any]] = {}
        best_areas: list[str] = []
        risk_areas: list[str] = []
        for akey, vals in sorted(area_buckets.items()):
            a_avg = (sum(vals, Decimal("0")) / Decimal(len(vals))).quantize(q2)
            area_scores[akey] = {
                "area": akey,
                "label": _AREA_LABELS.get(akey, akey.replace("_", " ").title()),
                "avg_score": str(a_avg),
                "note_count": len(vals),
            }
            area_candidates.setdefault(akey, []).append((a_avg, len(vals), v["vendor_code"], v["name"], str(vid)))
            if a_avg >= Decimal("1.00"):
                best_areas.append(akey)
            elif a_avg <= Decimal("-0.50"):
                risk_areas.append(akey)

        ranked_rows.append({
            "vendor_id": str(vid),
            "vendor_code": v["vendor_code"],
            "name": v["name"],
            "origin_city": v["origin_city"] or "",
            "origin_state": v["origin_state"] or "",
            "origin_country": v["origin_country"] or "IN",
            "default_currency": v["default_currency"] or "INR",
            "shipping_responsibility": v["shipping_responsibility"] or "unknown",
            "typical_lead_time_days": v["typical_lead_time_days"],
            "typical_credit_days": v["typical_credit_days"],
            "total_notes": len(vnotes),
            "scored_notes": len(scores_chronological),
            "overall_avg_score": str(overall_avg) if overall_avg is not None else None,
            "_sort_avg": overall_avg,
            "positive_count": pos_cnt,
            "mixed_count": mix_cnt,
            "negative_count": neg_cnt,
            "tier": _tier_for_score(overall_avg),
            "trend": trend,
            "trend_delta": str(trend_delta) if trend_delta is not None else None,
            "area_scores": area_scores,
            "best_areas": best_areas,
            "risk_areas": risk_areas,
            "top_strengths": strengths[:4],
            "top_watchouts": watchouts[:4],
        })

    # Deterministic sort: scored vendors before unscored, highest avg first
    ranked_rows.sort(
        key=lambda r: (
            0 if r["_sort_avg"] is not None else 1,
            -(r["_sort_avg"] if r["_sort_avg"] is not None else Decimal("0")),
            -r["positive_count"],
            r["negative_count"],
            -r["scored_notes"],
            r["vendor_code"],
        )
    )
    for idx, r in enumerate(ranked_rows, start=1):
        r["rank"] = idx if r["_sort_avg"] is not None else None
        del r["_sort_avg"]

    area_leaders: list[dict[str, Any]] = []
    for akey in sorted(area_candidates.keys()):
        cands = sorted(area_candidates[akey], key=lambda c: (-c[0], -c[1], c[2]))
        win = cands[0]
        runner = cands[1] if len(cands) > 1 else None
        area_leaders.append({
            "area": akey,
            "label": _AREA_LABELS.get(akey, akey.replace("_", " ").title()),
            "winner_vendor_id": win[4],
            "winner_vendor_code": win[2],
            "winner_name": win[3],
            "winner_avg_score": str(win[0]),
            "winner_note_count": win[1],
            "runner_up_vendor_code": runner[2] if runner else None,
            "runner_up_name": runner[3] if runner else None,
            "runner_up_avg_score": str(runner[0]) if runner else None,
        })

    avoid_or_spot_only = [
        {
            "vendor_id": r["vendor_id"],
            "vendor_code": r["vendor_code"],
            "name": r["name"],
            "tier": r["tier"],
            "overall_avg_score": r["overall_avg_score"],
            "top_watchouts": r["top_watchouts"],
        }
        for r in ranked_rows
        if r["tier"] in ("High Risk", "Watch")
    ]

    return {
        "vendors": ranked_rows,
        "area_leaders": area_leaders,
        "avoid_or_spot_only": avoid_or_spot_only,
        "areas_catalog": _AREA_LABELS,
    }
