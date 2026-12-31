"""Cross-check & buyer-approval queue for unsolicited / new vendor responses.

Never auto-creates a row inside `vendors` from an external email or quote submission.
Instead, submissions from unknown vendors are staged in `pending_vendor_approvals`
along with deterministic duplicate/conflict cross-checks (GSTIN, email, name similarity)
and optional attachment bytes (`BYTEA`). Only explicit buyer approval inserts into `vendors`
or links an existing vendor and runs ingestion/extraction.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.services.comms_service import ingest_vendor_reply_and_extract

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CODE_CLEAN_RE = re.compile(r"[^A-Z0-9_-]+")


def _norm_tokens(text: str) -> set[str]:
    stop = {"pvt", "ltd", "private", "limited", "llp", "inc", "co", "company", "industries", "india", "corp"}
    return {t for t in _NON_ALNUM_RE.sub(" ", (text or "").lower()).split() if t and t not in stop and len(t) >= 2}


def _cross_check_against_vendors(
    *,
    name: str,
    email: str,
    gstin: str,
) -> dict[str, Any]:
    """Deterministically detect exact/likely matches against existing active org vendors."""
    clean_gstin = (gstin or "").strip().upper()
    clean_email = (email or "").strip().lower()
    in_tokens = _norm_tokens(name)

    exact_gstin: list[dict[str, Any]] = []
    exact_email: list[dict[str, Any]] = []
    similar_name: list[dict[str, Any]] = []

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, vendor_code, name, email, gstin, city, state FROM vendors WHERE deleted_at IS NULL ORDER BY vendor_code"
            )
            for row in cur.fetchall():
                r_gstin = (row["gstin"] or "").strip().upper()
                r_email = (row["email"] or "").strip().lower()
                item = {
                    "id": str(row["id"]),
                    "vendor_code": row["vendor_code"],
                    "name": row["name"],
                    "email": row["email"],
                    "gstin": row["gstin"],
                    "city": row["city"],
                    "state": row["state"],
                }
                if clean_gstin and r_gstin and clean_gstin == r_gstin:
                    exact_gstin.append(item)
                if clean_email and r_email and clean_email == r_email:
                    exact_email.append(item)
                v_tokens = _norm_tokens(row["name"] or "")
                if in_tokens and v_tokens:
                    overlap = len(in_tokens & v_tokens) / max(1, len(in_tokens | v_tokens))
                    if overlap >= 0.45:
                        similar_name.append({**item, "similarity": round(overlap, 2)})

    risk_level = "high" if exact_gstin or exact_email else ("medium" if similar_name else "clear")
    flags: list[str] = []
    if exact_gstin:
        flags.append(f"Exact GSTIN match with {exact_gstin[0]['vendor_code']} ({exact_gstin[0]['name']})")
    if exact_email:
        flags.append(f"Exact email match with {exact_email[0]['vendor_code']} ({exact_email[0]['name']})")
    if similar_name:
        flags.append(f"Similar vendor name to {similar_name[0]['vendor_code']} ({similar_name[0]['name']})")
    if not clean_gstin:
        flags.append("GSTIN not provided — verify statutory tax ID before approval")
    if not clean_email:
        flags.append("Email address not provided")

    return {
        "risk_level": risk_level,
        "flags": flags,
        "exact_gstin_matches": exact_gstin,
        "exact_email_matches": exact_email,
        "similar_name_matches": similar_name,
    }


def _generate_next_vendor_code(cur: Any, preferred: str, name: str) -> str:
    clean_pref = _CODE_CLEAN_RE.sub("", (preferred or "").upper())[:12]
    cur.execute("SELECT vendor_code FROM vendors")
    existing = {str(r["vendor_code"]).upper() for r in cur.fetchall()}
    if clean_pref and clean_pref not in existing:
        return clean_pref
    stem = _CODE_CLEAN_RE.sub("", (name or "V").upper())[:3] or "V"
    for idx in range(1, 1000):
        cand = f"{stem}{idx}"
        if cand not in existing:
            return cand
    return f"V{len(existing) + 101}"


def submit_new_vendor_response(
    *,
    rfx_id: UUID,
    vendor_name: str,
    vendor_email: str = "",
    vendor_gstin: str = "",
    vendor_city: str = "",
    vendor_state: str = "",
    contact_name: str = "",
    proposed_vendor_code: str = "",
    subject: str = "",
    body_text: str = "",
    doc_kind: str = "quote",
    original_filename: str | None = None,
    mime_type: str | None = None,
    content: bytes | None = None,
) -> dict[str, Any]:
    """Stage an incoming response from an unlinked/new vendor for cross-check & buyer approval."""
    clean_name = (vendor_name or "").strip()
    if len(clean_name) < 2:
        raise ValueError("vendor_name must be at least 2 characters.")

    cross_check = _cross_check_against_vendors(
        name=clean_name,
        email=vendor_email,
        gstin=vendor_gstin,
    )
    sha = hashlib.sha256(content).hexdigest() if content else None

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT rfx_number FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("Active RFx not found.")
            cur.execute(
                """
                INSERT INTO pending_vendor_approvals (
                    rfx_id, vendor_name, vendor_email, vendor_gstin, vendor_city, vendor_state,
                    contact_name, proposed_vendor_code, subject, body_text,
                    original_filename, mime_type, file_sha256, attachment_blob,
                    doc_kind, cross_check_jsonb, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, 'pending')
                RETURNING id, status, created_at
                """,
                (
                    rfx_id,
                    clean_name,
                    vendor_email.strip(),
                    vendor_gstin.strip().upper(),
                    vendor_city.strip(),
                    vendor_state.strip(),
                    contact_name.strip(),
                    proposed_vendor_code.strip().upper(),
                    subject.strip(),
                    body_text.strip(),
                    original_filename,
                    mime_type,
                    sha,
                    content,
                    doc_kind or "quote",
                    json.dumps(cross_check),
                ),
            )
            row = cur.fetchone()
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'pending_vendor_approval', %s, 'sudo_vendor_added', 'system', 'New vendor response staged for buyer approval', %s::jsonb)
                """,
                (
                    rfx_id,
                    int(rfx_row["rfx_number"]),
                    row["id"],
                    json.dumps({
                        "vendor_name": clean_name,
                        "risk_level": cross_check["risk_level"],
                        "has_attachment": content is not None,
                    }),
                ),
            )

    return {
        "id": str(row["id"]),
        "rfx_id": str(rfx_id),
        "vendor_name": clean_name,
        "status": row["status"],
        "cross_check": cross_check,
        "created_at": row["created_at"].isoformat(),
    }


