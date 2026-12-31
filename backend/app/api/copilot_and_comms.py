"""FastAPI routes for RFx Co-pilot and Stubbed Vendor Email Communication."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.services.comms_service import (
    generate_vendor_rfx_emails,
    ingest_vendor_reply_and_extract,
    list_emails,
    reingest_document_version,
)
from backend.app.services.excel_template_service import build_standard_rfx_excel_template
from backend.app.services.job_queue import enqueue_job
from backend.app.services.line_import_service import commit_rfx_line_import, preview_rfx_line_import
from backend.app.services.questionnaire_service import (
    QuestionnaireLockedError,
    add_rfx_question,
    lock_questionnaire,
    reorder_rfx_questions,
    reset_rfx_questions_to_defaults,
    soft_delete_rfx_question,
)
from backend.app.services.rfx_copilot_service import (
    approve_rfx,
    chat_rfx_copilot,
    get_rfx_full,
    update_question,
    update_rfx_header,
    update_rfx_line,
)
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx
from backend.app.services.vendor_approval_service import (
    decide_pending_vendor_approval,
    list_pending_vendor_approvals,
    submit_new_vendor_response,
)

router = APIRouter(prefix="/api/rfx/{rfx_id}", tags=["copilot-and-comms"])


class ChatRequest(BaseModel):
    message: str


class ApproveRequest(BaseModel):
    change_note: str = "Approved by category buyer"


def _require_active(rfx_id: UUID) -> None:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/full")
def get_full_rfx(rfx_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return get_rfx_full(rfx_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("")
def patch_rfx_header(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    return update_rfx_header(rfx_id, body)


@router.patch("/lines/{line_id}")
def patch_rfx_line(rfx_id: UUID, line_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    return update_rfx_line(rfx_id, line_id, body)


@router.patch("/questions/{question_id}")
def patch_question(rfx_id: UUID, question_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return update_question(rfx_id, question_id, body)
    except QuestionnaireLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/questions", status_code=201, summary="Add custom questionnaire question", description="Appends a new question to an active RFx questionnaire and logs an audit event. Blocked (409) once questionnaire is locked.")
def create_question(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return add_rfx_question(rfx_id, body)
    except QuestionnaireLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/questions/{question_id}", summary="Soft-delete questionnaire question", description="Soft-deletes a question from the RFx questionnaire while preserving history. Blocked (409) once questionnaire is locked.")
def delete_question(rfx_id: UUID, question_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return soft_delete_rfx_question(rfx_id, question_id)
    except QuestionnaireLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ReorderQuestionsRequest(BaseModel):
    ordered_question_ids: list[UUID] = Field(default_factory=list)


@router.post("/questions/reorder", summary="Reorder questionnaire questions", description="Atomically renumbers active questionnaire questions according to ordered_question_ids. Blocked (409) once questionnaire is locked.")
def reorder_questions(rfx_id: UUID, body: ReorderQuestionsRequest) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    try:
        return reorder_rfx_questions(rfx_id, body.ordered_question_ids)
    except QuestionnaireLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/questions/reset-defaults", summary="Reset questionnaire to org defaults", description="Soft-deletes active questions and re-seeds the 10 org-default template questions. Blocked (409) once questionnaire is locked.")
def reset_questions(rfx_id: UUID) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    try:
        return reset_rfx_questions_to_defaults(rfx_id)
    except QuestionnaireLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/questionnaire/lock-and-invite",
    summary="Lock questionnaire permanently and generate Outbox supplier invites",
    description=(
        "Durably locks the RFx questionnaire (making all future edit/add/delete/reorder/reset "
        "requests return 409 Conflict) and idempotently generates stubbed Outbox invitation "
        "emails for all linked suppliers that do not yet have one."
    ),
)
def lock_questionnaire_and_invite(rfx_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    lock_info = lock_questionnaire(rfx_id)
    created = generate_vendor_rfx_emails(rfx_id)
    return {
        **lock_info,
        "emails_created_count": len(created),
        "emails": created,
        "is_stubbed": True,
    }


class InviteVendorsRequest(BaseModel):
    vendor_ids: list[UUID] = Field(..., min_length=1)


@router.post(
    "/vendors/invite",
    summary="Link org-wide suppliers to this RFx and auto-generate Outbox invite emails",
    description=(
        "Locks the questionnaire (if not already locked), links the selected active org-wide "
        "vendors into `rfx_vendors`, and immediately generates stubbed Outbox invitation emails "
        "for any newly linked suppliers."
    ),
)
def invite_org_vendors(rfx_id: UUID, body: InviteVendorsRequest) -> dict[str, Any]:
    _require_active(rfx_id)
    lock_info = lock_questionnaire(rfx_id)
    linked: list[str] = []
    with get_conn() as conn:
        with conn.cursor() as cur:
            for vid in body.vendor_ids:
                cur.execute("SELECT id FROM vendors WHERE id = %s AND deleted_at IS NULL", (vid,))
                if not cur.fetchone():
                    continue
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
    return {
        **lock_info,
        "linked_count": len(linked),
        "emails_created_count": len(created),
        "emails": created,
        "is_stubbed": True,
    }


@router.get("/template.xlsx", summary="Download standard org Excel quote template", description="Streams a formula-injection-safe 4-tab .xlsx vendor quotation workbook synced to the RFx line items and questionnaire.")
def download_vendor_template(rfx_id: UUID) -> Response:
    _require_active(rfx_id)
    try:
        content, filename = build_standard_rfx_excel_template(rfx_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/lines/import-preview", summary="Extract preview RFx line items from uploaded BOQ/spec file (zero DB writes)")
async def import_lines_preview(rfx_id: UUID, file: UploadFile = File(...)) -> dict[str, Any]:
    _require_active(rfx_id)
    raw = await file.read()
    try:
        return preview_rfx_line_import(rfx_id, file.filename or "boq.xlsx", raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class ImportLinesCommitRequest(BaseModel):
    lines: list[dict[str, Any]] = Field(..., min_length=1)


@router.post("/lines/import-commit", status_code=201, summary="Append previewed line items to an active RFx")
def import_lines_commit(rfx_id: UUID, body: ImportLinesCommitRequest) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return commit_rfx_line_import(rfx_id, body.lines)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/approve")
def approve_rfx_endpoint(rfx_id: UUID, body: ApproveRequest) -> dict[str, Any]:
    _require_active(rfx_id)
    return approve_rfx(rfx_id, body.change_note)


@router.post("/copilot/chat")
def copilot_chat(rfx_id: UUID, body: ChatRequest) -> dict[str, Any]:
    _require_active(rfx_id)
    return chat_rfx_copilot(rfx_id, body.message)


@router.get("/emails")
def get_emails(rfx_id: UUID, direction: str | None = None) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return list_emails(rfx_id, direction=direction)


@router.post("/emails/generate-invites")
def generate_invites(
    rfx_id: UUID,
    response: Response,
    async_job: bool = Query(False),
) -> dict[str, Any]:
    _require_active(rfx_id)
    if async_job:
        job, _replayed = enqueue_job(
            "invite_emails_generate",
            {"force": False},
            rfx_id=rfx_id,
            requested_by="buyer",
        )
        response.status_code = 202
        return {"queued": True, "job_id": job.id, "job_status": job.status, "queue_position": job.queue_position, "is_stubbed": True}
    created = generate_vendor_rfx_emails(rfx_id)
    return {"created_count": len(created), "emails": created, "is_stubbed": True}


@router.post("/emails/reply-upload")
async def reply_upload(
    response: Response,
    rfx_id: UUID,
    vendor_id: UUID = Form(...),
    subject: str = Form("Vendor Response"),
    body_text: str = Form(""),
    doc_kind: str = Form("quote"),
    run_extraction: bool = Form(True),
    async_job: bool = Form(False),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    _require_active(rfx_id)
    raw = await file.read() if file is not None else None
    fname = file.filename if file is not None else None
    mime = file.content_type if file is not None else None
    if async_job and run_extraction:
        # Persist immutable binary + email row synchronously so nothing is lost on restart,
        # then queue AI extraction & email-body reconciliation onto the 2-worker pool.
        saved = ingest_vendor_reply_and_extract(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            subject=subject,
            body_text=body_text,
            filename=fname,
            content=raw,
            mime_type=mime,
            doc_kind=doc_kind,
            run_extraction=False,
        )
        if saved.get("is_duplicate"):
            return saved
        job, _replayed = enqueue_job(
            "document_reingest",
            {
                "document_version_id": saved["document_version_id"],
                "filename": fname or "reply_body.txt",
                "doc_kind": doc_kind,
                "actor": "buyer",
            },
            rfx_id=rfx_id,
            idempotency_key=f"reply_extract:{saved['document_version_id']}",
            requested_by="buyer",
        )
        response.status_code = 202
        return {
            **saved,
            "queued": True,
            "job_id": job.id,
            "job_status": job.status,
            "queue_position": job.queue_position,
        }
    return ingest_vendor_reply_and_extract(
        rfx_id=rfx_id,
        vendor_id=vendor_id,
        subject=subject,
        body_text=body_text,
        filename=fname,
        content=raw,
        mime_type=mime,
        doc_kind=doc_kind,
        run_extraction=run_extraction,
    )


@router.post("/documents/{document_version_id}/reingest", summary="Re-ingest an existing document version from immutable storage")
def reingest_document(
    rfx_id: UUID,
    document_version_id: UUID,
    response: Response,
    async_job: bool = Query(False),
) -> dict[str, Any]:
    _require_active(rfx_id)
    if async_job:
        job, _replayed = enqueue_job(
            "document_reingest",
            {"document_version_id": str(document_version_id), "actor": "buyer"},
            rfx_id=rfx_id,
            requested_by="buyer",
        )
        response.status_code = 202
        return {"queued": True, "document_version_id": str(document_version_id), "job_id": job.id, "job_status": job.status, "queue_position": job.queue_position}
    try:
        return reingest_document_version(rfx_id, document_version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/pending-vendors", summary="List new-vendor responses awaiting cross-check & buyer approval")
def get_pending_vendors(rfx_id: UUID, include_resolved: bool = False) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return list_pending_vendor_approvals(rfx_id, include_resolved=include_resolved)


@router.post("/pending-vendors/submit", status_code=201, summary="Stage a new/unlinked vendor response for buyer approval")
async def submit_pending_vendor(
    rfx_id: UUID,
    vendor_name: str = Form(...),
    vendor_email: str = Form(""),
    vendor_gstin: str = Form(""),
    vendor_city: str = Form(""),
    vendor_state: str = Form(""),
    contact_name: str = Form(""),
    proposed_vendor_code: str = Form(""),
    subject: str = Form("Unsolicited Vendor Response"),
    body_text: str = Form(""),
    doc_kind: str = Form("quote"),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    _require_active(rfx_id)
    raw = await file.read() if file is not None else None
    fname = file.filename if file is not None else None
    mime = file.content_type if file is not None else None
    try:
        return submit_new_vendor_response(
            rfx_id=rfx_id,
            vendor_name=vendor_name,
            vendor_email=vendor_email,
            vendor_gstin=vendor_gstin,
            vendor_city=vendor_city,
            vendor_state=vendor_state,
            contact_name=contact_name,
            proposed_vendor_code=proposed_vendor_code,
            subject=subject,
            body_text=body_text,
            doc_kind=doc_kind,
            original_filename=fname,
            mime_type=mime,
            content=raw,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class PendingVendorDecisionRequest(BaseModel):
    decision: str = Field(..., description="approve_new | link_existing | reject")
    existing_vendor_id: UUID | None = None
    vendor_code_override: str = ""
    review_note: str = ""
    run_extraction: bool = True


@router.post("/pending-vendors/{approval_id}/decide", summary="Approve, link, or reject a staged new-vendor response")
def decide_pending_vendor(
    rfx_id: UUID,
    approval_id: UUID,
    body: PendingVendorDecisionRequest,
) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return decide_pending_vendor_approval(
            rfx_id=rfx_id,
            approval_id=approval_id,
            decision=body.decision,
            existing_vendor_id=body.existing_vendor_id,
            vendor_code_override=body.vendor_code_override,
            review_note=body.review_note,
            run_extraction=body.run_extraction,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
