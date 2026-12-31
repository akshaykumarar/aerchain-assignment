"""Unified live RFx activity feed and deterministic Pending Actions Checklist."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn


class ActivityEvent(BaseModel):
    """One chronological RFx event rendered inside the Agent sidebar stream."""

    id: str
    kind: Literal[
        "audit", "decision", "recalc", "email",
        "document", "revision", "pending_vendor", "award",
    ]
    title: str
    detail: str
    actor: str
    severity: Literal["info", "warning", "blocker", "success"]
    created_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChecklistItem(BaseModel):
    """One live, database-derived pending action shown at the top of the Agent sidebar."""

    id: str
    category: Literal["setup", "questionnaire", "vendor", "revision", "issue", "upload", "award"]
    severity: Literal["blocker", "material", "info", "next_step", "ready"]
    title: str
    detail: str
    count: int = 1
    inr_at_stake: str | None = None
    action_label: str
    action_kind: Literal["ask_agent", "reingest", "navigate"]
    action_payload: dict[str, Any] = Field(default_factory=dict)


def _iso(dt: Any) -> str:
    return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)


def _fmt_inr(val: Any) -> str | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return str(d.quantize(Decimal("0.01")))


def list_rfx_activity(rfx_id: UUID, *, after: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Return a merged, chronological activity feed scoped strictly to one active RFx."""
    after_dt: datetime | None = None
    if after and after.strip():
        try:
            after_dt = datetime.fromisoformat(after.replace("Z", "+00:00"))
        except ValueError:
            after_dt = None

    cap = max(1, min(limit, 100))
    events: list[ActivityEvent] = []

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            # 1. Audit events
            cur.execute(
                """
                SELECT id, event_type, entity_type, actor, reason, metadata_jsonb, created_at
                FROM audit_events
                WHERE rfx_id = %s AND (%s::timestamptz IS NULL OR created_at > %s::timestamptz)
                ORDER BY created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, cap),
            )
            for r in cur.fetchall():
                ev_type = str(r["event_type"])
                sev: Literal["info", "warning", "blocker", "success"] = (
                    "success" if ev_type in ("award_finalized", "revision_accepted", "revision_auto_activated")
                    else "warning" if ev_type in ("revision_created", "revision_ignored", "duplicate_detected")
                    else "info"
                )
                events.append(ActivityEvent(
                    id=f"audit:{r['id']}",
                    kind="award" if ev_type == "award_finalized" else "audit",
                    title=ev_type.replace("_", " ").title(),
                    detail=str(r["reason"] or r["entity_type"]),
                    actor=str(r["actor"] or "system"),
                    severity=sev,
                    created_at=_iso(r["created_at"]),
                    metadata=r["metadata_jsonb"] or {},
                ))

            # 2. Decisions
            cur.execute(
                """
                SELECT d.id, d.action_type, d.rationale, d.actor, d.created_at, i.title AS issue_title
                FROM decisions d
                LEFT JOIN issues i ON i.id = d.issue_id
                WHERE d.rfx_id = %s AND (%s::timestamptz IS NULL OR d.created_at > %s::timestamptz)
                ORDER BY d.created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, cap),
            )
            for r in cur.fetchall():
                act = str(r["action_type"])
                detail = str(r["rationale"] or "")
                if r.get("issue_title"):
                    detail = f"{r['issue_title']} — {detail}"
                events.append(ActivityEvent(
                    id=f"decision:{r['id']}",
                    kind="award" if act == "approve_award" else "decision",
                    title=f"Decision: {act.replace('_', ' ').title()}",
                    detail=detail[:240],
                    actor=str(r["actor"] or "buyer"),
                    severity="success" if act in ("confirm", "accept_revision", "approve_award", "approve_rfx") else "info",
                    created_at=_iso(r["created_at"]),
                ))

            # 3. Recalculation runs
            cur.execute(
                """
                SELECT id, trigger_reason, summary_jsonb, started_at
                FROM recalc_runs
                WHERE rfx_id = %s AND (%s::timestamptz IS NULL OR started_at > %s::timestamptz)
                ORDER BY started_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 20)),
            )
            for r in cur.fetchall():
                summ = r["summary_jsonb"] or {}
                total_cells = summ.get("total_cells")
                events.append(ActivityEvent(
                    id=f"recalc:{r['id']}",
                    kind="recalc",
                    title="Comparison Recalculated",
                    detail=f"Trigger: {r['trigger_reason']}" + (f" ({total_cells} cells)" if total_cells is not None else ""),
                    actor="system",
                    severity="info",
                    created_at=_iso(r["started_at"]),
                    metadata=summ,
                ))

            # 4. Emails (outbound stubbed & inbound vendor replies)
            cur.execute(
                """
                SELECT e.id, e.direction, e.email_type, e.subject, e.status, e.created_at, v.vendor_code, v.name AS vendor_name
                FROM emails e
                JOIN vendors v ON v.id = e.vendor_id
                WHERE e.rfx_id = %s AND e.deleted_at IS NULL
                  AND (%s::timestamptz IS NULL OR e.created_at > %s::timestamptz)
                ORDER BY e.created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 25)),
            )
            for r in cur.fetchall():
                direction = "Inbound" if r["direction"] == "inbound" else "Outbound (Stub)"
                events.append(ActivityEvent(
                    id=f"email:{r['id']}",
                    kind="email",
                    title=f"{direction} Email · Vendor {r['vendor_code']}",
                    detail=f"{r['subject']} ({r['vendor_name']})",
                    actor=str(r["vendor_name"]) if r["direction"] == "inbound" else "buyer",
                    severity="info",
                    created_at=_iso(r["created_at"]),
                    metadata={"direction": r["direction"], "email_type": r["email_type"], "status": r["status"]},
                ))

            # 5. Document versions
            cur.execute(
                """
                SELECT dv.id, dv.original_filename, dv.version_num, dv.revision_status,
                       dv.is_duplicate_of_version_id, dv.uploaded_at, d.doc_kind, v.vendor_code
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                LEFT JOIN vendors v ON v.id = d.vendor_id
                WHERE d.rfx_id = %s AND dv.deleted_at IS NULL
                  AND (%s::timestamptz IS NULL OR dv.uploaded_at > %s::timestamptz)
                ORDER BY dv.uploaded_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 25)),
            )
            for r in cur.fetchall():
                dup = r["is_duplicate_of_version_id"] is not None
                vlabel = f"Vendor {r['vendor_code']}" if r.get("vendor_code") else "RFx"
                events.append(ActivityEvent(
                    id=f"doc:{r['id']}",
                    kind="document",
                    title=f"{'Duplicate Skipped' if dup else 'Document Uploaded'} · {vlabel}",
                    detail=f"{r['original_filename']} (v{r['version_num']}, {r['doc_kind']}, {r['revision_status']})",
                    actor=vlabel,
                    severity="warning" if dup or r["revision_status"] == "pending_review" else "info",
                    created_at=_iso(r["uploaded_at"]),
                    metadata={"document_version_id": str(r["id"]), "revision_status": r["revision_status"], "is_duplicate": dup},
                ))

            # 6. Pending quotation revisions
            cur.execute(
                """
                SELECT qr.id, qr.revision_kind, qr.status, qr.total_comparable_impact_inr, qr.created_at, v.vendor_code
                FROM quotation_revisions qr
                JOIN vendors v ON v.id = qr.vendor_id
                WHERE qr.rfx_id = %s AND qr.deleted_at IS NULL
                  AND (%s::timestamptz IS NULL OR qr.created_at > %s::timestamptz)
                ORDER BY qr.created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 20)),
            )
            for r in cur.fetchall():
                st = str(r["status"])
                sev = "blocker" if st == "pending_review" else "success" if st == "accepted" else "warning"
                imp = _fmt_inr(r["total_comparable_impact_inr"])
                events.append(ActivityEvent(
                    id=f"rev:{r['id']}",
                    kind="revision",
                    title=f"Revision ({st.replace('_', ' ')}) · Vendor {r['vendor_code']}",
                    detail=f"{str(r['revision_kind']).replace('_', ' ')}" + (f" · Δ ₹{imp}" if imp else ""),
                    actor=f"Vendor {r['vendor_code']}",
                    severity=sev,
                    created_at=_iso(r["created_at"]),
                    metadata={"revision_id": str(r["id"]), "status": st},
                ))

            # 7. New/unlisted vendor approvals
            cur.execute(
                """
                SELECT id, vendor_name, status, original_filename, created_at
                FROM pending_vendor_approvals
                WHERE rfx_id = %s AND deleted_at IS NULL
                  AND (%s::timestamptz IS NULL OR created_at > %s::timestamptz)
                ORDER BY created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 15)),
            )
            for r in cur.fetchall():
                events.append(ActivityEvent(
                    id=f"pv:{r['id']}",
                    kind="pending_vendor",
                    title=f"New Vendor Submission ({r['status']})",
                    detail=f"{r['vendor_name']}" + (f" · {r['original_filename']}" if r.get("original_filename") else ""),
                    actor=str(r["vendor_name"]),
                    severity="blocker" if r["status"] == "pending" else "info",
                    created_at=_iso(r["created_at"]),
                ))

            # 8. Failed AI / extraction runs (so failures always appear live in red)
            cur.execute(
                """
                SELECT id, purpose, model_id, status, error_message, created_at
                FROM model_execution_runs
                WHERE rfx_id = %s AND status IN ('failed', 'refused', 'timeout', 'invalid_output')
                  AND (%s::timestamptz IS NULL OR created_at > %s::timestamptz)
                ORDER BY created_at DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 15)),
            )
            for r in cur.fetchall():
                events.append(ActivityEvent(
                    id=f"runfail:{r['id']}",
                    kind="document",
                    title=f"AI Run Failed ({r['purpose']})",
                    detail=str(r["error_message"] or f"Status: {r['status']} ({r['model_id']})")[:240],
                    actor=str(r["model_id"] or "openai"),
                    severity="blocker",
                    created_at=_iso(r["created_at"]),
                    metadata={"status": r["status"], "purpose": r["purpose"]},
                ))

            # 9. Background worker queue jobs for this RFx
            cur.execute(
                """
                SELECT id, job_type, status, worker_id, error_message, queued_at, started_at, completed_at
                FROM background_jobs
                WHERE rfx_id = %s AND deleted_at IS NULL
                  AND (%s::timestamptz IS NULL OR COALESCE(completed_at, started_at, queued_at) > %s::timestamptz)
                ORDER BY COALESCE(completed_at, started_at, queued_at) DESC LIMIT %s
                """,
                (rfx_id, after_dt, after_dt, min(cap, 15)),
            )
            for r in cur.fetchall():
                st = str(r["status"])
                sev = "success" if st == "succeeded" else "blocker" if st == "failed" else "warning" if st == "cancelled" else "info"
                ts = r["completed_at"] or r["started_at"] or r["queued_at"]
                wlabel = r["worker_id"] or "queue"
                events.append(ActivityEvent(
                    id=f"job:{r['id']}:{st}",
                    kind="recalc",
                    title=f"Worker Job ({st}) · {str(r['job_type']).replace('_', ' ')}",
                    detail=str(r["error_message"] or f"Handled by {wlabel}")[:240],
                    actor=wlabel,
                    severity=sev,
                    created_at=_iso(ts),
                    metadata={"job_id": str(r["id"]), "status": st, "job_type": r["job_type"]},
                ))

    events.sort(key=lambda e: e.created_at, reverse=True)
    return [e.model_dump() for e in events[:cap]]


