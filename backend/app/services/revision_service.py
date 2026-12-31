"""Seller submission deduplication and immutable quotation revision workflow.

Non-negotiable commercial rule:
A revised quotation is ALWAYS stored as a separate immutable version (`pending_review`) and
NEVER overwrites the previously accepted quotation or alters comparison prices, rankings,
award recommendations, or accepted exports until explicit buyer approval.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from backend.app.db.connection import get_conn
from backend.app.services.issue_service import sync_issues_from_state
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.rfx_lifecycle_service import format_display_ref
from backend.app.tools.openai_client import call_structured, resolve_models

Q2 = Decimal("0.01")

_PARTIAL_AMENDMENT_RE = re.compile(
    r"line\s*#?\s*(\d{1,3}).*?(?:from\s*(?:₹|Rs\.?|INR|USD|\$|EUR|€)?\s*[\d,]+(?:\.\d+)?\s*)?(?:to|is\s*revised\s*to|now|at)\s*(₹|Rs\.?|INR|USD|\$|EUR|€)?\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE | re.DOTALL,
)
_PARTIAL_ITEM_CODE_RE = re.compile(
    r"(?:line|item|sku)\s+([A-Z]{2,6}-\d{2,5})\s+(?:(?:is\s+)?revised\s+)?to\s*(₹|Rs\.?|INR|USD|\$|EUR|€)?\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def _to_dec(v: Any) -> Decimal | None:
    if v is None:
        return None
    return Decimal(str(v).replace(",", ""))


def parse_partial_amendment_text(text: str) -> list[dict[str, Any]]:
    """Deterministically extract line-level price revision proposals from plain email text."""
    results: list[dict[str, Any]] = []
    if not text or not text.strip():
        return results
    for m in _PARTIAL_AMENDMENT_RE.finditer(text):
        line_num = int(m.group(1))
        sym = (m.group(2) or "INR").upper()
        currency = "USD" if sym in ("USD", "$") else "EUR" if sym in ("EUR", "€") else "INR"
        new_price = _to_dec(m.group(3))
        if new_price is not None and new_price > 0:
            results.append({
                "line_number": line_num,
                "item_code": None,
                "currency": currency,
                "new_price": new_price,
                "snippet": m.group(0).strip()[:240],
            })
    for m in _PARTIAL_ITEM_CODE_RE.finditer(text):
        code = m.group(1).upper()
        sym = (m.group(2) or "INR").upper()
        currency = "USD" if sym in ("USD", "$") else "EUR" if sym in ("EUR", "€") else "INR"
        new_price = _to_dec(m.group(3))
        if new_price is not None and new_price > 0:
            results.append({
                "line_number": None,
                "item_code": code,
                "currency": currency,
                "new_price": new_price,
                "snippet": m.group(0).strip()[:240],
            })
    return results


def _log_dedup_event(
    rfx_id: UUID,
    vendor_id: UUID | None,
    doc_version_id: UUID | None,
    matched_version_id: UUID | None,
    email_id: UUID | None,
    dedup_kind: str,
    details: dict[str, Any],
) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO dedup_events (rfx_id, vendor_id, document_version_id, matched_document_version_id, email_id, dedup_kind, details_jsonb)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (rfx_id, vendor_id, doc_version_id, matched_version_id, email_id, dedup_kind, json.dumps(details)),
            )


def _log_audit(rfx_id: UUID, rfx_num: int, event_type: str, entity_id: UUID, reason: str, metadata: dict[str, Any], actor: str = "buyer") -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'quotation_revision', %s, %s, %s, %s, %s::jsonb)
                """,
                (rfx_id, rfx_num, entity_id, event_type, actor, reason, json.dumps(metadata, default=str)),
            )


def get_accepted_quote_version(rfx_id: UUID, vendor_id: UUID) -> UUID | None:
    """Return the latest currently accepted quote document_version_id for a vendor, if any."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT dv.id
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                WHERE d.rfx_id = %s AND d.vendor_id = %s AND d.doc_kind = 'quote'
                  AND dv.deleted_at IS NULL AND dv.revision_status = 'accepted'
                ORDER BY dv.uploaded_at DESC, dv.version_num DESC
                LIMIT 1
                """,
                (rfx_id, vendor_id),
            )
            row = cur.fetchone()
            return row["id"] if row else None


