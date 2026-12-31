"""FastAPI routes for seller quotation deduplication, revision diffs, and explicit buyer approval."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.services.revision_service import decide_revision, list_revisions
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx

router = APIRouter(prefix="/api/rfx/{rfx_id}", tags=["revisions-and-dedup"])


class RevisionDecisionRequest(BaseModel):
    action: str = Field(..., description="accept | reject | partial_accept | clarify | ignore")
    rationale: str = Field("", max_length=600)
    selected_line_item_ids: list[UUID] = Field(default_factory=list, description="Required only for partial_accept.")


def _require_active(rfx_id: UUID) -> None:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/revisions", summary="List quotation revisions and side-by-side diffs")
def get_revisions(rfx_id: UUID, status: str | None = Query(None)) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return list_revisions(rfx_id, status_filter=status)


@router.post("/revisions/{revision_id}/decide", summary="Accept, reject, partially accept, clarify, or ignore a pending revision")
def post_revision_decision(rfx_id: UUID, revision_id: UUID, body: RevisionDecisionRequest) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return decide_revision(
            rfx_id,
            revision_id,
            action=body.action,
            rationale=body.rationale,
            selected_line_item_ids=body.selected_line_item_ids or None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/dedup-events", summary="List immutable duplicate-detection events for an RFx")
def get_dedup_events(rfx_id: UUID) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT de.*, v.vendor_code, v.name AS vendor_name
                FROM dedup_events de
                LEFT JOIN vendors v ON v.id = de.vendor_id
                WHERE de.rfx_id = %s
                ORDER BY de.created_at DESC LIMIT 100
                """,
                (rfx_id,),
            )
            return [
                {
                    "id": str(r["id"]),
                    "vendor_code": r["vendor_code"],
                    "vendor_name": r["vendor_name"],
                    "document_version_id": str(r["document_version_id"]) if r["document_version_id"] else None,
                    "matched_document_version_id": str(r["matched_document_version_id"]) if r["matched_document_version_id"] else None,
                    "dedup_kind": r["dedup_kind"],
                    "details": r["details_jsonb"] or {},
                    "created_at": r["created_at"].isoformat(),
                }
                for r in cur.fetchall()
            ]
