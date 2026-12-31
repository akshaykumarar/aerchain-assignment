"""Stubbed Email Outbox/Inbox (explicitly simulated, NO real SMTP) + Live Document Upload & v2 Conflict Detection."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from backend.app.db.connection import get_conn
from backend.app.services.email_reconciliation import reconcile_email_body_with_latest_doc
from backend.app.services.extraction_service import (
    extract_certificate_metadata,
    extract_questionnaire_document,
    extract_quote_document,
)
from backend.app.services.ingest_service import ingest_document
from backend.app.services.issue_service import sync_issues_from_state
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.renderers import render_eml
from backend.app.services.revision_service import (
    _log_dedup_event,
    create_pending_revision_from_version,
    get_accepted_quote_version,
    parse_partial_amendment_text,
)
from backend.app.tools.openai_client import call_structured, resolve_models

INVITE_SYSTEM_PROMPT = """You write concise, professional Indian B2B procurement RFx invitation emails.
Mention the RFx code, line count, key terms (delivery location, freight basis, GST treatment, payment terms), and mandatory questionnaire/certificate requirements.
Never invent prices or deadlines not supplied in the prompt."""


class InviteEmailDraft(BaseModel):
    subject: str
    body_text: str


def generate_vendor_rfx_emails(rfx_id: UUID, *, force: bool = False) -> list[dict[str, Any]]:
    """Generate and persist 5 tailored vendor-specific RFx emails in the stubbed Outbox."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("RFx not found")
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL", (rfx_id,))
            line_cnt = int(cur.fetchone()["cnt"])
            cur.execute("SELECT q_num, question_text, required_cert_type FROM questionnaire_questions WHERE rfx_id = %s AND is_mandatory = TRUE AND deleted_at IS NULL ORDER BY q_num", (rfx_id,))
            mand_qs = list(cur.fetchall())
            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, v.contact_name, v.email, v.city
                FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())
            cur.execute("SELECT vendor_id FROM emails WHERE rfx_id = %s AND email_type = 'rfx_invite' AND deleted_at IS NULL", (rfx_id,))
            existing_vids = {r["vendor_id"] for r in cur.fetchall()}

    created = []
    pending_vendors = [v for v in vendors if v["id"] not in existing_vids or force]
    if not pending_vendors:
        return created
    models = resolve_models()
    mand_summary = "; ".join(
        f"Q{q['q_num']}{(' (' + q['required_cert_type'] + ' cert required)') if q['required_cert_type'] else ''}"
        for q in mand_qs
    )
    for v in pending_vendors:
        display_ref = f"RFx #{int(rfx['rfx_number'])}"
        prompt = (
            f"Vendor: {v['name']} ({v['city']}), Contact: {v['contact_name']} <{v['email']}>\n"
            f"Buyer: {rfx['buyer_contact']} <{rfx['buyer_email']}>, {rfx['buyer_company']}\n"
            f"RFx Reference: {display_ref} — {rfx['title']} ({line_cnt} {rfx.get('category') or 'packaging'} line items)\n"
            f"Delivery: {rfx['delivery_location']} | Basis: {rfx['incoterm_freight_basis']}\n"
            f"Tax: {rfx['tax_treatment']} | Payment: {rfx['payment_terms']} | Validity: {rfx['validity_days']} days\n"
            f"Mandatory Quality Items: {mand_summary}\n"
            "Note clearly that vendors may reply in any format (Excel, PDF, Word, rate-card photo, or plain email)."
        )
        res = call_structured(
            model_id=models.copilot,
            system_prompt=INVITE_SYSTEM_PROMPT,
            user_text=prompt,
            response_model=InviteEmailDraft,
        )
        if res.status == "succeeded" and res.parsed is not None:
            subj = res.parsed.subject  # type: ignore[attr-defined]
            body = res.parsed.body_text  # type: ignore[attr-defined]
        else:
            subj = f"{display_ref} — Invitation to Quote ({line_cnt} Corrugated Packaging Lines)"
            body = (
                f"Dear {v['contact_name'] or v['name']},\n\n"
                f"You are invited to quote for {rfx['title']} ({line_cnt} lines). "
                f"Terms: {rfx['incoterm_freight_basis']}, {rfx['tax_treatment']}, {rfx['payment_terms']}.\n"
                f"Mandatory compliance: {mand_summary}.\nYou may reply in any format.\n\nRegards,\n{rfx['buyer_contact']}"
            )
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO emails (
                        rfx_id, vendor_id, direction, email_type, subject, body_text,
                        from_addr, to_addr, status, is_stubbed, sent_at
                    )
                    VALUES (%s, %s, 'outbound', 'rfx_invite', %s, %s, %s, %s, 'sent_stub', TRUE, NOW())
                    RETURNING id
                    """,
                    (rfx_id, v["id"], subj, body, rfx["buyer_email"], v["email"]),
                )
                eid = cur.fetchone()["id"]
                created.append({"id": str(eid), "vendor_code": v["vendor_code"], "subject": subj})
    return created


def list_emails(rfx_id: UUID, direction: str | None = None) -> list[dict[str, Any]]:
    """Return stubbed Outbox/Inbox emails with linked document attachments."""
    where = "e.rfx_id = %s AND e.deleted_at IS NULL"
    params: list[Any] = [rfx_id]
    if direction:
        where += " AND e.direction = %s"
        params.append(direction)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT e.*, v.vendor_code, v.name AS vendor_name
                FROM emails e
                JOIN vendors v ON v.id = e.vendor_id AND v.deleted_at IS NULL
                WHERE {where}
                ORDER BY e.created_at DESC
                """,
                params,
            )
            emails = list(cur.fetchall())
            cur.execute(
                """
                SELECT dv.id AS version_id, dv.email_id, dv.original_filename, dv.file_format,
                       dv.version_num, dv.is_duplicate_of_version_id, dv.revision_status, d.doc_kind
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                WHERE d.rfx_id = %s AND dv.email_id IS NOT NULL AND dv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            att_by_email: dict[UUID, list[dict[str, Any]]] = {}
            for a in cur.fetchall():
                att_by_email.setdefault(a["email_id"], []).append({
                    "version_id": str(a["version_id"]),
                    "original_filename": a["original_filename"],
                    "file_format": a["file_format"],
                    "version_num": a["version_num"],
                    "doc_kind": a["doc_kind"],
                    "revision_status": a["revision_status"],
                    "is_duplicate": a["is_duplicate_of_version_id"] is not None,
                    "download_url": f"/api/documents/{a['version_id']}/blob",
                })

    return [
        {
            "id": str(e["id"]),
            "vendor_id": str(e["vendor_id"]),
            "vendor_code": e["vendor_code"],
            "vendor_name": e["vendor_name"],
            "direction": e["direction"],
            "email_type": e["email_type"],
            "subject": e["subject"],
            "body_text": e["body_text"],
            "from_addr": e["from_addr"],
            "to_addr": e["to_addr"],
            "status": e["status"],
            "is_stubbed": e["is_stubbed"],
            "created_at": e["created_at"].isoformat(),
            "attachments": att_by_email.get(e["id"], []),
        }
        for e in emails
    ]


def _detect_version_conflicts(rfx_id: UUID, vendor_id: UUID, new_doc_version_id: UUID) -> int:
    """Compare newly extracted rows against prior active rows for the same vendor & line."""
    conflicts_created = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ev.matched_line_item_id, ev.parsed_price, ev.raw_price_str,
                       l.line_number, l.annual_qty, v.vendor_code
                FROM extracted_values ev
                JOIN rfx_line_items l ON l.id = ev.matched_line_item_id
                JOIN vendors v ON v.id = ev.vendor_id
                WHERE ev.rfx_id = %s AND ev.vendor_id = %s AND ev.document_version_id = %s
                  AND ev.is_active = TRUE AND ev.matched_line_item_id IS NOT NULL AND ev.parsed_price IS NOT NULL
                """,
                (rfx_id, vendor_id, new_doc_version_id),
            )
            new_rows = list(cur.fetchall())
            for nr in new_rows:
                cur.execute(
                    """
                    SELECT parsed_price, raw_price_str, document_version_id
                    FROM extracted_values
                    WHERE rfx_id = %s AND vendor_id = %s AND matched_line_item_id = %s
                      AND document_version_id <> %s AND is_active = TRUE AND parsed_price IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (rfx_id, vendor_id, nr["matched_line_item_id"], new_doc_version_id),
                )
                old = cur.fetchone()
                if not old:
                    continue
                p_new = Decimal(str(nr["parsed_price"]))
                p_old = Decimal(str(old["parsed_price"]))
                if p_new != p_old:
                    delta = abs(p_new - p_old)
                    # Note: approximate annual impact on raw price diff (recalc produces normalized INR)
                    impact = delta * Decimal(str(nr["annual_qty"]))
                    if abs(p_old) > 100:  # likely per 100 pcs
                        impact = impact / Decimal("100")
                    cur.execute(
                        """
                        INSERT INTO issues (
                            rfx_id, vendor_id, rfx_line_item_id, document_version_id,
                            issue_type, severity, title, description, inr_impact, impact_basis, dedup_key
                        )
                        VALUES (%s, %s, %s, %s, 'version_conflict', 'blocker', %s, %s, %s, %s, %s)
                        ON CONFLICT (rfx_id, dedup_key) WHERE dedup_key IS NOT NULL DO NOTHING
                        """,
                        (
                            rfx_id, vendor_id, nr["matched_line_item_id"], new_doc_version_id,
                            f"Version conflict: Vendor {nr['vendor_code']} · Line #{nr['line_number']}",
                            f"Revised quote changed raw price from {old['raw_price_str']} to {nr['raw_price_str']}. Prior version preserved; buyer must confirm which revision governs.",
                            impact,
                            f"|{p_new} - {p_old}| × annual qty",
                            f"ver_conflict:{vendor_id}:{nr['matched_line_item_id']}:{new_doc_version_id}",
                        ),
                    )
                    conflicts_created += 1
    return conflicts_created


def ingest_vendor_reply_and_extract(
    *,
    rfx_id: UUID,
    vendor_id: UUID,
    subject: str,
    body_text: str,
    filename: str | None,
    content: bytes | None,
    mime_type: str | None = None,
    doc_kind: str = "quote",
    run_extraction: bool = True,
) -> dict[str, Any]:
    """Store an inbound stubbed vendor reply + attachment, extract via OpenAI, check conflicts & recalc."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT email, name, vendor_code FROM vendors WHERE id = %s", (vendor_id,))
            v = cur.fetchone()
            if not v:
                raise KeyError("Vendor not found")
            cur.execute("SELECT buyer_email FROM rfx WHERE id = %s", (rfx_id,))
            rfx = cur.fetchone()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO emails (
                    rfx_id, vendor_id, direction, email_type, subject, body_text,
                    from_addr, to_addr, status, is_stubbed, sent_at
                )
                VALUES (%s, %s, 'inbound', 'vendor_reply', %s, %s, %s, %s, 'received_stub', TRUE, NOW())
                RETURNING id
                """,
                (rfx_id, vendor_id, subject, body_text, v["email"], rfx["buyer_email"] if rfx else ""),
            )
            email_id: UUID = cur.fetchone()["id"]

    # CRITICAL: Capture prior accepted version BEFORE ingest_document() inserts the new row
    # (which defaults to revision_status='accepted' in PostgreSQL).
    prior_accepted_ver_id = get_accepted_quote_version(rfx_id, vendor_id) if doc_kind == "quote" else None

    # Determine binary to ingest: uploaded file OR plain-text body if no file attached
    attach_name = filename or "reply_body.txt"
    attach_bytes = content if content is not None else body_text.encode("utf-8")
    logical_name = f"vendor_{v['vendor_code'].lower()}_{doc_kind}" if doc_kind == "quote" else f"vendor_{v['vendor_code'].lower()}_{doc_kind}_{attach_name}"

    ing = ingest_document(
        rfx_id=rfx_id,
        vendor_id=vendor_id,
        logical_name=logical_name,
        doc_kind=doc_kind,
        original_filename=attach_name,
        content=attach_bytes,
        mime_type=mime_type,
        email_id=email_id,
        uploaded_by="evaluator",
    )

    if ing.is_duplicate:
        _log_dedup_event(
            rfx_id, vendor_id, ing.document_version_id, ing.duplicate_of_version_id, email_id,
            "exact_sha256",
            {"filename": attach_name, "sha256": ing.sha256},
        )
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO issues (rfx_id, vendor_id, document_version_id, issue_type, severity, title, description, dedup_key)
                    VALUES (%s, %s, %s, 'duplicate_upload', 'info', %s, %s, %s)
                    ON CONFLICT (rfx_id, dedup_key) WHERE dedup_key IS NOT NULL DO NOTHING
                    """,
                    (
                        rfx_id, vendor_id, ing.document_version_id,
                        f"Duplicate file skipped: {attach_name}",
                        f"SHA-256 ({ing.sha256[:12]}…) matches an already-ingested document version. Original preserved; no double-counting.",
                        f"dup:{ing.document_version_id}",
                    ),
                )
        return {
            "email_id": str(email_id),
            "document_version_id": str(ing.document_version_id),
            "version_num": ing.version_num,
            "is_duplicate": True,
            "revision_id": None,
            "conflicts_detected": 0,
            "extraction": None,
        }

    # Use prior_accepted_ver_id captured BEFORE ingest_document()
    ext_res = None
    revision_info: dict[str, Any] | None = None
    conflicts = 0

    # Partial amendment (plain-text reply OR small .eml/.txt amendment file)
    amendment_source_text = body_text
    if content is not None and ing.file_format in ("eml", "txt"):
        amendment_source_text = f"{body_text}\n{content.decode('utf-8', errors='replace')}"
    is_partial_candidate = (
        doc_kind == "quote"
        and prior_accepted_ver_id is not None
        and (content is None or (ing.file_format in ("eml", "txt") and "amend" in attach_name.lower()))
    )
    if is_partial_candidate:
        proposals = parse_partial_amendment_text(amendment_source_text)
        if proposals:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    matched_any = False
                    for prop in proposals:
                        if prop.get("line_number") is not None:
                            cur.execute(
                                "SELECT id, line_number FROM rfx_line_items WHERE rfx_id = %s AND line_number = %s AND deleted_at IS NULL",
                                (rfx_id, prop["line_number"]),
                            )
                        elif prop.get("item_code"):
                            cur.execute(
                                "SELECT id, line_number FROM rfx_line_items WHERE rfx_id = %s AND UPPER(item_code) = %s AND deleted_at IS NULL",
                                (rfx_id, str(prop["item_code"]).upper()),
                            )
                        else:
                            continue
                        lrow = cur.fetchone()
                        if not lrow:
                            continue
                        matched_any = True
                        cur.execute(
                            """
                            INSERT INTO evidence (document_version_id, source_type, verbatim_text)
                            VALUES (%s, 'email_span', %s) RETURNING id
                            """,
                            (ing.document_version_id, prop["snippet"]),
                        )
                        ev_id = cur.fetchone()["id"]
                        label = f"Partial amendment line #{lrow['line_number']}" + (f" ({prop['item_code']})" if prop.get("item_code") else "")
                        cur.execute(
                            """
                            INSERT INTO extracted_values (
                                document_version_id, rfx_id, vendor_id, matched_line_item_id,
                                match_status, raw_item_text, raw_price_str, parsed_price,
                                raw_currency, raw_unit_basis, evidence_id, status, is_active, revision_status
                            )
                            VALUES (%s, %s, %s, %s, 'matched', %s, %s, %s, %s, 'per_piece', %s, 'stated', FALSE, 'pending_review')
                            """,
                            (
                                ing.document_version_id, rfx_id, vendor_id, lrow["id"],
                                label,
                                f"{prop['currency']} {prop['new_price']}",
                                prop["new_price"],
                                prop["currency"],
                                ev_id,
                            ),
                        )
            if matched_any:
                revision_info = create_pending_revision_from_version(
                    rfx_id=rfx_id,
                    vendor_id=vendor_id,
                    previous_doc_version_id=prior_accepted_ver_id,
                    new_doc_version_id=ing.document_version_id,
                    email_id=email_id,
                    revision_kind="partial_amendment",
                )
                return {
                    "email_id": str(email_id),
                    "document_version_id": str(ing.document_version_id),
                    "version_num": ing.version_num,
                    "sha256": ing.sha256,
                    "is_duplicate": False,
                    "revision_id": revision_info["revision_id"],
                    "revision_status": "pending_review",
                    "revision_kind": "partial_amendment",
                    "revision_summary": revision_info["summary"],
                    "conflicts_detected": revision_info["summary"]["modified_price"],
                    "extraction": None,
                }

    email_rec: dict[str, Any] | None = None
    if run_extraction:
        if doc_kind == "quote":
            # Step 1: Always extract the latest document first
            ext_res = extract_quote_document(rfx_id=rfx_id, vendor_id=vendor_id, document_version_id=ing.document_version_id, file_format=ing.file_format)
            # Step 2: Compare email body against the latest document
            email_rec = reconcile_email_body_with_latest_doc(
                rfx_id=rfx_id,
                vendor_id=vendor_id,
                document_version_id=ing.document_version_id,
                email_subject=subject,
                email_body=body_text,
            )
            # Step 3: Decide — auto-activate ONLY when email body & latest doc have zero conflicts/supplements/injections
            needs_review = bool(email_rec.get("requires_buyer_review"))
            if needs_review:
                rev_kind = "conflict" if (
                    email_rec["counts"]["email_conflicts_with_doc"] > 0
                    or email_rec["counts"]["header_term_conflict"] > 0
                    or len(email_rec.get("injection_flags") or []) > 0
                ) else "partial_amendment"
                revision_info = create_pending_revision_from_version(
                    rfx_id=rfx_id,
                    vendor_id=vendor_id,
                    previous_doc_version_id=prior_accepted_ver_id,
                    new_doc_version_id=ing.document_version_id,
                    email_id=email_id,
                    revision_kind=rev_kind,
                    email_reconciliation=email_rec,
                    auto_activate=False,
                )
                conflicts = (
                    email_rec["counts"]["email_conflicts_with_doc"]
                    + email_rec["counts"]["header_term_conflict"]
                    + email_rec["counts"]["email_adds_missing_line"]
                    + len(email_rec.get("injection_flags") or [])
                )
            elif prior_accepted_ver_id is not None and prior_accepted_ver_id != ing.document_version_id:
                revision_info = create_pending_revision_from_version(
                    rfx_id=rfx_id,
                    vendor_id=vendor_id,
                    previous_doc_version_id=prior_accepted_ver_id,
                    new_doc_version_id=ing.document_version_id,
                    email_id=email_id,
                    revision_kind="revised_quotation",
                    email_reconciliation=email_rec,
                    auto_activate=True,
                )
                conflicts = 0
                run_recalculation(rfx_id, trigger_reason=f"auto_activated_latest:{attach_name}")
                sync_issues_from_state(rfx_id)
            else:
                run_recalculation(rfx_id, trigger_reason=f"live_upload:{attach_name}")
                sync_issues_from_state(rfx_id)
        elif doc_kind in ("certificate", "test_report"):
            ext_res = extract_certificate_metadata(rfx_id=rfx_id, document_id=ing.document_id, document_version_id=ing.document_version_id, file_format=ing.file_format)
            run_recalculation(rfx_id, trigger_reason=f"live_upload:{attach_name}")
            sync_issues_from_state(rfx_id)
        elif doc_kind == "questionnaire":
            ext_res = extract_questionnaire_document(rfx_id=rfx_id, vendor_id=vendor_id, document_version_id=ing.document_version_id, file_format=ing.file_format)
            run_recalculation(rfx_id, trigger_reason=f"live_upload:{attach_name}")
            sync_issues_from_state(rfx_id)

    return {
        "email_id": str(email_id),
        "document_version_id": str(ing.document_version_id),
        "version_num": ing.version_num,
        "sha256": ing.sha256,
        "is_duplicate": False,
        "revision_id": revision_info["revision_id"] if revision_info else None,
        "revision_status": revision_info["status"] if revision_info else "accepted",
        "decision_mode": email_rec["decision_mode"] if email_rec else "auto_activated_no_conflict",
        "email_reconciliation": email_rec,
        "revision_summary": revision_info["summary"] if revision_info else None,
        "conflicts_detected": conflicts,
        "extraction": ext_res,
    }