def flag_duplicate_lines_in_version(rfx_id: UUID, vendor_id: UUID, doc_version_id: UUID) -> int:
    """Detect repeated matched RFx line items within the same uploaded quotation version."""
    flagged = 0
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT matched_line_item_id, COUNT(*) AS cnt
                FROM extracted_values
                WHERE rfx_id = %s AND vendor_id = %s AND document_version_id = %s
                  AND matched_line_item_id IS NOT NULL AND deleted_at IS NULL
                GROUP BY matched_line_item_id
                HAVING COUNT(*) > 1
                """,
                (rfx_id, vendor_id, doc_version_id),
            )
            dups = list(cur.fetchall())
    for d in dups:
        flagged += 1
        _log_dedup_event(
            rfx_id, vendor_id, doc_version_id, doc_version_id, None, "duplicate_line_item",
            {"line_item_id": str(d["matched_line_item_id"]), "occurrence_count": int(d["cnt"])},
        )
    return flagged


def create_pending_revision_from_version(
    *,
    rfx_id: UUID,
    vendor_id: UUID,
    previous_doc_version_id: UUID | None,
    new_doc_version_id: UUID,
    email_id: UUID | None = None,
    revision_kind: str = "revised_quotation",
    email_reconciliation: dict[str, Any] | None = None,
    auto_activate: bool = False,
) -> dict[str, Any]:
    """Compare a newly extracted version against the accepted quote and optional email-body check.

    When `auto_activate=False` (default), isolates new extracted_values as
    `is_active = FALSE, revision_status = 'pending_review'` until explicit buyer approval.
    When `auto_activate=True` (used ONLY when email body & latest doc have zero conflicts),
    activates the latest doc, marks the prior version `superseded`, and logs an immutable
    `quotation_revisions` + `audit_events` record.
    """
    # Step 1: Temporarily isolate new rows unless auto-activating (so diff reads prior accepted cleanly)
    with get_conn() as conn:
        with conn.cursor() as cur:
            if previous_doc_version_id is not None:
                cur.execute(
                    "UPDATE document_versions SET revision_status = 'pending_review', previous_version_id = %s WHERE id = %s",
                    (previous_doc_version_id, new_doc_version_id),
                )
            else:
                cur.execute(
                    "UPDATE document_versions SET revision_status = 'pending_review' WHERE id = %s",
                    (new_doc_version_id,),
                )
            cur.execute(
                "UPDATE extracted_values SET is_active = FALSE, revision_status = 'pending_review' WHERE document_version_id = %s",
                (new_doc_version_id,),
            )
            cur.execute(
                "UPDATE extracted_header_terms SET is_active = FALSE, revision_status = 'pending_review' WHERE document_version_id = %s",
                (new_doc_version_id,),
            )

            # Fetch RFx lines and active FX rates for deterministic impact estimate
            cur.execute("SELECT rfx_number, fx_rate_usd_inr, fx_rate_eur_inr FROM rfx WHERE id = %s", (rfx_id,))
            rfx = cur.fetchone()
            rfx_num = int(rfx["rfx_number"])
            fx_usd = Decimal(str(rfx["fx_rate_usd_inr"]))
            fx_eur = Decimal(str(rfx.get("fx_rate_eur_inr") or "93.50"))

            cur.execute(
                "SELECT id, line_number, item_code, description, annual_qty FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL ORDER BY line_number",
                (rfx_id,),
            )
            lines = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT ev.*, e.verbatim_text
                FROM extracted_values ev
                LEFT JOIN evidence e ON e.id = ev.evidence_id
                WHERE ev.rfx_id = %s AND ev.vendor_id = %s AND ev.is_active = TRUE AND ev.deleted_at IS NULL
                  AND ev.matched_line_item_id IS NOT NULL
                ORDER BY ev.created_at DESC
                """,
                (rfx_id, vendor_id),
            )
            accepted_by_line: dict[UUID, dict[str, Any]] = {}
            for r in cur.fetchall():
                accepted_by_line.setdefault(r["matched_line_item_id"], dict(r))

            cur.execute(
                """
                SELECT ev.*, e.verbatim_text
                FROM extracted_values ev
                LEFT JOIN evidence e ON e.id = ev.evidence_id
                WHERE ev.document_version_id = %s AND ev.deleted_at IS NULL
                  AND ev.matched_line_item_id IS NOT NULL
                ORDER BY ev.created_at DESC
                """,
                (new_doc_version_id,),
            )
            new_by_line: dict[UUID, dict[str, Any]] = {}
            for r in cur.fetchall():
                new_by_line.setdefault(r["matched_line_item_id"], dict(r))

    dup_lines = flag_duplicate_lines_in_version(rfx_id, vendor_id, new_doc_version_id)

    def _to_inr_rough(ev: dict[str, Any] | None) -> Decimal | None:
        if not ev or ev.get("parsed_price") is None:
            return None
        p = Decimal(str(ev["parsed_price"]))
        curr = (ev.get("raw_currency") or "INR").upper()
        if curr == "USD":
            p = p * fx_usd
        elif curr == "EUR":
            p = p * fx_eur
        if (ev.get("raw_unit_basis") or "") == "per_100_pieces":
            p = p / Decimal("100")
        elif (ev.get("raw_unit_basis") or "") == "per_1000_pieces":
            p = p / Decimal("1000")
        return p

    diff_rows: list[dict[str, Any]] = []
    counts = {"added": 0, "removed": 0, "modified_price": 0, "unchanged": 0, "missing": 0, "ambiguous": 0}
    total_impact = Decimal("0")

    for line in lines:
        lid = line["id"]
        qty = Decimal(str(line["annual_qty"]))
        old_ev = accepted_by_line.get(lid)
        new_ev = new_by_line.get(lid)
        if not old_ev and not new_ev:
            counts["missing"] += 1
            continue
        if not old_ev and new_ev:
            counts["added"] += 1
            change_type = "added"
        elif old_ev and not new_ev:
            if revision_kind == "partial_amendment":
                counts["unchanged"] += 1
                change_type = "unchanged"
            else:
                counts["removed"] += 1
                change_type = "removed"
        else:
            old_p = _to_inr_rough(old_ev)
            new_p = _to_inr_rough(new_ev)
            if new_ev.get("status") == "ambiguous":
                counts["ambiguous"] += 1
                change_type = "ambiguous"
            elif old_p is not None and new_p is not None and _q2(old_p) != _q2(new_p):
                counts["modified_price"] += 1
                change_type = "modified_price"
            else:
                counts["unchanged"] += 1
                change_type = "unchanged"

        old_p = _to_inr_rough(old_ev)
        new_p = _to_inr_rough(new_ev)
        abs_diff = _q2(new_p - old_p) if (old_p is not None and new_p is not None) else None
        pct_diff = _q2(((new_p - old_p) / old_p) * Decimal("100")) if (old_p is not None and old_p > 0 and new_p is not None) else None
        inr_impact = _q2(abs_diff * qty) if abs_diff is not None else None
        if change_type == "modified_price" and inr_impact is not None:
            total_impact += inr_impact

        diff_rows.append({
            "line_item_id": str(lid),
            "line_number": int(line["line_number"]),
            "item_code": line["item_code"],
            "description": line["description"],
            "annual_qty": str(int(qty)),
            "change_type": change_type,
            "previous_raw": old_ev["raw_price_str"] if old_ev else None,
            "previous_unit_inr": str(_q2(old_p)) if old_p is not None else None,
            "previous_status": old_ev["status"] if old_ev else "missing",
            "previous_evidence": old_ev.get("verbatim_text") if old_ev else None,
            "previous_extracted_value_id": str(old_ev["id"]) if old_ev else None,
            "new_raw": new_ev["raw_price_str"] if new_ev else None,
            "new_unit_inr": str(_q2(new_p)) if new_p is not None else None,
            "new_status": new_ev["status"] if new_ev else "missing",
            "new_evidence": new_ev.get("verbatim_text") if new_ev else None,
            "new_extracted_value_id": str(new_ev["id"]) if new_ev else None,
            "abs_diff_inr": str(abs_diff) if abs_diff is not None else None,
            "pct_diff": str(pct_diff) if pct_diff is not None else None,
            "line_inr_impact": str(inr_impact) if inr_impact is not None else None,
        })

    summary: dict[str, Any] = {
        **counts,
        "duplicate_lines_flagged": dup_lines,
        "material_changes": counts["modified_price"] + counts["added"] + counts["removed"],
        "decision_mode": "auto_activated_no_conflict" if auto_activate else "pending_buyer_review",
    }
    if email_reconciliation is not None:
        summary["email_reconciliation"] = email_reconciliation

    rev_status = "accepted" if auto_activate else "pending_review"
    now_ts = datetime.now(timezone.utc) if auto_activate else None

    with get_conn() as conn:
        with conn.cursor() as cur:
            if auto_activate:
                if previous_doc_version_id is not None:
                    cur.execute("UPDATE document_versions SET revision_status = 'superseded' WHERE id = %s", (previous_doc_version_id,))
                    cur.execute(
                        "UPDATE extracted_values SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE AND document_version_id <> %s",
                        (rfx_id, vendor_id, new_doc_version_id),
                    )
                    cur.execute(
                        "UPDATE extracted_header_terms SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE AND document_version_id <> %s",
                        (rfx_id, vendor_id, new_doc_version_id),
                    )
                cur.execute("UPDATE document_versions SET revision_status = 'accepted' WHERE id = %s", (new_doc_version_id,))
                cur.execute("UPDATE extracted_values SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s", (new_doc_version_id,))
                cur.execute("UPDATE extracted_header_terms SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s", (new_doc_version_id,))

            cur.execute(
                """
                INSERT INTO quotation_revisions (
                    rfx_id, vendor_id, previous_doc_version_id, new_doc_version_id, email_id,
                    revision_kind, status, summary_jsonb, diff_jsonb, total_comparable_impact_inr,
                    reviewed_by, review_note, reviewed_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    rfx_id, vendor_id, previous_doc_version_id, new_doc_version_id, email_id,
                    revision_kind, rev_status, json.dumps(summary), json.dumps(diff_rows), _q2(total_impact),
                    "system_reconciler" if auto_activate else None,
                    "Auto-activated latest document (zero email-body conflicts)." if auto_activate else "",
                    now_ts,
                ),
            )
            rev_id = cur.fetchone()["id"]
            if not auto_activate:
                issue_title = (
                    "Email-body conflict with latest document"
                    if revision_kind == "conflict"
                    else f"Pending revised quotation ({summary['modified_price']} price change(s))"
                )
                issue_desc = (
                    (email_reconciliation or {}).get("reason")
                    or "New vendor submission preserved separately for buyer review. Currently accepted quotation remains unchanged until explicit approval."
                )
                cur.execute(
                    """
                    INSERT INTO issues (
                        rfx_id, vendor_id, document_version_id, issue_type, severity,
                        title, description, inr_impact, impact_basis, dedup_key
                    )
                    VALUES (%s, %s, %s, 'pending_revision', 'blocker', %s, %s, %s, %s, %s)
                    ON CONFLICT (rfx_id, dedup_key) WHERE dedup_key IS NOT NULL DO NOTHING
                    """,
                    (
                        rfx_id, vendor_id, new_doc_version_id,
                        issue_title,
                        issue_desc,
                        abs(_q2(total_impact)),
                        "Sum of comparable line-item INR deltas across modified lines",
                        f"pending_rev:{rev_id}",
                    ),
                )

    _log_audit(
        rfx_id,
        rfx_num,
        "revision_auto_activated" if auto_activate else "revision_created",
        rev_id,
        "Auto-activated latest document (zero email-body conflicts)." if auto_activate else f"Queued {revision_kind} for buyer review.",
        {"vendor_id": str(vendor_id), "summary": summary, "total_comparable_impact_inr": str(_q2(total_impact))},
        actor="system_reconciler" if auto_activate else "buyer",
    )
    return {
        "revision_id": str(rev_id),
        "revision_kind": revision_kind,
        "status": rev_status,
        "summary": summary,
        "total_comparable_impact_inr": str(_q2(total_impact)),
    }


def list_revisions(rfx_id: UUID, status_filter: str | None = None) -> list[dict[str, Any]]:
    conds = ["qr.rfx_id = %s", "qr.deleted_at IS NULL"]
    params: list[Any] = [rfx_id]
    if status_filter:
        conds.append("qr.status = %s")
        params.append(status_filter)

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT qr.*, v.vendor_code, v.name AS vendor_name,
                       pv.version_num AS prev_version_num, pv.original_filename AS prev_filename,
                       nv.version_num AS new_version_num, nv.original_filename AS new_filename
                FROM quotation_revisions qr
                JOIN vendors v ON v.id = qr.vendor_id
                LEFT JOIN document_versions pv ON pv.id = qr.previous_doc_version_id
                LEFT JOIN document_versions nv ON nv.id = qr.new_doc_version_id
                WHERE {' AND '.join(conds)}
                ORDER BY qr.created_at DESC
                """,
                params,
            )
            return [
                {
                    "id": str(r["id"]),
                    "rfx_id": str(r["rfx_id"]),
                    "vendor_id": str(r["vendor_id"]),
                    "vendor_code": r["vendor_code"],
                    "vendor_name": r["vendor_name"],
                    "previous_doc_version_id": str(r["previous_doc_version_id"]) if r["previous_doc_version_id"] else None,
                    "new_doc_version_id": str(r["new_doc_version_id"]) if r["new_doc_version_id"] else None,
                    "prev_version_num": r["prev_version_num"],
                    "prev_filename": r["prev_filename"],
                    "new_version_num": r["new_version_num"],
                    "new_filename": r["new_filename"],
                    "revision_kind": r["revision_kind"],
                    "status": r["status"],
                    "summary": r["summary_jsonb"] or {},
                    "diff": r["diff_jsonb"] or [],
                    "total_comparable_impact_inr": str(r["total_comparable_impact_inr"]) if r["total_comparable_impact_inr"] is not None else None,
                    "reviewed_by": r["reviewed_by"],
                    "review_note": r["review_note"],
                    "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
                    "created_at": r["created_at"].isoformat(),
                }
                for r in cur.fetchall()
            ]


