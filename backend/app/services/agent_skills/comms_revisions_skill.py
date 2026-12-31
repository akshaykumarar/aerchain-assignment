"""Vendor comms, plain-text reply ingestion, re-ingest, revisions, and new-vendor approvals skill."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.app.services.agent_skills.resolvers import resolve_line_id, resolve_vendor_id
from backend.app.services.comms_service import (
    ingest_vendor_reply_and_extract,
    list_emails,
    reingest_document_version,
)
from backend.app.services.revision_service import decide_revision, list_revisions
from backend.app.services.vendor_approval_service import (
    decide_pending_vendor_approval,
    list_pending_vendor_approvals,
)
from backend.app.db.connection import get_conn


def list_pending_vendors_for_agent(rfx_id: UUID) -> dict[str, Any]:
    """Read pending unlisted/new-vendor approvals with cross-check details."""
    items = list_pending_vendor_approvals(rfx_id, include_resolved=False)
    return {"count": len(items), "pending_vendors": items}


def execute_comms_action(rfx_id: UUID, action_kind: str, payload: dict[str, Any], target_id: UUID | None = None, action: str | None = None, rationale: str = "", *, actor: str = "buyer") -> dict[str, Any]:
    """Execute a buyer-confirmed comms, revision, re-ingest, or new-vendor approval action."""
    if action_kind == "ingest_vendor_text_reply":
        vref = payload.get("vendor_ref") or payload.get("vendor_id")
        if not vref:
            raise ValueError("vendor_ref is required to ingest a vendor text reply.")
        vid = resolve_vendor_id(rfx_id, str(vref))
        body = str(payload.get("body_text") or "").strip()
        if not body:
            raise ValueError("body_text is required.")
        subject = str(payload.get("subject") or "Vendor Email Reply")
        doc_kind = str(payload.get("doc_kind") or "quote")
        return ingest_vendor_reply_and_extract(
            rfx_id=rfx_id,
            vendor_id=vid,
            subject=subject,
            body_text=body,
            filename=None,
            content=None,
            doc_kind=doc_kind,
            run_extraction=True,
        )

    if action_kind == "reingest_document":
        doc_ver_id = target_id or (UUID(str(payload["document_version_id"])) if payload.get("document_version_id") else None)
        if not doc_ver_id:
            raise ValueError("document_version_id is required.")
        return reingest_document_version(rfx_id, doc_ver_id, actor=actor)

    if action_kind == "decide_revision":
        rev_id = target_id or (UUID(str(payload["revision_id"])) if payload.get("revision_id") else None)
        if not rev_id:
            raise ValueError("revision_id is required.")
        act = str(action or payload.get("action") or "").strip().lower()
        if act not in ("accept", "reject", "partial_accept", "clarify", "ignore"):
            raise ValueError(f"Unsupported revision action {act!r}. Use accept | reject | partial_accept | clarify | ignore.")
        sel_refs = payload.get("selected_line_refs") or payload.get("selected_line_item_ids") or []
        sel_ids = [resolve_line_id(rfx_id, r) for r in sel_refs] if act == "partial_accept" else None
        return decide_revision(
            rfx_id,
            rev_id,
            action=act,
            rationale=rationale or str(payload.get("rationale") or f"Buyer action: {act}"),
            selected_line_item_ids=sel_ids,
            actor=actor,
        )

    if action_kind == "decide_pending_vendor":
        aid = target_id or (UUID(str(payload["approval_id"])) if payload.get("approval_id") else None)
        if not aid:
            raise ValueError("approval_id is required.")
        dec = str(action or payload.get("decision") or "").strip().lower()
        if dec not in ("approve_new", "link_existing", "reject"):
            raise ValueError("decision must be approve_new | link_existing | reject.")
        ex_ref = payload.get("existing_vendor_ref") or payload.get("existing_vendor_id")
        ex_vid = resolve_vendor_id(rfx_id, str(ex_ref), org_wide=True) if (dec == "link_existing" and ex_ref) else None
        return decide_pending_vendor_approval(
            rfx_id=rfx_id,
            approval_id=aid,
            decision=dec,
            existing_vendor_id=ex_vid,
            vendor_code_override=str(payload.get("vendor_code_override") or ""),
            review_note=rationale or str(payload.get("review_note") or ""),
            run_extraction=True,
        )

    if action_kind == "draft_or_send_stub_email":
        vref = payload.get("vendor_ref") or payload.get("vendor_id")
        if not vref:
            raise ValueError("vendor_ref is required.")
        vid = resolve_vendor_id(rfx_id, str(vref))
        subject = str(payload.get("subject") or "RFx Follow-Up").strip()
        body = str(payload.get("body_text") or "").strip()
        if not body:
            raise ValueError("body_text is required.")
        send_stub = bool(payload.get("send_stub", False))
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT email FROM vendors WHERE id = %s", (vid,))
                vrow = cur.fetchone()
                cur.execute("SELECT buyer_email FROM rfx WHERE id = %s", (rfx_id,))
                rfx = cur.fetchone()
                cur.execute(
                    """
                    INSERT INTO emails (rfx_id, vendor_id, direction, email_type, subject, body_text, from_addr, to_addr, status, is_stubbed, sent_at)
                    VALUES (%s, %s, 'outbound', 'clarification_request', %s, %s, %s, %s, %s, TRUE, CASE WHEN %s THEN NOW() ELSE NULL END)
                    RETURNING id
                    """,
                    (rfx_id, vid, subject, body, rfx["buyer_email"] if rfx else "", vrow["email"] if vrow else "", "sent_stub" if send_stub else "draft", send_stub),
                )
                eid = cur.fetchone()["id"]
        return {"email_id": str(eid), "status": "sent_stub" if send_stub else "draft", "is_stubbed": True, "subject": subject}

    raise ValueError(f"Unknown comms action_kind {action_kind!r}")


def read_revisions_and_emails(rfx_id: UUID, vendor_code: str = "") -> dict[str, Any]:
    """Compact summary of quotation revisions, email-body checks, and emails with doc version IDs."""
    vc = vendor_code.strip().upper()
    revs = list_revisions(rfx_id)
    ems = list_emails(rfx_id)
    if vc:
        revs = [r for r in revs if (r.get("vendor_code") or "").upper() == vc]
        ems = [e for e in ems if (e.get("vendor_code") or "").upper() == vc]
    return {
        "revisions": [
            {
                "revision_id": r["id"],
                "vendor_code": r["vendor_code"],
                "revision_kind": r["revision_kind"],
                "status": r["status"],
                "prev_version_num": r["prev_version_num"],
                "new_version_num": r["new_version_num"],
                "new_doc_version_id": r["new_doc_version_id"],
                "new_filename": r["new_filename"],
                "total_comparable_impact_inr": r["total_comparable_impact_inr"],
                "decision_mode": (r.get("summary") or {}).get("decision_mode"),
                "email_reconciliation": (r.get("summary") or {}).get("email_reconciliation"),
            }
            for r in revs[:20]
        ],
        "emails": [
            {
                "email_id": e["id"],
                "vendor_code": e["vendor_code"],
                "direction": e["direction"],
                "subject": e["subject"],
                "body_preview": (e["body_text"] or "")[:300],
                "attachments": [
                    {
                        "document_version_id": a["version_id"],
                        "filename": a["original_filename"],
                        "version_num": a["version_num"],
                        "revision_status": a.get("revision_status"),
                        "is_duplicate": a["is_duplicate"],
                    }
                    for a in e.get("attachments", [])
                ],
            }
            for e in ems[:25]
        ],
    }
