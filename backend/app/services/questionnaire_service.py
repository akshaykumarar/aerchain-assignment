"""Org-default questionnaire templates and full per-RFx questionnaire CRUD/reordering."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn


def _ser_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, UUID):
            out[k] = str(v)
        elif hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def list_default_templates() -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM default_questionnaire_templates
                WHERE deleted_at IS NULL AND is_active = TRUE
                ORDER BY q_num ASC
                """
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def upsert_default_template(payload: dict[str, Any]) -> dict[str, Any]:
    qtext = str(payload.get("question_text") or "").strip()
    if not qtext:
        raise ValueError("question_text is required.")
    category = str(payload.get("category") or "General").strip()
    is_mandatory = bool(payload.get("is_mandatory", False))
    requires_attachment = bool(payload.get("requires_attachment", False))
    required_cert_type = str(payload.get("required_cert_type")).strip().upper() if payload.get("required_cert_type") else None
    expected_answer_type = str(payload.get("expected_answer_type") or "yes_no").strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            if payload.get("q_num"):
                q_num = int(payload["q_num"])
            else:
                cur.execute("SELECT COALESCE(MAX(q_num), 0) + 1 AS nxt FROM default_questionnaire_templates WHERE deleted_at IS NULL")
                q_num = int(cur.fetchone()["nxt"])
            cur.execute(
                """
                INSERT INTO default_questionnaire_templates
                    (q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type, is_active, deleted_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, NULL)
                ON CONFLICT (q_num) DO UPDATE SET
                    category = EXCLUDED.category,
                    question_text = EXCLUDED.question_text,
                    is_mandatory = EXCLUDED.is_mandatory,
                    requires_attachment = EXCLUDED.requires_attachment,
                    required_cert_type = EXCLUDED.required_cert_type,
                    expected_answer_type = EXCLUDED.expected_answer_type,
                    is_active = TRUE,
                    deleted_at = NULL,
                    updated_at = NOW()
                RETURNING *
                """,
                (q_num, category, qtext, is_mandatory, requires_attachment, required_cert_type, expected_answer_type),
            )
            return _ser_row(dict(cur.fetchone()))


def seed_default_questions_for_rfx_cur(cur: Any, rfx_id: UUID) -> int:
    """Seed org-default questionnaire rows into a new RFx inside an active DB transaction."""
    cur.execute(
        """
        SELECT q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type
        FROM default_questionnaire_templates
        WHERE deleted_at IS NULL AND is_active = TRUE
        ORDER BY q_num ASC
        """
    )
    templates = list(cur.fetchall())
    inserted = 0
    for t in templates:
        cur.execute(
            """
            INSERT INTO questionnaire_questions (
                rfx_id, q_num, category, question_text, is_mandatory,
                requires_attachment, required_cert_type, expected_answer_type
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (rfx_id, q_num) DO NOTHING
            """,
            (
                rfx_id,
                t["q_num"],
                t["category"],
                t["question_text"],
                t["is_mandatory"],
                t["requires_attachment"],
                t["required_cert_type"],
                t["expected_answer_type"],
            ),
        )
        inserted += cur.rowcount
    return inserted


class QuestionnaireLockedError(ValueError):
    """Raised when attempting to modify a questionnaire after it was locked for Suppliers & Invites."""


def _ensure_questionnaire_unlocked_cur(cur: Any, rfx_id: UUID) -> None:
    """Raise QuestionnaireLockedError if the RFx questionnaire is already locked."""
    cur.execute(
        "SELECT rfx_number, questionnaire_locked_at FROM rfx WHERE id = %s AND deleted_at IS NULL",
        (rfx_id,),
    )
    row = cur.fetchone()
    if not row:
        raise KeyError("Active RFx not found.")
    if row["questionnaire_locked_at"] is not None:
        raise QuestionnaireLockedError(
            f"RFx #{int(row['rfx_number'])} questionnaire is locked (read-only) because Suppliers & Invites has started."
        )