class ClarificationDraft(BaseModel):
    subject: str
    body_text: str


def decide_revision(
    rfx_id: UUID,
    revision_id: UUID,
    *,
    action: str,  # accept | reject | partial_accept | clarify | ignore
    rationale: str = "",
    selected_line_item_ids: list[UUID] | None = None,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Apply explicit buyer decision to a pending quotation revision."""
    if action not in ("accept", "reject", "partial_accept", "clarify", "ignore"):
        raise ValueError("action must be one of: accept, reject, partial_accept, clarify, ignore")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT qr.*, r.rfx_number, v.name AS vendor_name, v.email AS vendor_email, v.vendor_code
                FROM quotation_revisions qr
                JOIN rfx r ON r.id = qr.rfx_id AND r.deleted_at IS NULL
                JOIN vendors v ON v.id = qr.vendor_id
                WHERE qr.id = %s AND qr.rfx_id = %s AND qr.deleted_at IS NULL
                FOR UPDATE OF qr
                """,
                (revision_id, rfx_id),
            )
            rev = cur.fetchone()
            if not rev:
                raise KeyError("Quotation revision not found.")
            if rev["status"] not in ("pending_review", "clarification_requested"):
                raise ValueError(f"Revision is already finalized with status '{rev['status']}'.")

            rfx_num = int(rev["rfx_number"])
            display_ref = format_display_ref(rfx_num)
            vendor_id: UUID = rev["vendor_id"]
            prev_ver_id: UUID | None = rev["previous_doc_version_id"]
            new_ver_id: UUID = rev["new_doc_version_id"]
            clean_note = rationale.strip() or f"Buyer action: {action}"
            now_ts = datetime.now(timezone.utc)

            if action == "clarify":
                models = resolve_models()
                changed = [d for d in (rev["diff_jsonb"] or []) if d.get("change_type") in ("modified_price", "added", "removed", "ambiguous")]
                summary_lines = "; ".join(f"Line #{d['line_number']}: {d.get('previous_raw')} → {d.get('new_raw')}" for d in changed[:8])
                draft = call_structured(
                    model_id=models.copilot,
                    system_prompt="Write a concise Indian B2B procurement clarification email referencing the RFx ID and revised lines.",
                    user_text=f"{display_ref}, Vendor {rev['vendor_name']}. Disputed changes: {summary_lines}. Note: {clean_note}",
                    response_model=ClarificationDraft,
                )
                subj = draft.parsed.subject if (draft.status == "succeeded" and draft.parsed) else f"{display_ref} — Clarification on Revised Quotation"
                body = draft.parsed.body_text if (draft.status == "succeeded" and draft.parsed) else f"Dear {rev['vendor_name']},\n\nRegarding {display_ref}, please clarify the revised quotation lines ({summary_lines}).\n{clean_note}"
                cur.execute(
                    """
                    INSERT INTO emails (rfx_id, vendor_id, direction, email_type, subject, body_text, to_addr, status, is_stubbed)
                    VALUES (%s, %s, 'outbound', 'clarification_request', %s, %s, %s, 'draft', TRUE)
                    RETURNING id
                    """,
                    (rfx_id, vendor_id, subj, body, rev["vendor_email"]),
                )
                email_id = cur.fetchone()["id"]
                cur.execute(
                    "UPDATE quotation_revisions SET status = 'clarification_requested', review_note = %s, reviewed_by = %s, reviewed_at = %s WHERE id = %s",
                    (clean_note, actor, now_ts, revision_id),
                )
                cur.execute(
                    """
                    INSERT INTO decisions (rfx_id, action_type, target_table, target_id, new_value_jsonb, rationale, actor, clarification_email_id)
                    VALUES (%s, 'draft_clarification', 'quotation_revisions', %s, %s::jsonb, %s, %s, %s)
                    RETURNING id
                    """,
                    (rfx_id, str(revision_id), json.dumps({"status": "clarification_requested"}), clean_note, actor, email_id),
                )
                dec_id = cur.fetchone()["id"]
                _log_audit(rfx_id, rfx_num, "revision_clarification_requested", revision_id, clean_note, {"email_id": str(email_id)}, actor=actor)
                return {"revision_id": str(revision_id), "status": "clarification_requested", "decision_id": str(dec_id), "draft_email": {"id": str(email_id), "subject": subj, "body_text": body}}

            if action == "ignore":
                cur.execute(
                    "UPDATE document_versions SET revision_status = 'ignored' WHERE id = %s",
                    (new_ver_id,),
                )
                cur.execute(
                    "UPDATE extracted_values SET is_active = FALSE, revision_status = 'ignored' WHERE document_version_id = %s",
                    (new_ver_id,),
                )
                cur.execute(
                    "UPDATE extracted_header_terms SET is_active = FALSE, revision_status = 'ignored' WHERE document_version_id = %s",
                    (new_ver_id,),
                )
                cur.execute(
                    "UPDATE quotation_revisions SET status = 'ignored', review_note = %s, reviewed_by = %s, reviewed_at = %s WHERE id = %s",
                    (clean_note, actor, now_ts, revision_id),
                )
                cur.execute(
                    "UPDATE issues SET status = 'dismissed', resolved_at = %s WHERE rfx_id = %s AND dedup_key = %s",
                    (now_ts, rfx_id, f"pending_rev:{revision_id}"),
                )
                cur.execute(
                    """
                    INSERT INTO decisions (rfx_id, action_type, target_table, target_id, previous_value_jsonb, new_value_jsonb, rationale, actor)
                    VALUES (%s, 'ignore_revision', 'quotation_revisions', %s, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id
                    """,
                    (rfx_id, str(revision_id), json.dumps({"status": rev["status"]}), json.dumps({"status": "ignored", "not_considered": True, "kept_doc_version_id": str(prev_ver_id) if prev_ver_id else None}), clean_note, actor),
                )
                dec_id = cur.fetchone()["id"]
                cur.execute("UPDATE quotation_revisions SET decision_id = %s WHERE id = %s", (dec_id, revision_id))
                _log_audit(rfx_id, rfx_num, "revision_ignored", revision_id, clean_note, {"kept_previous_version": str(prev_ver_id) if prev_ver_id else None, "ignored_doc_version": str(new_ver_id)}, actor=actor)
                return {"revision_id": str(revision_id), "status": "ignored", "decision_id": str(dec_id), "recalculated": False}

            if action == "reject":
                cur.execute(
                    "UPDATE document_versions SET revision_status = 'rejected' WHERE id = %s",
                    (new_ver_id,),
                )
                cur.execute(
                    "UPDATE extracted_values SET is_active = FALSE, revision_status = 'rejected' WHERE document_version_id = %s",
                    (new_ver_id,),
                )
                cur.execute(
                    "UPDATE quotation_revisions SET status = 'rejected', review_note = %s, reviewed_by = %s, reviewed_at = %s WHERE id = %s",
                    (clean_note, actor, now_ts, revision_id),
                )
                cur.execute(
                    "UPDATE issues SET status = 'dismissed', resolved_at = %s WHERE rfx_id = %s AND dedup_key = %s",
                    (now_ts, rfx_id, f"pending_rev:{revision_id}"),
                )
                cur.execute(
                    """
                    INSERT INTO decisions (rfx_id, action_type, target_table, target_id, previous_value_jsonb, new_value_jsonb, rationale, actor)
                    VALUES (%s, 'reject_revision', 'quotation_revisions', %s, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id
                    """,
                    (rfx_id, str(revision_id), json.dumps({"status": rev["status"]}), json.dumps({"status": "rejected", "kept_doc_version_id": str(prev_ver_id)}), clean_note, actor),
                )
                dec_id = cur.fetchone()["id"]
                cur.execute("UPDATE quotation_revisions SET decision_id = %s WHERE id = %s", (dec_id, revision_id))
                _log_audit(rfx_id, rfx_num, "revision_rejected", revision_id, clean_note, {"kept_previous_version": str(prev_ver_id)}, actor=actor)
                return {"revision_id": str(revision_id), "status": "rejected", "decision_id": str(dec_id), "recalculated": False}

            if action == "accept":
                if rev["revision_kind"] == "partial_amendment":
                    # Partial amendment supersedes only the lines present in new_ver_id!
                    cur.execute(
                        "SELECT DISTINCT matched_line_item_id FROM extracted_values WHERE document_version_id = %s AND matched_line_item_id IS NOT NULL",
                        (new_ver_id,),
                    )
                    affected_lines = [r["matched_line_item_id"] for r in cur.fetchall()]
                    if affected_lines:
                        cur.execute(
                            "UPDATE extracted_values SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND matched_line_item_id = ANY(%s) AND is_active = TRUE AND document_version_id <> %s",
                            (rfx_id, vendor_id, affected_lines, new_ver_id),
                        )
                    cur.execute(
                        "UPDATE extracted_values SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s AND matched_line_item_id IS NOT NULL",
                        (new_ver_id,),
                    )
                else:
                    if prev_ver_id:
                        cur.execute("UPDATE document_versions SET revision_status = 'superseded' WHERE id = %s", (prev_ver_id,))
                        cur.execute(
                            "UPDATE extracted_values SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE AND document_version_id <> %s",
                            (rfx_id, vendor_id, new_ver_id),
                        )
                        cur.execute(
                            "UPDATE extracted_header_terms SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE AND document_version_id <> %s",
                            (rfx_id, vendor_id, new_ver_id),
                        )
                    cur.execute("UPDATE extracted_values SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s", (new_ver_id,))
                    cur.execute("UPDATE extracted_header_terms SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s", (new_ver_id,))

                cur.execute("UPDATE document_versions SET revision_status = 'accepted' WHERE id = %s", (new_ver_id,))
                cur.execute(
                    "UPDATE quotation_revisions SET status = 'accepted', review_note = %s, reviewed_by = %s, reviewed_at = %s WHERE id = %s",
                    (clean_note, actor, now_ts, revision_id),
                )
                cur.execute(
                    "UPDATE issues SET status = 'confirmed', resolved_at = %s WHERE rfx_id = %s AND dedup_key = %s",
                    (now_ts, rfx_id, f"pending_rev:{revision_id}"),
                )
                cur.execute(
                    """
                    INSERT INTO decisions (rfx_id, action_type, target_table, target_id, previous_value_jsonb, new_value_jsonb, rationale, actor)
                    VALUES (%s, 'accept_revision', 'quotation_revisions', %s, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id
                    """,
                    (rfx_id, str(revision_id), json.dumps({"previous_doc_version_id": str(prev_ver_id)}), json.dumps({"accepted_doc_version_id": str(new_ver_id), "status": "accepted"}), clean_note, actor),
                )
                dec_id = cur.fetchone()["id"]
                cur.execute("UPDATE quotation_revisions SET decision_id = %s WHERE id = %s", (dec_id, revision_id))
                new_status = "accepted"
                audit_evt = "revision_accepted"
            else:
                # partial_accept: accept ONLY buyer-selected lines via immutable accepted_amendments
                if not selected_line_item_ids:
                    raise ValueError("Select at least one line item for partial acceptance.")
                cur.execute(
                    """
                    INSERT INTO decisions (rfx_id, action_type, target_table, target_id, previous_value_jsonb, new_value_jsonb, rationale, actor)
                    VALUES (%s, 'partial_accept_revision', 'quotation_revisions', %s, %s::jsonb, %s::jsonb, %s, %s)
                    RETURNING id
                    """,
                    (
                        rfx_id, str(revision_id),
                        json.dumps({"previous_doc_version_id": str(prev_ver_id)}),
                        json.dumps({"selected_line_item_ids": [str(x) for x in selected_line_item_ids], "status": "partially_accepted"}),
                        clean_note, actor,
                    ),
                )
                dec_id = cur.fetchone()["id"]
                diff_by_line = {d["line_item_id"]: d for d in (rev["diff_jsonb"] or [])}
                for lid in selected_line_item_ids:
                    cur.execute(
                        "UPDATE extracted_values SET is_active = FALSE, revision_status = 'superseded' WHERE rfx_id = %s AND vendor_id = %s AND matched_line_item_id = %s AND is_active = TRUE AND document_version_id <> %s",
                        (rfx_id, vendor_id, lid, new_ver_id),
                    )
                    cur.execute(
                        "UPDATE extracted_values SET is_active = TRUE, revision_status = 'accepted' WHERE document_version_id = %s AND matched_line_item_id = %s",
                        (new_ver_id, lid),
                    )
                    drow = diff_by_line.get(str(lid)) or {}
                    cur.execute(
                        """
                        INSERT INTO accepted_amendments (
                            rfx_id, vendor_id, revision_id, rfx_line_item_id,
                            previous_extracted_value_id, new_extracted_value_id,
                            field_changed, previous_value_jsonb, accepted_value_jsonb, decision_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'unit_price', %s::jsonb, %s::jsonb, %s)
                        """,
                        (
                            rfx_id, vendor_id, revision_id, lid,
                            UUID(drow["previous_extracted_value_id"]) if drow.get("previous_extracted_value_id") else None,
                            UUID(drow["new_extracted_value_id"]) if drow.get("new_extracted_value_id") else None,
                            json.dumps({"raw": drow.get("previous_raw"), "unit_inr": drow.get("previous_unit_inr")}),
                            json.dumps({"raw": drow.get("new_raw"), "unit_inr": drow.get("new_unit_inr")}),
                            dec_id,
                        ),
                    )
                cur.execute(
                    "UPDATE extracted_values SET is_active = FALSE, revision_status = 'rejected' WHERE document_version_id = %s AND (matched_line_item_id IS NULL OR NOT (matched_line_item_id = ANY(%s)))",
                    (new_ver_id, selected_line_item_ids),
                )
                cur.execute(
                    "UPDATE quotation_revisions SET status = 'partially_accepted', decision_id = %s, review_note = %s, reviewed_by = %s, reviewed_at = %s WHERE id = %s",
                    (dec_id, clean_note, actor, now_ts, revision_id),
                )
                cur.execute(
                    "UPDATE issues SET status = 'confirmed', resolved_at = %s WHERE rfx_id = %s AND dedup_key = %s",
                    (now_ts, rfx_id, f"pending_rev:{revision_id}"),
                )
                new_status = "partially_accepted"
                audit_evt = "revision_partially_accepted"

    recalc = run_recalculation(rfx_id, trigger_reason=f"revision_{new_status}")
    sync_issues_from_state(rfx_id)
    _log_audit(rfx_id, rfx_num, audit_evt, revision_id, clean_note, {"decision_id": str(dec_id), "status": new_status}, actor=actor)
    return {
        "revision_id": str(revision_id),
        "status": new_status,
        "decision_id": str(dec_id),
        "recalculated": True,
        "recalc": recalc,
    }