def build_rfx_review_summary(rfx_id: UUID) -> dict[str, Any]:
    """Deterministically summarize high-volume review items into compact grouped pointers with deep links."""
    pointers: list[dict[str, Any]] = []
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT i.issue_type, i.severity,
                       COUNT(*) AS cnt,
                       COALESCE(SUM(i.inr_impact), 0) AS total_inr,
                       ARRAY_AGG(DISTINCT v.vendor_code ORDER BY v.vendor_code) FILTER (WHERE v.vendor_code IS NOT NULL) AS vendor_codes
                FROM issues i
                LEFT JOIN vendors v ON v.id = i.vendor_id
                WHERE i.rfx_id = %s AND i.status = 'open' AND i.deleted_at IS NULL
                GROUP BY i.issue_type, i.severity
                ORDER BY CASE i.severity WHEN 'blocker' THEN 1 WHEN 'material' THEN 2 ELSE 3 END,
                         COALESCE(SUM(i.inr_impact), 0) DESC,
                         COUNT(*) DESC
                """,
                (rfx_id,),
            )
            issue_groups = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(ABS(COALESCE(total_comparable_impact_inr, 0))), 0) AS total_inr
                FROM quotation_revisions
                WHERE rfx_id = %s AND status IN ('pending_review', 'clarification_requested') AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            rev_row = cur.fetchone()
            rev_cnt = int(rev_row["cnt"])

            cur.execute(
                "SELECT COUNT(*) AS cnt FROM pending_vendor_approvals WHERE rfx_id = %s AND status = 'pending' AND deleted_at IS NULL",
                (rfx_id,),
            )
            pv_cnt = int(cur.fetchone()["cnt"])

    total_open_issues = sum(int(g["cnt"]) for g in issue_groups)
    for g in issue_groups[:8]:
        vcodes = g.get("vendor_codes") or []
        label = str(g["issue_type"]).replace("_", " ").title()
        cnt = int(g["cnt"])
        pointers.append({
            "id": f"grp:{g['issue_type']}:{g['severity']}",
            "severity": g["severity"],
            "title": f"{cnt}× {label}",
            "vendors": vcodes,
            "inr_at_stake": _fmt_inr(g["total_inr"]),
            "ask_prompt": f"Summarize all open {label} issues (vendors: {', '.join(vcodes) or 'all'}) as crisp pointers and let me choose whether to confirm, draft clarifications, or dismiss them.",
            "link": {"stage": "resolve", "sub_tab": "issues", "label": "Open Issues →"},
            "bulk_kind": "issues",
            "issue_type": g["issue_type"],
            "interactive_options": [
                {"label": f"Bulk Decide ({cnt})", "action": "bulk_decide", "kind": "issues", "issue_type": g["issue_type"]},
                {"label": "Ask AI / Feedback", "action": "ask_agent", "prompt": f"For the {cnt} open {label} issues ({', '.join(vcodes) or 'all'}), summarize key trade-offs and ask me how to decide each or in bulk."},
                {"label": "Draft Clarifications", "action": "ask_agent", "prompt": f"Draft concise clarification questions for the open {label} issues across vendors {', '.join(vcodes) or 'all'}."},
            ],
        })

    if rev_cnt > 0:
        pointers.insert(0, {
            "id": "grp:pending_revisions",
            "severity": "blocker",
            "title": f"{rev_cnt}× Pending Revision(s) / Email Conflicts",
            "vendors": [],
            "inr_at_stake": _fmt_inr(rev_row["total_inr"]),
            "ask_prompt": "Summarize every pending revision and email-body conflict so I can approve, partially accept, clarify, or ignore each.",
            "link": {"stage": "resolve", "sub_tab": "revisions", "label": "Open Revisions →"},
            "bulk_kind": "pending_revisions",
            "interactive_options": [
                {"label": f"Bulk Decide ({rev_cnt})", "action": "bulk_decide", "kind": "pending_revisions"},
                {"label": "Compare Diffs in Chat", "action": "ask_agent", "prompt": "Summarize every pending revision and email-body conflict so I can accept, partially accept, clarify, or ignore each."},
            ],
        })

    if pv_cnt > 0:
        pointers.insert(0, {
            "id": "grp:pending_vendors",
            "severity": "blocker",
            "title": f"{pv_cnt}× Unlisted New-Vendor Approval(s)",
            "vendors": [],
            "inr_at_stake": None,
            "ask_prompt": "Summarize pending new-vendor submissions and help me approve, link, or reject them.",
            "link": {"stage": "suppliers", "sub_tab": "approvals", "label": "Open Approvals →"},
            "interactive_options": [
                {"label": "Review in Chat", "action": "ask_agent", "prompt": "Summarize pending new-vendor submissions and help me approve, link, or reject them."},
            ],
        })

    return {
        "total_open_issues": total_open_issues,
        "pending_revisions": rev_cnt,
        "pending_vendor_approvals": pv_cnt,
        "group_count": len(issue_groups),
        "pointers": pointers,
        "summary_actions": [
            {"label": f"Bulk Decide Issues ({total_open_issues})", "action": "bulk_decide", "kind": "issues"},
            {"label": "Price Confirmations (All Lines)", "action": "bulk_decide", "kind": "price_confirmations"},
            {"label": "Unanswered Questions", "action": "bulk_decide", "kind": "unanswered_questions"},
        ],
        "review_links": [
            {"stage": "resolve", "sub_tab": "issues", "label": f"Resolve Issues ({total_open_issues})"},
            {"stage": "resolve", "sub_tab": "revisions", "label": f"Pending Revisions ({rev_cnt})"},
            {"stage": "suppliers", "sub_tab": "approvals", "label": f"Vendor Approvals ({pv_cnt})"},
            {"stage": "compare", "sub_tab": None, "label": "Comparison Grid"},
            {"stage": "award", "sub_tab": None, "label": "Award Memo"},
        ],
    }


def build_rfx_pending_checklist(rfx_id: UUID) -> dict[str, Any]:
    """Deterministically compute the live Pending Actions Checklist for one active RFx."""
    items: list[ChecklistItem] = []

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, status, approved_at, questionnaire_locked_at, awarded_at FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found.")

            cur.execute("SELECT COUNT(*) AS cnt FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL", (rfx_id,))
            line_cnt = int(cur.fetchone()["cnt"])

            cur.execute("SELECT COUNT(*) AS cnt FROM questionnaire_questions WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            q_cnt = int(cur.fetchone()["cnt"])

            cur.execute(
                """
                SELECT COUNT(*) AS total_v,
                       COUNT(*) FILTER (
                           WHERE rv.response_status IN ('received', 'partial', 'clarified')
                              OR EXISTS (
                                  SELECT 1 FROM normalized_values nv
                                  WHERE nv.rfx_id = rv.rfx_id AND nv.vendor_id = rv.vendor_id
                                    AND nv.is_current = TRUE AND nv.base_unit_inr IS NOT NULL
                                    AND nv.deleted_at IS NULL
                              )
                              OR EXISTS (
                                  SELECT 1 FROM emails em
                                  WHERE em.rfx_id = rv.rfx_id AND em.vendor_id = rv.vendor_id
                                    AND em.direction = 'inbound' AND em.deleted_at IS NULL
                              )
                       ) AS responded_v
                FROM rfx_vendors rv WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            vrow = cur.fetchone()
            total_v = int(vrow["total_v"])
            responded_v = int(vrow["responded_v"])

            # 1. Setup approval
            if line_cnt == 0:
                items.append(ChecklistItem(
                    id="setup_no_lines",
                    category="setup",
                    severity="blocker",
                    title="Add RFx line items",
                    detail="No active SKUs yet. Attach a BOQ/spec sheet in chat or describe lines to import.",
                    action_label="Add Lines",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Help me add line items to this RFx (or I can drop a BOQ file here)."},
                ))
            elif rfx["approved_at"] is None and rfx["status"] == "draft":
                items.append(ChecklistItem(
                    id="setup_not_approved",
                    category="setup",
                    severity="next_step",
                    title="Approve RFx Setup",
                    detail=f"{line_cnt} line item(s) ready. Approve Setup to unlock the Questionnaire.",
                    action_label="Approve",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Review this RFx setup and propose approving it."},
                ))

            # 2. Questionnaire lock & invites
            if rfx["questionnaire_locked_at"] is None:
                items.append(ChecklistItem(
                    id="questionnaire_unlocked",
                    category="questionnaire",
                    severity="next_step",
                    title=f"Lock questionnaire & invite ({q_cnt} Qs)",
                    detail=f"Currently editable with {total_v} linked vendor(s). Locking sends stubbed Outbox invites.",
                    action_label="Lock & Invite",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Show our questionnaire summary and propose locking it and inviting vendors."},
                ))

            # 3. Unlisted new-vendor approvals
            cur.execute("SELECT COUNT(*) AS cnt FROM pending_vendor_approvals WHERE rfx_id = %s AND status = 'pending' AND deleted_at IS NULL", (rfx_id,))
            pv_cnt = int(cur.fetchone()["cnt"])
            if pv_cnt > 0:
                items.append(ChecklistItem(
                    id="pending_vendor_approvals",
                    category="vendor",
                    severity="blocker",
                    title=f"{pv_cnt} new-vendor approval(s)",
                    detail="Unlisted supplier submissions waiting GSTIN/email/name cross-check.",
                    count=pv_cnt,
                    action_label="Review",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Show pending new-vendor submissions and help me approve, link, or reject them."},
                ))

            # 4. Failed / unextracted quote documents
            cur.execute(
                """
                SELECT dv.id, dv.original_filename, dv.version_num, v.vendor_code
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                LEFT JOIN vendors v ON v.id = d.vendor_id
                WHERE d.rfx_id = %s AND d.doc_kind = 'quote'
                  AND dv.deleted_at IS NULL AND dv.is_duplicate_of_version_id IS NULL
                  AND dv.revision_status NOT IN ('ignored', 'rejected')
                  AND NOT EXISTS (
                      SELECT 1 FROM extracted_values ev
                      WHERE ev.document_version_id = dv.id AND ev.deleted_at IS NULL
                  )
                ORDER BY dv.uploaded_at DESC LIMIT 5
                """,
                (rfx_id,),
            )
            for doc in cur.fetchall():
                vlabel = f"Vendor {doc['vendor_code']}" if doc.get("vendor_code") else "RFx"
                items.append(ChecklistItem(
                    id=f"failed_doc:{doc['id']}",
                    category="upload",
                    severity="blocker",
                    title=f"Unextracted quote: {doc['original_filename']}",
                    detail=f"{vlabel} v{doc['version_num']} has 0 extracted rows. Re-ingest from stored binary.",
                    action_label="Re-ingest",
                    action_kind="reingest",
                    action_payload={"document_version_id": str(doc["id"]), "filename": doc["original_filename"]},
                ))

            # 5. Pending quotation revisions / email-body conflicts
            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(ABS(COALESCE(total_comparable_impact_inr, 0))), 0) AS imp
                FROM quotation_revisions
                WHERE rfx_id = %s AND status IN ('pending_review', 'clarification_requested') AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            rev_row = cur.fetchone()
            rev_cnt = int(rev_row["cnt"])
            if rev_cnt > 0:
                items.append(ChecklistItem(
                    id="pending_revisions",
                    category="revision",
                    severity="blocker",
                    title=f"{rev_cnt} pending revision(s) / conflicts",
                    detail="Email-body vs. document conflicts or revised quotes waiting buyer decision.",
                    count=rev_cnt,
                    inr_at_stake=_fmt_inr(rev_row["imp"]),
                    action_label="Decide",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Walk me through every pending revision and email-body conflict so I can accept, partially accept, clarify, or ignore each."},
                ))

            # 6. Open blocker & material issues grouped cleanly
            cur.execute(
                """
                SELECT severity, COUNT(*) AS cnt, COALESCE(SUM(inr_impact), 0) AS imp
                FROM issues
                WHERE rfx_id = %s AND status = 'open' AND severity IN ('blocker', 'material') AND deleted_at IS NULL
                GROUP BY severity
                """,
                (rfx_id,),
            )
            iss_map = {r["severity"]: r for r in cur.fetchall()}
            if "blocker" in iss_map:
                b = iss_map["blocker"]
                items.append(ChecklistItem(
                    id="open_blocker_issues",
                    category="issue",
                    severity="blocker",
                    title=f"{int(b['cnt'])} open blocker issue(s)",
                    detail="Must be resolved or acknowledged before a final (non-provisional) award.",
                    count=int(b["cnt"]),
                    inr_at_stake=_fmt_inr(b["imp"]),
                    action_label="Resolve",
                    action_kind="ask_agent",
                    action_payload={"prompt": "List the open blocker issues with INR impact and propose resolutions or clarification drafts."},
                ))
            if "material" in iss_map:
                m = iss_map["material"]
                items.append(ChecklistItem(
                    id="open_material_issues",
                    category="issue",
                    severity="material",
                    title=f"{int(m['cnt'])} open material issue(s)",
                    detail="Missing lines, freight unknowns, RSC weights, or FX exposures affecting spend.",
                    count=int(m["cnt"]),
                    inr_at_stake=_fmt_inr(m["imp"]),
                    action_label="Inspect",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Summarize the top material open issues ranked by INR impact."},
                ))

            # 7. Awaiting supplier responses
            awaiting = max(0, total_v - responded_v)
            if awaiting > 0 and rfx["questionnaire_locked_at"] is not None:
                items.append(ChecklistItem(
                    id="awaiting_vendors",
                    category="vendor",
                    severity="info",
                    title=f"{awaiting} supplier(s) awaiting response",
                    detail=f"{responded_v} of {total_v} invited suppliers have responded so far.",
                    count=awaiting,
                    action_label="Follow Up",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Which invited suppliers haven't responded yet? Check past vendor history and offer follow-up drafts."},
                ))

            # 8. Ready to award
            if rfx["status"] != "awarded" and rfx["awarded_at"] is None and responded_v > 0:
                items.append(ChecklistItem(
                    id="ready_to_award",
                    category="award",
                    severity="ready",
                    title="Review scorecard & finalize award",
                    detail=f"{responded_v} supplier response(s) ready for weighted evaluation and final award.",
                    action_label="Evaluate",
                    action_kind="ask_agent",
                    action_payload={"prompt": "Run the weighted vendor scorecard and cheapest qualified split scenario, highlight risks, and ask how I want to finalize the award."},
                ))

    blockers = sum(1 for i in items if i.severity == "blocker")
    return {
        "total_pending": len(items),
        "blocker_count": blockers,
        "items": [i.model_dump() for i in items],
    }