def is_questionnaire_locked(rfx_id: UUID) -> bool:
    """Return True if the RFx questionnaire is durably locked."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT questionnaire_locked_at FROM rfx WHERE id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            row = cur.fetchone()
            return bool(row and row["questionnaire_locked_at"] is not None)


def lock_questionnaire(rfx_id: UUID, actor: str = "buyer") -> dict[str, Any]:
    """Durably lock the RFx questionnaire (idempotent; preserves original lock timestamp)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, rfx_number, questionnaire_locked_at, questionnaire_locked_by FROM rfx WHERE id = %s AND deleted_at IS NULL FOR UPDATE",
                (rfx_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("Active RFx not found.")
            if row["questionnaire_locked_at"] is not None:
                return {
                    "locked": True,
                    "already_locked": True,
                    "questionnaire_locked_at": row["questionnaire_locked_at"].isoformat(),
                    "questionnaire_locked_by": row["questionnaire_locked_by"] or actor,
                }
            cur.execute(
                """
                UPDATE rfx
                SET questionnaire_locked_at = NOW(),
                    questionnaire_locked_by = %s,
                    updated_at = NOW()
                WHERE id = %s
                RETURNING questionnaire_locked_at, questionnaire_locked_by
                """,
                (actor, rfx_id),
            )
            updated = cur.fetchone()
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'questionnaire', %s, 'questionnaire_updated', %s, 'Questionnaire locked on transition to Suppliers & Invites', %s::jsonb)
                """,
                (
                    rfx_id,
                    int(row["rfx_number"]),
                    rfx_id,
                    actor,
                    json.dumps({"locked": True, "display_ref": f"RFx #{int(row['rfx_number'])}"}),
                ),
            )
            return {
                "locked": True,
                "already_locked": False,
                "questionnaire_locked_at": updated["questionnaire_locked_at"].isoformat(),
                "questionnaire_locked_by": updated["questionnaire_locked_by"],
            }


def add_rfx_question(rfx_id: UUID, payload: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    """Add a custom question to an RFx questionnaire."""
    qtext = str(payload.get("question_text") or "").strip()
    if not qtext:
        raise ValueError("question_text is required.")
    category = str(payload.get("category") or "General").strip()
    is_mandatory = bool(payload.get("is_mandatory", False))
    requires_attachment = bool(payload.get("requires_attachment", False))
    required_cert_type = str(payload.get("required_cert_type")).strip().upper() if payload.get("required_cert_type") else None
    expected_answer_type = str(payload.get("expected_answer_type") or "text").strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            _ensure_questionnaire_unlocked_cur(cur, rfx_id)
            # Allocate next q_num across ALL rows (including soft-deleted) to respect UNIQUE(rfx_id, q_num)
            cur.execute("SELECT COALESCE(MAX(q_num), 0) + 1 AS nxt FROM questionnaire_questions WHERE rfx_id = %s", (rfx_id,))
            nxt = int(cur.fetchone()["nxt"])
            cur.execute(
                """
                INSERT INTO questionnaire_questions (
                    rfx_id, q_num, category, question_text, is_mandatory,
                    requires_attachment, required_cert_type, expected_answer_type
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (rfx_id, nxt, category, qtext, is_mandatory, requires_attachment, required_cert_type, expected_answer_type),
            )
            row = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, 'questionnaire_question', %s, 'questionnaire_updated', %s, 'Question added', %s::jsonb)
                """,
                (rfx_id, row["id"], actor, json.dumps({"q_num": nxt, "category": category})),
            )
            return _ser_row(row)


def soft_delete_rfx_question(rfx_id: UUID, question_id: UUID, actor: str = "buyer") -> dict[str, Any]:
    """Soft-delete one questionnaire question from an RFx (preserves immutable history)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            _ensure_questionnaire_unlocked_cur(cur, rfx_id)
            cur.execute(
                """
                UPDATE questionnaire_questions
                SET deleted_at = NOW()
                WHERE id = %s AND rfx_id = %s AND deleted_at IS NULL
                RETURNING id, q_num
                """,
                (question_id, rfx_id),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("Question not found.")
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, 'questionnaire_question', %s, 'questionnaire_updated', %s, 'Question deleted', %s::jsonb)
                """,
                (rfx_id, row["id"], actor, json.dumps({"q_num": int(row["q_num"])})),
            )
            return {"deleted": True, "id": str(row["id"])}


def reorder_rfx_questions(rfx_id: UUID, ordered_question_ids: list[UUID], actor: str = "buyer") -> list[dict[str, Any]]:
    """Reorder active questions atomically without colliding with UNIQUE(rfx_id, q_num)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            _ensure_questionnaire_unlocked_cur(cur, rfx_id)
            cur.execute(
                "SELECT id FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY q_num ASC",
                (rfx_id,),
            )
            active_ids = [r["id"] for r in cur.fetchall()]
            active_set = set(active_ids)
            provided = [qid for qid in ordered_question_ids if qid in active_set]
            for qid in active_ids:
                if qid not in provided:
                    provided.append(qid)
            # Offset high first to avoid UNIQUE(rfx_id, q_num) conflicts
            cur.execute("SELECT COALESCE(MAX(q_num), 0) + 1000 AS base FROM questionnaire_questions WHERE rfx_id = %s", (rfx_id,))
            base = int(cur.fetchone()["base"])
            for idx, qid in enumerate(provided):
                cur.execute(
                    "UPDATE questionnaire_questions SET q_num = %s WHERE id = %s AND rfx_id = %s",
                    (base + idx, qid, rfx_id),
                )
            for idx, qid in enumerate(provided, start=1):
                cur.execute(
                    "UPDATE questionnaire_questions SET q_num = %s WHERE id = %s AND rfx_id = %s",
                    (idx, qid, rfx_id),
                )
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, 'questionnaire', %s, 'questionnaire_updated', %s, 'Questions reordered', %s::jsonb)
                """,
                (rfx_id, rfx_id, actor, json.dumps({"count": len(provided)})),
            )
            cur.execute(
                "SELECT * FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY q_num ASC",
                (rfx_id,),
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]


def reset_rfx_questions_to_defaults(rfx_id: UUID, actor: str = "buyer") -> list[dict[str, Any]]:
    """Soft-delete current active questions and seed fresh org defaults cleanly."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            _ensure_questionnaire_unlocked_cur(cur, rfx_id)
            cur.execute(
                "UPDATE questionnaire_questions SET deleted_at = NOW() WHERE rfx_id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            cur.execute("SELECT COALESCE(MAX(q_num), 0) + 100 AS base FROM questionnaire_questions WHERE rfx_id = %s", (rfx_id,))
            offset = int(cur.fetchone()["base"])
            # Shift soft-deleted q_nums out of range so fresh 1..N don't collide with UNIQUE(rfx_id, q_num)
            cur.execute(
                "UPDATE questionnaire_questions SET q_num = q_num + %s WHERE rfx_id = %s AND deleted_at IS NOT NULL AND q_num < 1000",
                (offset, rfx_id),
            )
            seed_default_questions_for_rfx_cur(cur, rfx_id)
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, 'questionnaire', %s, 'questionnaire_updated', %s, 'Reset to org defaults', '{}'::jsonb)
                """,
                (rfx_id, rfx_id, actor),
            )
            cur.execute(
                "SELECT * FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY q_num ASC",
                (rfx_id,),
            )
            return [_ser_row(dict(r)) for r in cur.fetchall()]
