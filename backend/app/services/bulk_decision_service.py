"""Bulk buyer decision listing & consolidated execution for 50+ line items/questions/issues.

Supports:
- `issues`: open issues across lines/vendors (confirm, correct, set_assumption, draft_clarification, dismiss)
- `price_confirmations`: current normalized cells needing confirmation/override (incl. ambiguous/missing/assumed)
- `unanswered_questions`: missing/unverified mandatory & optional questionnaire responses per vendor
- `pending_revisions`: pending quotation revisions & email-body conflicts (accept, reject, clarify, ignore)

All decisions log immutably to PostgreSQL `decisions`, and recalculation + issue sync runs
strictly ONCE after the entire batch completes (avoiding N× recalc thrash on 50-item batches).
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.services.issue_service import sync_issues_from_state
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.revision_service import decide_revision

DecisionKind = Literal["issues", "price_confirmations", "unanswered_questions", "pending_revisions"]


def _parse_dec(raw: Any) -> Decimal | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return Decimal(str(raw).strip().replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal override value: {raw!r}") from exc


def list_decision_items(
    rfx_id: UUID,
    *,
    kind: str = "issues",
    vendor_code: str | None = None,
    issue_type: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Return filterable decision rows for bulk or per-item buyer input (handles 50+ items cleanly)."""
    cap = max(1, min(limit, 500))
    items: list[dict[str, Any]] = []
    q = (search or "").strip().lower()
    vc = (vendor_code or "").strip().upper()
    vendors_seen: set[str] = set()

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            if kind == "issues":
                where = ["i.rfx_id = %s", "i.status = 'open'", "i.deleted_at IS NULL"]
                params: list[Any] = [rfx_id]
                if vc:
                    where.append("UPPER(v.vendor_code) = %s")
                    params.append(vc)
                if issue_type and issue_type.strip():
                    where.append("i.issue_type = %s")
                    params.append(issue_type.strip())
                cur.execute(
                    f"""
                    SELECT i.id, i.issue_type, i.severity, i.title, i.description, i.inr_impact,
                           i.rfx_line_item_id, i.vendor_id,
                           v.vendor_code, v.name AS vendor_name,
                           l.line_number, l.item_code, l.description AS line_description
                    FROM issues i
                    LEFT JOIN vendors v ON v.id = i.vendor_id
                    LEFT JOIN rfx_line_items l ON l.id = i.rfx_line_item_id
                    WHERE {' AND '.join(where)}
                    ORDER BY CASE i.severity WHEN 'blocker' THEN 1 WHEN 'material' THEN 2 ELSE 3 END,
                             COALESCE(i.inr_impact, 0) DESC,
                             COALESCE(l.line_number, 999999) ASC
                    LIMIT %s
                    """,
                    [*params, cap],
                )
                for r in cur.fetchall():
                    if q and q not in f"{r['title']} {r['description']} {r.get('item_code') or ''} {r.get('line_description') or ''} {r.get('vendor_code') or ''}".lower():
                        continue
                    if r.get("vendor_code"):
                        vendors_seen.add(str(r["vendor_code"]))
                    items.append({
                        "item_id": str(r["id"]),
                        "kind": "issues",
                        "vendor_id": str(r["vendor_id"]) if r["vendor_id"] else None,
                        "vendor_code": r["vendor_code"] or "ALL",
                        "line_item_id": str(r["rfx_line_item_id"]) if r["rfx_line_item_id"] else None,
                        "line_number": r["line_number"],
                        "item_code": r["item_code"],
                        "title": r["title"],
                        "detail": r["description"],
                        "current_value": r["issue_type"].replace("_", " "),
                        "status": r["severity"],
                        "inr_impact": str(r["inr_impact"]) if r["inr_impact"] is not None else None,
                        "default_action": "confirm",
                        "allowed_actions": ["confirm", "correct", "set_assumption", "draft_clarification", "dismiss"],
                    })

            elif kind == "price_confirmations":
                where = ["nv.rfx_id = %s", "nv.is_current = TRUE", "nv.deleted_at IS NULL", "l.deleted_at IS NULL"]
                params = [rfx_id]
                if vc:
                    where.append("UPPER(v.vendor_code) = %s")
                    params.append(vc)
                cur.execute(
                    f"""
                    SELECT nv.id, nv.vendor_id, nv.rfx_line_item_id, nv.base_unit_inr, nv.status,
                           nv.annual_line_spend_inr,
                           v.vendor_code, v.name AS vendor_name,
                           l.line_number, l.item_code, l.description AS line_description, l.uom, l.annual_qty
                    FROM normalized_values nv
                    JOIN vendors v ON v.id = nv.vendor_id AND v.deleted_at IS NULL
                    JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id
                    WHERE {' AND '.join(where)}
                      AND nv.status IN ('derived', 'assumed', 'ambiguous', 'missing', 'stated')
                    ORDER BY CASE nv.status WHEN 'ambiguous' THEN 1 WHEN 'missing' THEN 2 WHEN 'assumed' THEN 3 WHEN 'derived' THEN 4 ELSE 5 END,
                             l.line_number ASC, v.vendor_code ASC
                    LIMIT %s
                    """,
                    [*params, cap],
                )
                for r in cur.fetchall():
                    if q and q not in f"{r['line_number']} {r['item_code']} {r['line_description']} {r['vendor_code']} {r['status']}".lower():
                        continue
                    vendors_seen.add(str(r["vendor_code"]))
                    cur_val = f"₹{Decimal(str(r['base_unit_inr'])):.2f}/{r['uom'] or 'pc'}" if r["base_unit_inr"] is not None else "Missing"
                    items.append({
                        "item_id": f"{r['vendor_id']}:{r['rfx_line_item_id']}",
                        "kind": "price_confirmations",
                        "vendor_id": str(r["vendor_id"]),
                        "vendor_code": r["vendor_code"],
                        "line_item_id": str(r["rfx_line_item_id"]),
                        "line_number": r["line_number"],
                        "item_code": r["item_code"],
                        "title": f"Line #{r['line_number']} · {r['item_code']} ({r['vendor_code']})",
                        "detail": r["line_description"],
                        "current_value": cur_val,
                        "status": r["status"],
                        "inr_impact": str(r["annual_line_spend_inr"]) if r["annual_line_spend_inr"] is not None else None,
                        "default_action": "confirm" if r["base_unit_inr"] is not None else "set_assumption",
                        "allowed_actions": ["confirm", "correct", "set_assumption", "draft_clarification"],
                        "raw_numeric": str(r["base_unit_inr"]) if r["base_unit_inr"] is not None else "",
                    })

            elif kind == "unanswered_questions":
                where = ["qq.rfx_id = %s", "qq.deleted_at IS NULL", "rv.deleted_at IS NULL", "v.deleted_at IS NULL"]
                params = [rfx_id]
                if vc:
                    where.append("UPPER(v.vendor_code) = %s")
                    params.append(vc)
                cur.execute(
                    f"""
                    SELECT qq.id AS question_id, qq.q_num, qq.category, qq.question_text,
                           qq.is_mandatory, qq.requires_attachment,
                           v.id AS vendor_id, v.vendor_code, v.name AS vendor_name,
                           qr.raw_answer, qr.proof_status, qr.status AS resp_status
                    FROM questionnaire_questions qq
                    CROSS JOIN rfx_vendors rv
                    JOIN vendors v ON v.id = rv.vendor_id
                    LEFT JOIN questionnaire_responses qr
                        ON qr.rfx_id = qq.rfx_id AND qr.question_id = qq.id
                       AND qr.vendor_id = v.id AND qr.is_active = TRUE AND qr.deleted_at IS NULL
                    WHERE {' AND '.join(where)} AND rv.rfx_id = %s
                      AND (
                          qr.id IS NULL
                          OR qr.raw_answer IS NULL
                          OR BTRIM(qr.raw_answer) = ''
                          OR qr.status IN ('missing', 'ambiguous')
                          OR qr.proof_status IN ('missing_doc', 'expired_doc', 'claimed_only')
                      )
                    ORDER BY qq.is_mandatory DESC, qq.q_num ASC, v.vendor_code ASC
                    LIMIT %s
                    """,
                    [*params, rfx_id, cap],
                )
                for r in cur.fetchall():
                    if q and q not in f"q{r['q_num']} {r['question_text']} {r['category']} {r['vendor_code']}".lower():
                        continue
                    vendors_seen.add(str(r["vendor_code"]))
                    items.append({
                        "item_id": f"{r['vendor_id']}:{r['question_id']}",
                        "kind": "unanswered_questions",
                        "vendor_id": str(r["vendor_id"]),
                        "vendor_code": r["vendor_code"],
                        "line_item_id": None,
                        "line_number": r["q_num"],
                        "item_code": f"Q{r['q_num']}",
                        "title": f"Q{r['q_num']} · Vendor {r['vendor_code']}" + (" (Mandatory)" if r["is_mandatory"] else ""),
                        "detail": r["question_text"],
                        "current_value": r["raw_answer"] or "Unanswered",
                        "status": r["proof_status"] if r["proof_status"] else "missing",
                        "inr_impact": None,
                        "default_action": "draft_clarification",
                        "allowed_actions": ["confirm", "set_assumption", "draft_clarification", "dismiss"],
                    })

            elif kind == "pending_revisions":
                where = ["qr.rfx_id = %s", "qr.status IN ('pending_review', 'clarification_requested')", "qr.deleted_at IS NULL"]
                params = [rfx_id]
                if vc:
                    where.append("UPPER(v.vendor_code) = %s")
                    params.append(vc)
                cur.execute(
                    f"""
                    SELECT qr.id, qr.vendor_id, qr.revision_kind, qr.status,
                           qr.total_comparable_impact_inr, qr.summary_jsonb,
                           v.vendor_code, v.name AS vendor_name
                    FROM quotation_revisions qr
                    JOIN vendors v ON v.id = qr.vendor_id
                    WHERE {' AND '.join(where)}
                    ORDER BY qr.created_at DESC
                    LIMIT %s
                    """,
                    [*params, cap],
                )
                for r in cur.fetchall():
                    if q and q not in f"{r['revision_kind']} {r['vendor_code']} {r['vendor_name']}".lower():
                        continue
                    vendors_seen.add(str(r["vendor_code"]))
                    items.append({
                        "item_id": str(r["id"]),
                        "kind": "pending_revisions",
                        "vendor_id": str(r["vendor_id"]),
                        "vendor_code": r["vendor_code"],
                        "line_item_id": None,
                        "line_number": None,
                        "item_code": None,
                        "title": f"{str(r['revision_kind']).replace('_', ' ').title()} · Vendor {r['vendor_code']}",
                        "detail": json.dumps(r["summary_jsonb"] or {}),
                        "current_value": r["status"],
                        "status": "blocker",
                        "inr_impact": str(r["total_comparable_impact_inr"]) if r["total_comparable_impact_inr"] is not None else None,
                        "default_action": "reject",
                        "allowed_actions": ["accept", "reject", "clarify", "ignore"],
                    })
            else:
                raise ValueError(f"Unsupported decision kind {kind!r}")

    return {
        "kind": kind,
        "total": len(items),
        "vendors": sorted(vendors_seen),
        "items": items,
    }


