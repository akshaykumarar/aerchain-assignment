"""RFx Co-pilot conversational drafting, missing-info questioning, editing & approval lock."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.tools.openai_client import call_structured, resolve_models

COPILOT_SYSTEM_PROMPT = """You are an experienced procurement manager and category co-pilot helping a buyer run a real-world RFx end-to-end.
Review the buyer's message and the current structured RFx snapshot.
Think like a veteran buyer who protects margins, continuity of supply, and audit defensibility:
- Ask ONLY questions about missing or unclear information that materially affects Total Landed Cost (TCO) or quote comparability:
  specs/GSM/weights/dimensions, delivery location (state/country), shipping responsibility & incoterms, interstate/import tolls & duties,
  tax/GST basis, payment/credit days (working capital), turnaround/lead time, MOQ, quote validity, and mandatory quality/lab proofs.
- Remind buyers to verify unanswered questionnaire items and send the org-standard Excel quote template when helpful.
- Flag any vendor history risks (e.g., USD-only quoting, ex-works shipping exclusions, long lead times, conditional volume rebates).
- Never invent prices or vendor quotes.
- Return concise, practical guidance in assistant_reply and up to 4 sharp clarifying questions in material_missing_questions.
- If the RFx already defines enough to go out cleanly, say so and set ready_to_approve=true.
"""


class CopilotQuestion(BaseModel):
    topic: str
    question: str
    why_material: str


class CopilotReplyPayload(BaseModel):
    assistant_reply: str
    material_missing_questions: list[CopilotQuestion] = Field(default_factory=list)
    suggested_scope_note: str | None = None
    ready_to_approve: bool = False


def _dec_str(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v.normalize()) if v != 0 else "0"
    if isinstance(v, UUID):
        return str(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def get_rfx_full(rfx_id: UUID) -> dict[str, Any]:
    """Fetch complete editable RFx (header, 30 lines, 10 questions, versions)."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("RFx not found")
            cur.execute("SELECT * FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL ORDER BY line_number", (rfx_id,))
            lines = list(cur.fetchall())
            cur.execute("SELECT * FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY q_num", (rfx_id,))
            questions = list(cur.fetchall())
            cur.execute("SELECT version_num, change_note, approved_at, created_at FROM rfx_versions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY version_num DESC LIMIT 5", (rfx_id,))
            versions = list(cur.fetchall())

    rfx_payload = {k: _dec_str(v) for k, v in rfx.items()}
    rfx_payload["display_ref"] = f"RFx #{int(rfx['rfx_number'])}"
    return {
        "rfx": rfx_payload,
        "lines": [{k: _dec_str(v) for k, v in l.items()} for l in lines],
        "questions": [{k: _dec_str(v) for k, v in q.items()} for q in questions],
        "versions": [{k: _dec_str(v) for k, v in vrow.items()} for vrow in versions],
    }


def update_rfx_header(rfx_id: UUID, patch: dict[str, Any]) -> dict[str, Any]:
    """Edit RFx header commercial terms, delivery office, and scope."""
    allowed = {
        "title", "description", "delivery_location", "buyer_state", "buyer_country",
        "incoterm_freight_basis", "tax_treatment", "payment_terms",
        "validity_days", "contract_duration_months",
    }
    updates = {k: v for k, v in patch.items() if k in allowed and v is not None}
    office_changed = False
    new_office_id = patch.get("delivery_office_id")
    if new_office_id:
        from backend.app.services.org_service import get_office_with_org
        office = get_office_with_org(UUID(str(new_office_id)))
        updates["delivery_office_id"] = UUID(str(new_office_id))
        addr_bits = [office.get("office_name"), office.get("address_line"), office.get("city"), office.get("state")]
        updates["delivery_location"] = ", ".join(str(b).strip() for b in addr_bits if b and str(b).strip())
        updates["buyer_state"] = str(office.get("state") or "")
        updates["buyer_country"] = str(office.get("country") or "IN").upper()
        updates["buyer_company"] = str(office.get("org_legal_name") or "")
        office_changed = True
    if not updates:
        return {"updated": False}
    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE rfx SET {set_clause}, updated_at = NOW() WHERE id = %s RETURNING id",
                [*updates.values(), rfx_id],
            )
            if not cur.fetchone():
                raise KeyError("RFx not found")
            if office_changed:
                cur.execute(
                    """
                    INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                    VALUES (%s, 'rfx', %s, 'rfx_office_changed', 'buyer', 'Changed delivery office', %s::jsonb)
                    """,
                    (rfx_id, rfx_id, json.dumps({"delivery_office_id": str(new_office_id), "buyer_state": updates["buyer_state"]})),
                )
    if office_changed:
        try:
            from backend.app.services.tco_service import recompute_rfx_tco
            recompute_rfx_tco(rfx_id)
        except Exception:
            pass
    return {"updated": True, "fields": [str(k) for k in updates.keys()], "office_changed": office_changed}


