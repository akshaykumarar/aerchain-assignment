"""FastAPI routes for RFx Co-pilot and Stubbed Vendor Email Communication."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from backend.app.services.comms_service import (
    generate_vendor_rfx_emails,
    ingest_vendor_reply_and_extract,
    list_emails,
)
from backend.app.services.rfx_copilot_service import (
    approve_rfx,
    chat_rfx_copilot,
    get_rfx_full,
    update_question,
    update_rfx_header,
    update_rfx_line,
)

router = APIRouter(prefix="/api/rfx/{rfx_id}", tags=["copilot-and-comms"])


class ChatRequest(BaseModel):
    message: str


class ApproveRequest(BaseModel):
    change_note: str = "Approved by category buyer"


@router.get("/full")
def get_full_rfx(rfx_id: UUID) -> dict[str, Any]:
    try:
        return get_rfx_full(rfx_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("")
def patch_rfx_header(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    return update_rfx_header(rfx_id, body)


@router.patch("/lines/{line_id}")
def patch_rfx_line(rfx_id: UUID, line_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    return update_rfx_line(rfx_id, line_id, body)


@router.patch("/questions/{question_id}")
def patch_question(rfx_id: UUID, question_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    return update_question(rfx_id, question_id, body)


@router.post("/approve")
def approve_rfx_endpoint(rfx_id: UUID, body: ApproveRequest) -> dict[str, Any]:
    return approve_rfx(rfx_id, body.change_note)


@router.post("/copilot/chat")
def copilot_chat(rfx_id: UUID, body: ChatRequest) -> dict[str, Any]:
    return chat_rfx_copilot(rfx_id, body.message)


@router.get("/emails")
def get_emails(rfx_id: UUID, direction: str | None = None) -> list[dict[str, Any]]:
    return list_emails(rfx_id, direction=direction)


@router.post("/emails/generate-invites")
def generate_invites(rfx_id: UUID) -> dict[str, Any]:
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