def reingest_document_version(rfx_id: UUID, document_version_id: UUID, *, actor: str = "buyer") -> dict[str, Any]:
    """Re-run extraction, email-body comparison, and recalculation on an already-stored immutable document version.

    Never deletes immutable binaries or prior audit records; supersedes any previous
    extracted rows attached to this document version before re-extracting.
    """
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT dv.id, dv.document_id, dv.email_id, dv.original_filename, dv.file_format,
                       d.vendor_id, d.doc_kind, r.rfx_number,
                       e.subject AS email_subject, e.body_text AS email_body
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                JOIN rfx r ON r.id = d.rfx_id AND r.deleted_at IS NULL
                LEFT JOIN emails e ON e.id = dv.email_id AND e.deleted_at IS NULL
                WHERE dv.id = %s AND d.rfx_id = %s AND dv.deleted_at IS NULL
                """,
                (document_version_id, rfx_id),
            )
            row = cur.fetchone()
    if not row:
        raise KeyError("Document version not found for this RFx.")

    vendor_id: UUID | None = row["vendor_id"]
    doc_kind: str = row["doc_kind"]
    file_format: str = row["file_format"]
    rfx_num = int(row["rfx_number"])
    email_id: UUID | None = row["email_id"]
    email_subject: str = row["email_subject"] or ""
    email_body: str = row["email_body"] or ""

    # Capture any other currently accepted quote version for this vendor BEFORE re-extracting
    prior_accepted_ver_id: UUID | None = None
    if doc_kind == "quote" and vendor_id is not None:
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT dv.id
                    FROM document_versions dv
                    JOIN documents d ON d.id = dv.document_id AND d.deleted_at IS NULL
                    WHERE d.rfx_id = %s AND d.vendor_id = %s AND d.doc_kind = 'quote'
                      AND dv.id <> %s AND dv.deleted_at IS NULL AND dv.revision_status = 'accepted'
                    ORDER BY dv.uploaded_at DESC, dv.version_num DESC
                    LIMIT 1
                    """,
                    (rfx_id, vendor_id, document_version_id),
                )
                pr = cur.fetchone()
                prior_accepted_ver_id = pr["id"] if pr else None

    # Soft-supersede prior extracted rows on THIS document version (immutable history preserved)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE extracted_values SET is_active = FALSE, revision_status = 'superseded' WHERE document_version_id = %s AND deleted_at IS NULL",
                (document_version_id,),
            )
            cur.execute(
                "UPDATE extracted_header_terms SET is_active = FALSE, revision_status = 'superseded' WHERE document_version_id = %s AND deleted_at IS NULL",
                (document_version_id,),
            )

    ext_res: dict[str, Any] | None = None
    email_rec: dict[str, Any] | None = None
    revision_info: dict[str, Any] | None = None

    if doc_kind == "quote" and vendor_id is not None:
        ext_res = extract_quote_document(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            document_version_id=document_version_id,
            file_format=file_format,
        )
        email_rec = reconcile_email_body_with_latest_doc(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            document_version_id=document_version_id,
            email_subject=email_subject,
            email_body=email_body,
        )
        if email_rec.get("requires_buyer_review"):
            rev_kind = "conflict" if (
                email_rec["counts"]["email_conflicts_with_doc"] > 0
                or email_rec["counts"]["header_term_conflict"] > 0
                or len(email_rec.get("injection_flags") or []) > 0
            ) else "partial_amendment"
            revision_info = create_pending_revision_from_version(
                rfx_id=rfx_id,
                vendor_id=vendor_id,
                previous_doc_version_id=prior_accepted_ver_id,
                new_doc_version_id=document_version_id,
                email_id=email_id,
                revision_kind=rev_kind,
                email_reconciliation=email_rec,
                auto_activate=False,
            )
        elif prior_accepted_ver_id is not None:
            revision_info = create_pending_revision_from_version(
                rfx_id=rfx_id,
                vendor_id=vendor_id,
                previous_doc_version_id=prior_accepted_ver_id,
                new_doc_version_id=document_version_id,
                email_id=email_id,
                revision_kind="revised_quotation",
                email_reconciliation=email_rec,
                auto_activate=True,
            )
            run_recalculation(rfx_id, trigger_reason=f"reingest:{row['original_filename']}")
            sync_issues_from_state(rfx_id)
        else:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE document_versions SET revision_status = 'accepted' WHERE id = %s", (document_version_id,))
            run_recalculation(rfx_id, trigger_reason=f"reingest:{row['original_filename']}")
            sync_issues_from_state(rfx_id)
    elif doc_kind in ("certificate", "test_report"):
        ext_res = extract_certificate_metadata(rfx_id=rfx_id, document_id=row["document_id"], document_version_id=document_version_id, file_format=file_format)
        run_recalculation(rfx_id, trigger_reason=f"reingest:{row['original_filename']}")
        sync_issues_from_state(rfx_id)
    elif doc_kind == "questionnaire" and vendor_id is not None:
        ext_res = extract_questionnaire_document(rfx_id=rfx_id, vendor_id=vendor_id, document_version_id=document_version_id, file_format=file_format)
        run_recalculation(rfx_id, trigger_reason=f"reingest:{row['original_filename']}")
        sync_issues_from_state(rfx_id)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'document_version', %s, 'document_reingested', %s, %s, %s::jsonb)
                """,
                (
                    rfx_id, rfx_num, document_version_id, actor,
                    f"Re-ingested {row['original_filename']} from immutable binary store.",
                    json.dumps({
                        "doc_kind": doc_kind,
                        "decision_mode": email_rec["decision_mode"] if email_rec else "reingested",
                        "revision_id": revision_info["revision_id"] if revision_info else None,
                    }),
                ),
            )

    return {
        "document_version_id": str(document_version_id),
        "filename": row["original_filename"],
        "doc_kind": doc_kind,
        "revision_id": revision_info["revision_id"] if revision_info else None,
        "revision_status": revision_info["status"] if revision_info else "accepted",
        "decision_mode": email_rec["decision_mode"] if email_rec else "auto_activated_no_conflict",
        "email_reconciliation": email_rec,
        "extraction": ext_res,
    }
