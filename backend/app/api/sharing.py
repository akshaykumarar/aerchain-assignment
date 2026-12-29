"""FastAPI routes for RFx Data Sharing & multi-format exports (DOCX/PDF/XLSX/PNG/JPEG/ZIP/Email)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from backend.app.services.sharing_service import (
    generate_share_export,
    get_share_options,
    list_shareable_rfx,
    save_share_email_stub,
)

router = APIRouter(tags=["sharing-and-exports"])


class ShareExportRequest(BaseModel):
    fmt: str = Field("zip", description="docx | pdf | xlsx | png | jpeg | zip")
    sections: list[str] = Field(default_factory=list, description="Selected section keys; empty exports default accepted set.")
    include_revision_history: bool = Field(False, description="Include pending/rejected quotation revision history if true.")


class ShareEmailRequest(BaseModel):
    recipients: list[str] = Field(..., min_length=1)
    subject: str = Field(..., min_length=2, max_length=250)
    body_text: str = Field(..., min_length=2, max_length=8000)
    selected_sections: list[str] = Field(default_factory=list)


@router.get("/api/rfx/share/eligible", summary="List active non-archived RFx records eligible for sharing")
def eligible_rfx() -> list[dict[str, Any]]:
    return list_shareable_rfx()


@router.get("/api/rfx/{rfx_id}/share/options", summary="List selectable data sections and export formats")
def share_options(rfx_id: UUID) -> dict[str, Any]:
    try:
        return get_share_options(rfx_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/rfx/{rfx_id}/share/export", summary="Generate and download RFx share export (audit-logged)")
def export_rfx_share(rfx_id: UUID, body: ShareExportRequest) -> Response:
    try:
        data, media_type, filename = generate_share_export(
            rfx_id,
            fmt=body.fmt,
            sections=body.sections or None,
            include_revision_history=body.include_revision_history,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/api/rfx/{rfx_id}/share/email-save", summary="Save a stubbed email share record (no real SMTP)")
def save_share_email(rfx_id: UUID, body: ShareEmailRequest) -> dict[str, Any]:
    try:
        return save_share_email_stub(
            rfx_id,
            recipients=body.recipients,
            subject=body.subject,
            body_text=body.body_text,
            selected_sections=body.selected_sections,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