def update_rfx_line(rfx_id: UUID, line_id: UUID, patch: dict[str, Any]) -> dict[str, Any]:
    """Edit one RFx line item specification."""
    allowed = {"description", "gsm_label", "print_spec", "nominal_weight_kg", "annual_qty", "notes"}
    updates = {k: v for k, v in patch.items() if k in allowed}
    if not updates:
        return {"updated": False}
    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE rfx_line_items SET {set_clause} WHERE id = %s AND rfx_id = %s RETURNING id",
                [*updates.values(), line_id, rfx_id],
            )
            if not cur.fetchone():
                raise KeyError("RFx line not found")
    return {"updated": True, "fields": list(updates.keys())}


def update_question(rfx_id: UUID, question_id: UUID, patch: dict[str, Any]) -> dict[str, Any]:
    """Edit questionnaire text, mandatory gate, or attachment requirement (blocked once locked)."""
    from backend.app.services.questionnaire_service import _ensure_questionnaire_unlocked_cur

    allowed = {"question_text", "is_mandatory", "requires_attachment"}
    updates = {k: v for k, v in patch.items() if k in allowed and v is not None}
    if not updates:
        return {"updated": False}
    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _ensure_questionnaire_unlocked_cur(cur, rfx_id)
            cur.execute(
                f"UPDATE questionnaire_questions SET {set_clause} WHERE id = %s AND rfx_id = %s AND deleted_at IS NULL RETURNING id",
                [*updates.values(), question_id, rfx_id],
            )
            if not cur.fetchone():
                raise KeyError("Question not found")
    return {"updated": True}


def approve_rfx(rfx_id: UUID, change_note: str = "Approved by category buyer") -> dict[str, Any]:
    """Snapshot RFx into immutable rfx_versions and log approval in decisions."""
    full = get_rfx_full(rfx_id)
    with get_conn() as conn:
        with conn.cursor() as cur:
            next_ver = int(full["rfx"]["current_version_num"]) + 1
            cur.execute(
                """
                INSERT INTO rfx_versions (rfx_id, version_num, snapshot_jsonb, change_note, approved_at)
                VALUES (%s, %s, %s::jsonb, %s, NOW())
                RETURNING id
                """,
                (rfx_id, next_ver, json.dumps(full), change_note),
            )
            ver_id = cur.fetchone()["id"]
            cur.execute(
                "UPDATE rfx SET status = 'approved', current_version_num = %s, approved_at = NOW(), updated_at = NOW() WHERE id = %s",
                (next_ver, rfx_id),
            )
            cur.execute(
                """
                INSERT INTO decisions (rfx_id, action_type, target_table, target_id, new_value_jsonb, rationale)
                VALUES (%s, 'approve_rfx', 'rfx', %s, %s::jsonb, %s)
                RETURNING id
                """,
                (rfx_id, str(rfx_id), json.dumps({"version_num": next_ver, "rfx_version_id": str(ver_id)}), change_note),
            )
            dec_id = cur.fetchone()["id"]
    return {"version_num": next_ver, "decision_id": str(dec_id), "status": "approved"}


def chat_rfx_copilot(rfx_id: UUID, buyer_message: str) -> dict[str, Any]:
    """Generate dynamic comparability-critical missing-info questions using live OpenAI."""
    full = get_rfx_full(rfx_id)
    missing_weights = [l["line_number"] for l in full["lines"] if l["nominal_weight_kg"] is None]
    compact_ctx = (
        f"RFx: {full['rfx']['display_ref']} — {full['rfx']['title']}\n"
        f"Delivery: {full['rfx']['delivery_location'] or '[MISSING]'}\n"
        f"Freight/Incoterm: {full['rfx']['incoterm_freight_basis'] or '[MISSING]'}\n"
        f"Tax: {full['rfx']['tax_treatment'] or '[MISSING]'}\n"
        f"Payment: {full['rfx']['payment_terms'] or '[MISSING]'}\n"
        f"Validity: {full['rfx']['validity_days']} days | Duration: {full['rfx']['contract_duration_months']} months\n"
        f"Total Lines: {len(full['lines'])} | Lines MISSING nominal weight: {missing_weights}\n"
        f"Mandatory Questionnaire Items: {sum(1 for q in full['questions'] if q['is_mandatory'])} of {len(full['questions'])}\n"
        f"Buyer message: {buyer_message}"
    )
    models = resolve_models()
    res = call_structured(
        model_id=models.copilot,
        system_prompt=COPILOT_SYSTEM_PROMPT,
        user_text=compact_ctx,
        response_model=CopilotReplyPayload,
    )
    if res.status != "succeeded" or res.parsed is None:
        return {
            "assistant_reply": f"OpenAI co-pilot unavailable: {res.error_message}",
            "material_missing_questions": [],
            "ready_to_approve": False,
            "model_id": res.model_id,
        }
    return {**res.parsed.model_dump(), "model_id": res.model_id}
