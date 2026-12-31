"""Setup, line-items, questionnaire, approval, lock, and vendor-invite agent skill."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.app.services.agent_skills.resolvers import (
    resolve_line_id,
    resolve_office_id,
    resolve_question_id,
    resolve_vendor_id,
)
from backend.app.services.comms_service import generate_vendor_rfx_emails
from backend.app.services.line_import_service import commit_rfx_line_import
from backend.app.services.questionnaire_service import (
    add_rfx_question,
    lock_questionnaire,
    reorder_rfx_questions,
    reset_rfx_questions_to_defaults,
    soft_delete_rfx_question,
)
from backend.app.services.rfx_copilot_service import (
    approve_rfx,
    update_question,
    update_rfx_header,
    update_rfx_line,
)
from backend.app.db.connection import get_conn


def execute_setup_action(rfx_id: UUID, action_kind: str, payload: dict[str, Any], *, actor: str = "buyer") -> dict[str, Any]:
    """Execute a buyer-confirmed setup, line, questionnaire, or invite action."""
    if action_kind == "update_rfx_header":
        patch = dict(payload)
        if patch.get("office_ref") and not patch.get("delivery_office_id"):
            patch["delivery_office_id"] = str(resolve_office_id(str(patch.pop("office_ref"))))
        return update_rfx_header(rfx_id, patch)

    if action_kind == "update_rfx_line":
        line_ref = payload.get("line_id") or payload.get("line_ref") or payload.get("line_number")
        if line_ref is None:
            raise ValueError("line_ref (line number, item_code, or UUID) is required.")
        lid = resolve_line_id(rfx_id, line_ref)
        patch = {k: v for k, v in payload.items() if k not in ("line_id", "line_ref", "line_number")}
        return update_rfx_line(rfx_id, lid, patch)

    if action_kind == "create_or_import_rfx_lines":
        lines = payload.get("lines") or []
        return commit_rfx_line_import(rfx_id, lines, actor=actor)

    if action_kind == "manage_questionnaire":
        op = str(payload.get("op") or "").strip().lower()
        if op == "add":
            return add_rfx_question(rfx_id, dict(payload.get("question") or payload), actor=actor)
        if op == "edit":
            qid = resolve_question_id(rfx_id, payload.get("question_ref") or payload.get("question_id") or "")
            patch = dict(payload.get("patch") or {k: v for k, v in payload.items() if k not in ("op", "question_ref", "question_id")})
            return update_question(rfx_id, qid, patch)
        if op == "delete":
            qid = resolve_question_id(rfx_id, payload.get("question_ref") or payload.get("question_id") or "")
            return soft_delete_rfx_question(rfx_id, qid, actor=actor)
        if op == "reorder":
            refs = payload.get("ordered_question_refs") or payload.get("ordered_question_ids") or []
            ids = [resolve_question_id(rfx_id, r) for r in refs]
            return {"questions": reorder_rfx_questions(rfx_id, ids, actor=actor)}
        if op == "reset_defaults":
            return {"questions": reset_rfx_questions_to_defaults(rfx_id, actor=actor)}
        raise ValueError(f"Unsupported questionnaire op {op!r}. Use add | edit | delete | reorder | reset_defaults.")

    if action_kind == "approve_rfx_setup":
        note = str(payload.get("change_note") or payload.get("rationale") or "Approved via Procurement Agent")
        return approve_rfx(rfx_id, note)

    if action_kind == "lock_questionnaire_and_invite":
        lock_info = lock_questionnaire(rfx_id, actor=actor)
        created = generate_vendor_rfx_emails(rfx_id)
        return {**lock_info, "emails_created_count": len(created), "emails": created, "is_stubbed": True}

    if action_kind == "invite_org_vendors":
        refs = payload.get("vendor_refs") or payload.get("vendor_ids") or []
        if not refs:
            raise ValueError("Provide at least one vendor_ref (code, name, or UUID) to invite.")
        vids = [resolve_vendor_id(rfx_id, str(r), org_wide=True) for r in refs]
        lock_info = lock_questionnaire(rfx_id, actor=actor)
        linked: list[str] = []
        with get_conn() as conn:
            with conn.cursor() as cur:
                for vid in vids:
                    cur.execute(
                        """
                        INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status)
                        VALUES (%s, %s, 'pending')
                        ON CONFLICT (rfx_id, vendor_id) DO UPDATE SET deleted_at = NULL, updated_at = NOW()
                        RETURNING vendor_id
                        """,
                        (rfx_id, vid),
                    )
                    linked.append(str(cur.fetchone()["vendor_id"]))
        created = generate_vendor_rfx_emails(rfx_id)
        return {**lock_info, "linked_count": len(linked), "emails_created_count": len(created), "is_stubbed": True}

    raise ValueError(f"Unknown setup action_kind {action_kind!r}")
