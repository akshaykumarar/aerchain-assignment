"""FastAPI routes for RFx Co-pilot and Stubbed Vendor Email Communication."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from backend.app.services.comms_service import (
    generate_vendor_rfx_emails,
    ingest_vendor_reply_and_extract,
    list_emails,
)
from backend.app.services.excel_template_service import build_standard_rfx_excel_template
from backend.app.services.questionnaire_service import (
    add_rfx_question,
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
    return update_question(rfx_id, question_id, body)


@router.post("/questions", status_code=201, summary="Add custom questionnaire question", description="Appends a new question to an active RFx questionnaire and logs an audit event.")
def create_question(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return add_rfx_question(rfx_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/questions/{question_id}", summary="Soft-delete questionnaire question", description="Soft-deletes a question from the RFx questionnaire while preserving history.")
def delete_question(rfx_id: UUID, question_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return soft_delete_rfx_question(rfx_id, question_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ReorderQuestionsRequest(BaseModel):
    ordered_question_ids: list[UUID] = Field(default_factory=list)


@router.post("/questions/reorder", summary="Reorder questionnaire questions", description="Atomically renumbers active questionnaire questions according to ordered_question_ids.")
def reorder_questions(rfx_id: UUID, body: ReorderQuestionsRequest) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return reorder_rfx_questions(rfx_id, body.ordered_question_ids)


@router.post("/questions/reset-defaults", summary="Reset questionnaire to org defaults", description="Soft-deletes active questions and re-seeds the 10 org-default template questions.")
def reset_questions(rfx_id: UUID) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return reset_rfx_questions_to_defaults(rfx_id)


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
def generate_invites(rfx_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    created = generate_vendor_rfx_emails(rfx_id)
    return {"created_count": len(created), "emails": created, "is_stubbed": True}


@router.post("/emails/reply-upload")
async def reply_upload(
    rfx_id: UUID,
    vendor_id: UUID = Form(...),
    subject: str = Form("Vendor Response"),
    body_text: str = Form(""),
    doc_kind: str = Form("quote"),
    run_extraction: bool = Form(True),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    _require_active(rfx_id)
    raw = await file.read() if file is not None else None
    fname = file.filename if file is not None else None
    mime = file.content_type if file is not None else None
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