def list_pending_vendor_approvals(rfx_id: UUID, *, include_resolved: bool = False) -> list[dict[str, Any]]:
    """Return pending (or all) new-vendor response approval requests for one active RFx."""
    status_cond = "" if include_resolved else "AND status = 'pending'"
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT id, rfx_id, vendor_name, vendor_email, vendor_gstin, vendor_city, vendor_state,
                       contact_name, proposed_vendor_code, subject, body_text, original_filename,
                       mime_type, file_sha256, doc_kind, cross_check_jsonb, status,
                       matched_vendor_id, created_vendor_id, review_note, reviewed_by, reviewed_at, created_at,
                       octet_length(attachment_blob) AS byte_size
                FROM pending_vendor_approvals
                WHERE rfx_id = %s AND deleted_at IS NULL {status_cond}
                ORDER BY created_at DESC
                """,
                (rfx_id,),
            )
            return [
                {
                    "id": str(r["id"]),
                    "rfx_id": str(r["rfx_id"]),
                    "vendor_name": r["vendor_name"],
                    "vendor_email": r["vendor_email"],
                    "vendor_gstin": r["vendor_gstin"],
                    "vendor_city": r["vendor_city"],
                    "vendor_state": r["vendor_state"],
                    "contact_name": r["contact_name"],
                    "proposed_vendor_code": r["proposed_vendor_code"],
                    "subject": r["subject"],
                    "body_text": r["body_text"],
                    "original_filename": r["original_filename"],
                    "doc_kind": r["doc_kind"],
                    "byte_size": int(r["byte_size"]) if r["byte_size"] is not None else 0,
                    "cross_check": r["cross_check_jsonb"] or {},
                    "status": r["status"],
                    "matched_vendor_id": str(r["matched_vendor_id"]) if r["matched_vendor_id"] else None,
                    "created_vendor_id": str(r["created_vendor_id"]) if r["created_vendor_id"] else None,
                    "review_note": r["review_note"],
                    "reviewed_by": r["reviewed_by"],
                    "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
                    "created_at": r["created_at"].isoformat(),
                }
                for r in cur.fetchall()
            ]


def decide_pending_vendor_approval(
    *,
    rfx_id: UUID,
    approval_id: UUID,
    decision: str,  # approve_new | link_existing | reject
    existing_vendor_id: UUID | None = None,
    vendor_code_override: str = "",
    review_note: str = "",
    run_extraction: bool = True,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Apply explicit buyer decision on a staged new-vendor response."""
    if decision not in ("approve_new", "link_existing", "reject"):
        raise ValueError(f"Unsupported decision {decision!r}. Use approve_new, link_existing, or reject.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT rfx_number FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("Active RFx not found.")
            rfx_num = int(rfx_row["rfx_number"])

            cur.execute(
                """
                SELECT * FROM pending_vendor_approvals
                WHERE id = %s AND rfx_id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (approval_id, rfx_id),
            )
            appr = cur.fetchone()
            if not appr:
                raise KeyError("Pending vendor approval record not found.")
            if appr["status"] != "pending":
                raise ValueError(f"Approval record is already {appr['status']}.")

            if decision == "reject":
                cur.execute(
                    """
                    UPDATE pending_vendor_approvals
                    SET status = 'rejected', review_note = %s, reviewed_by = %s, reviewed_at = NOW()
                    WHERE id = %s
                    """,
                    (review_note.strip(), actor, approval_id),
                )
                cur.execute(
                    """
                    INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                    VALUES (%s, %s, 'pending_vendor_approval', %s, 'sudo_vendor_modified', %s, %s, %s::jsonb)
                    """,
                    (
                        rfx_id, rfx_num, approval_id, actor,
                        review_note.strip() or "Rejected unsolicited vendor response",
                        json.dumps({"decision": "reject", "vendor_name": appr["vendor_name"]}),
                    ),
                )
                return {"id": str(approval_id), "status": "rejected", "vendor_id": None}

            target_vendor_id: UUID
            new_status: str
            if decision == "approve_new":
                vcode = _generate_next_vendor_code(cur, vendor_code_override or appr["proposed_vendor_code"], appr["vendor_name"])
                cur.execute(
                    """
                    INSERT INTO vendors (vendor_code, name, city, state, contact_name, email, gstin, notes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, vendor_code
                    """,
                    (
                        vcode,
                        appr["vendor_name"],
                        appr["vendor_city"],
                        appr["vendor_state"],
                        appr["contact_name"],
                        appr["vendor_email"],
                        appr["vendor_gstin"],
                        f"Added after buyer cross-check approval on RFx #{rfx_num}",
                    ),
                )
                v_row = cur.fetchone()
                target_vendor_id = v_row["id"]
                new_status = "approved_new"
            else:
                if existing_vendor_id is None:
                    raise ValueError("existing_vendor_id is required when decision='link_existing'.")
                cur.execute("SELECT id, vendor_code FROM vendors WHERE id = %s AND deleted_at IS NULL", (existing_vendor_id,))
                ev = cur.fetchone()
                if not ev:
                    raise KeyError("Selected existing vendor not found.")
                target_vendor_id = ev["id"]
                new_status = "linked_existing"

            # Ensure linked to RFx
            cur.execute(
                """
                INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status)
                VALUES (%s, %s, 'received')
                ON CONFLICT (rfx_id, vendor_id) DO UPDATE SET deleted_at = NULL, response_status = 'received', updated_at = NOW()
                """,
                (rfx_id, target_vendor_id),
            )
            cur.execute(
                """
                UPDATE pending_vendor_approvals
                SET status = %s,
                    matched_vendor_id = %s,
                    created_vendor_id = %s,
                    review_note = %s,
                    reviewed_by = %s,
                    reviewed_at = NOW()
                WHERE id = %s
                """,
                (
                    new_status,
                    target_vendor_id if decision == "link_existing" else None,
                    target_vendor_id if decision == "approve_new" else None,
                    review_note.strip(),
                    actor,
                    approval_id,
                ),
            )
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'pending_vendor_approval', %s, 'sudo_vendor_added', %s, %s, %s::jsonb)
                """,
                (
                    rfx_id, rfx_num, approval_id, actor,
                    review_note.strip() or f"Vendor approval decision: {decision}",
                    json.dumps({"decision": decision, "vendor_id": str(target_vendor_id), "vendor_name": appr["vendor_name"]}),
                ),
            )

    # Ingest staged inbound response + attachment after DB approval commit
    ingest_res: dict[str, Any] | None = None
    if appr["attachment_blob"] is not None or (appr["body_text"] and appr["body_text"].strip()):
        blob_bytes = bytes(appr["attachment_blob"]) if appr["attachment_blob"] is not None else None
        ingest_res = ingest_vendor_reply_and_extract(
            rfx_id=rfx_id,
            vendor_id=target_vendor_id,
            subject=appr["subject"] or f"Approved response from {appr['vendor_name']}",
            body_text=appr["body_text"] or "",
            filename=appr["original_filename"],
            content=blob_bytes,
            mime_type=appr["mime_type"],
            doc_kind=appr["doc_kind"] or "quote",
            run_extraction=run_extraction,
        )

    return {
        "id": str(approval_id),
        "status": new_status,
        "vendor_id": str(target_vendor_id),
        "ingested": ingest_res,
    }