def apply_bulk_decisions(
    rfx_id: UUID,
    decisions: list[dict[str, Any]],
    *,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Apply many buyer decisions atomically-per-item with ONE consolidated recalc + issue sync."""
    applied = 0
    errors: list[dict[str, Any]] = []
    need_recalc = False
    revisions_handled = 0

    for entry in decisions:
        kind = str(entry.get("kind") or "issues")
        item_id = str(entry.get("item_id") or "")
        action = str(entry.get("action") or "").strip().lower()
        rationale = str(entry.get("rationale") or "").strip() or f"Bulk decision: {action}"
        override_val = _parse_dec(entry.get("override_value"))
        override_text = (str(entry.get("override_text")).strip() if entry.get("override_text") is not None else None) or None

        try:
            if kind == "pending_revisions":
                decide_revision(
                    rfx_id,
                    UUID(item_id),
                    action=action,
                    rationale=rationale,
                )
                revisions_handled += 1
                need_recalc = True
                applied += 1
                continue

            with get_conn() as conn:
                with conn.cursor() as cur:
                    if kind == "issues":
                        iss_uuid = UUID(item_id)
                        cur.execute(
                            "SELECT * FROM issues WHERE id = %s AND rfx_id = %s AND deleted_at IS NULL",
                            (iss_uuid, rfx_id),
                        )
                        iss = cur.fetchone()
                        if not iss:
                            raise KeyError(f"Issue {item_id} not found")
                        new_status = {
                            "confirm": "confirmed",
                            "correct": "corrected",
                            "set_assumption": "assumed",
                            "draft_clarification": "clarification_sent",
                            "dismiss": "dismissed",
                        }.get(action)
                        if not new_status:
                            raise ValueError(f"Unsupported issue action {action!r}")

                        if action in ("correct", "set_assumption") and override_val is not None:
                            ovr_type = str(entry.get("override_type") or "unit_price_inr_pc")
                            cur.execute(
                                """
                                INSERT INTO buyer_overrides (
                                    rfx_id, vendor_id, rfx_line_item_id, override_type,
                                    override_value_dec, override_value_text, status_label
                                )
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    rfx_id, iss["vendor_id"], iss["rfx_line_item_id"], ovr_type,
                                    override_val, override_text,
                                    "buyer_confirmed" if action == "correct" else "assumed",
                                ),
                            )
                            need_recalc = True

                        cur.execute(
                            "UPDATE issues SET status = %s, resolved_at = NOW() WHERE id = %s",
                            (new_status, iss_uuid),
                        )
                        cur.execute(
                            """
                            INSERT INTO decisions (
                                rfx_id, issue_id, action_type, target_table, target_id,
                                new_value_jsonb, rationale, actor
                            )
                            VALUES (%s, %s, %s, 'issues', %s, %s::jsonb, %s, %s)
                            """,
                            (
                                rfx_id, iss_uuid, action, str(iss_uuid),
                                json.dumps({"status": new_status, "override_value": str(override_val) if override_val is not None else None, "override_text": override_text}),
                                rationale, actor,
                            ),
                        )
                        applied += 1

                    elif kind == "price_confirmations":
                        vid_s, lid_s = item_id.split(":", 1)
                        vid, lid = UUID(vid_s), UUID(lid_s)
                        if action in ("correct", "set_assumption"):
                            if override_val is None:
                                raise ValueError(f"override_value is required for '{action}' on price item {item_id}")
                            cur.execute(
                                """
                                INSERT INTO buyer_overrides (
                                    rfx_id, vendor_id, rfx_line_item_id, override_type,
                                    override_value_dec, override_value_text, status_label
                                )
                                VALUES (%s, %s, %s, 'unit_price_inr_pc', %s, %s, %s)
                                """,
                                (
                                    rfx_id, vid, lid, override_val, override_text,
                                    "buyer_confirmed" if action == "correct" else "assumed",
                                ),
                            )
                            need_recalc = True
                        elif action == "confirm":
                            cur.execute(
                                """
                                SELECT base_unit_inr FROM normalized_values
                                WHERE rfx_id = %s AND vendor_id = %s AND rfx_line_item_id = %s
                                  AND is_current = TRUE AND deleted_at IS NULL
                                LIMIT 1
                                """,
                                (rfx_id, vid, lid),
                            )
                            nv = cur.fetchone()
                            if nv and nv["base_unit_inr"] is not None:
                                cur.execute(
                                    """
                                    INSERT INTO buyer_overrides (
                                        rfx_id, vendor_id, rfx_line_item_id, override_type,
                                        override_value_dec, status_label
                                    )
                                    VALUES (%s, %s, %s, 'unit_price_inr_pc', %s, 'buyer_confirmed')
                                    """,
                                    (rfx_id, vid, lid, nv["base_unit_inr"]),
                                )
                                need_recalc = True
                        elif action == "draft_clarification":
                            pass
                        else:
                            raise ValueError(f"Unsupported price confirmation action {action!r}")

                        cur.execute(
                            """
                            INSERT INTO decisions (
                                rfx_id, action_type, target_table, target_id,
                                new_value_jsonb, rationale, actor
                            )
                            VALUES (%s, %s, 'normalized_values', %s, %s::jsonb, %s, %s)
                            """,
                            (
                                rfx_id, action, item_id,
                                json.dumps({"override_value": str(override_val) if override_val is not None else None, "note": override_text}),
                                rationale, actor,
                            ),
                        )
                        applied += 1

                    elif kind == "unanswered_questions":
                        vid_s, qid_s = item_id.split(":", 1)
                        vid, qid = UUID(vid_s), UUID(qid_s)
                        if action in ("confirm", "set_assumption"):
                            ans_text = override_text or ("Buyer confirmed" if action == "confirm" else "Buyer assumption")
                            cur.execute(
                                "UPDATE questionnaire_responses SET is_active = FALSE WHERE rfx_id = %s AND vendor_id = %s AND question_id = %s AND is_active = TRUE",
                                (rfx_id, vid, qid),
                            )
                            cur.execute(
                                """
                                INSERT INTO questionnaire_responses (
                                    rfx_id, vendor_id, question_id, raw_answer, normalized_answer,
                                    proof_status, status, is_active
                                )
                                VALUES (%s, %s, %s, %s, %s, 'not_required', %s, TRUE)
                                """,
                                (
                                    rfx_id, vid, qid, ans_text, ans_text.lower(),
                                    "buyer_confirmed" if action == "confirm" else "assumed",
                                ),
                            )
                            need_recalc = True
                        cur.execute(
                            """
                            INSERT INTO decisions (
                                rfx_id, action_type, target_table, target_id,
                                new_value_jsonb, rationale, actor
                            )
                            VALUES (%s, %s, 'questionnaire_responses', %s, %s::jsonb, %s, %s)
                            """,
                            (
                                rfx_id,
                                action if action in ("confirm", "set_assumption", "draft_clarification") else "confirm",
                                item_id,
                                json.dumps({"action": action, "answer": override_text}),
                                rationale, actor,
                            ),
                        )
                        applied += 1
                    else:
                        raise ValueError(f"Unsupported bulk decision kind {kind!r}")
        except Exception as exc:
            errors.append({"item_id": item_id, "kind": kind, "error": str(exc)})

    recalc_summary = None
    if need_recalc:
        recalc_summary = run_recalculation(rfx_id, trigger_reason=f"bulk_decisions:{applied}")
        sync_issues_from_state(rfx_id)

    return {
        "applied_count": applied,
        "error_count": len(errors),
        "errors": errors,
        "revisions_handled": revisions_handled,
        "recalculated": need_recalc,
        "recalc_summary": recalc_summary,
    }
