"""FastAPI routes for RFx creation, dual identification, soft deletion, and recovery."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from backend.app.models.random_rfx import (
    RandomRfxCommitRequest,
    RandomRfxOptions,
    RandomRfxPreview,
)
from backend.app.services.random_rfx_service import (
    RandomRfxGenerationError,
    commit_generated_rfx,
    generate_random_rfx_preview,
)
from backend.app.services.rfx_lifecycle_service import (
    DeletePasswordConfigError,
    DeletePasswordError,
    RfxConflictError,
    RfxNotFoundError,
    create_rfx,
    get_active_rfx_detail,
    list_active_rfx,
    list_audit_events,
    list_deleted_rfx,
    restore_rfx,
    soft_delete_rfx,
)

router = APIRouter(prefix="/api/rfx", tags=["rfx-lifecycle"])


class RfxCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=300, description="Human-readable RFx title.")
    buyer_company: str = Field("", max_length=200, description="Optional override; auto-filled from org_profile when delivery_office_id is supplied.")
    delivery_office_id: UUID | None = Field(None, description="Selected org delivery office UUID (auto-populates company, address, state & country).")
    buyer_contact: str = Field("", max_length=150)
    buyer_email: str = Field("", max_length=200)
    category: str = Field("Corrugated Packaging", max_length=120)
    description: str = Field("", max_length=2000)
    delivery_location: str = Field("", max_length=200)
    buyer_state: str = Field("", max_length=100)
    buyer_country: str = Field("IN", max_length=8)
    incoterm_freight_basis: str = Field("", max_length=200)
    tax_treatment: str = Field("", max_length=200)
    payment_terms: str = Field("", max_length=200)
    validity_days: int | None = Field(None, ge=1, le=3650)
    contract_duration_months: int | None = Field(None, ge=1, le=120)
    fx_rate_usd_inr: Decimal | None = Field(None, gt=0, description="Optional override; defaults to org_profile.default_fx_usd_inr (95 INR).")
    fx_rate_eur_inr: Decimal | None = Field(None, gt=0, description="Optional override; defaults to org_profile.default_fx_eur_inr (100 INR).")
    fx_rate_source: str = Field("Org default reference rate (editable buyer assumption)", max_length=200)
    fx_rate_date: str = Field("2026-10-15", max_length=32)
    seed_default_questionnaire: bool = Field(True, description="Automatically seed editable org-default questionnaire items.")
    idempotency_key: str | None = Field(None, max_length=200, description="Optional deduplication key.")


class RfxSummaryResponse(BaseModel):
    id: str = Field(..., description="Internal PostgreSQL UUID primary key (used in URLs).")
    rfx_number: int = Field(..., ge=1343, description="Sequential user-facing RFx ID owned by PostgreSQL sequence.")
    display_ref: str = Field(..., description="Canonical UI label, e.g. 'RFx #1343'.")
    rfx_code: str
    title: str
    buyer_company: str
    category: str
    status: str
    delivery_office_id: str | None = None
    delivery_location: str = ""
    buyer_state: str = ""
    buyer_country: str = "IN"
    fx_rate_usd_inr: str
    fx_rate_source: str
    fx_rate_date: str
    created_at: str | None = None
    updated_at: str | None = None
    line_count: int = 0
    vendor_count: int = 0
    open_issues_count: int = 0
    deleted_at: str | None = None
    deleted_by: str | None = None
    delete_reason: str | None = None


class RfxDeleteRequest(BaseModel):
    password: str = Field(..., min_length=1, description="Configured RFX_DELETE_PASSWORD required to soft delete.")
    reason: str = Field("", max_length=500, description="Optional reason recorded in immutable audit_events.")


class RfxDeleteResponse(BaseModel):
    id: str
    rfx_number: int
    display_ref: str
    deleted_at: str
    deleted_by: str
    delete_reason: str | None = None
    audit_event_id: str


class RfxRestoreRequest(BaseModel):
    reason: str = Field("", max_length=500, description="Optional restoration rationale for audit trail.")


class RfxRestoreResponse(BaseModel):
    id: str
    rfx_number: int
    display_ref: str
    restored_at: str
    audit_event_id: str


@router.get(
    "",
    response_model=list[RfxSummaryResponse],
    summary="List active RFx records",
    description="Returns non-deleted RFx records ordered by sequential `rfx_number` descending. Excludes all soft-deleted records.",
)
def list_rfx_endpoint(
    search: str | None = Query(None, description="Search by RFx number (e.g. 1343), title, or buyer company."),
    status_filter: str | None = Query(None, alias="status", description="Optional status filter: draft | approved | closed."),
) -> list[dict[str, Any]]:
    return list_active_rfx(search=search, status=status_filter)


@router.get(
    "/archived",
    response_model=list[RfxSummaryResponse],
    summary="List archived RFx records",
    description="Alias for `/deleted` returning archived (soft-deleted) RFx records for the Archived RFx recovery view.",
)
@router.get(
    "/deleted",
    response_model=list[RfxSummaryResponse],
    summary="List archived RFx records (legacy alias /deleted)",
    description="Returns archived (soft-deleted) RFx records for the recovery view. Original UUIDs and RFx IDs are preserved.",
)
def list_deleted_rfx_endpoint(
    search: str | None = Query(None, description="Search soft-deleted RFx records by number, title, or company."),
) -> list[dict[str, Any]]:
    return list_deleted_rfx(search=search)


@router.post(
    "",
    response_model=RfxSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new RFx with dual identification",
    description=(
        "Creates an RFx with an internal UUID primary key and a PostgreSQL sequence-generated "
        "`rfx_number` starting at 1343. Supplying the same `Idempotency-Key` header (or body field) "
        "safely replays the existing RFx with HTTP 200 without creating a duplicate."
    ),
)
def create_rfx_endpoint(
    body: RfxCreateRequest,
    response: Response,
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    idem = idempotency_key_header or body.idempotency_key
    try:
        payload, is_replay = create_rfx(
            title=body.title,
            buyer_company=body.buyer_company,
            delivery_office_id=body.delivery_office_id,
            buyer_contact=body.buyer_contact,
            buyer_email=body.buyer_email,
            category=body.category,
            description=body.description,
            delivery_location=body.delivery_location,
            buyer_state=body.buyer_state,
            buyer_country=body.buyer_country,
            incoterm_freight_basis=body.incoterm_freight_basis,
            tax_treatment=body.tax_treatment,
            payment_terms=body.payment_terms,
            validity_days=body.validity_days,
            contract_duration_months=body.contract_duration_months,
            fx_rate_usd_inr=body.fx_rate_usd_inr,
            fx_rate_eur_inr=body.fx_rate_eur_inr,
            fx_rate_source=body.fx_rate_source,
            fx_rate_date=body.fx_rate_date,
            seed_default_questionnaire=body.seed_default_questionnaire,
            idempotency_key=idem,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if is_replay:
        response.status_code = status.HTTP_200_OK
        response.headers["X-Idempotent-Replay"] = "true"
    return payload


class RandomRfxCommitResponse(RfxSummaryResponse):
    estimated_annual_spend_inr: str
    benchmark_document_version_id: str | None = None
    questions_count: int = 0
    missing_weight_count: int = 0


@router.post(
    "/generate-preview",
    response_model=RandomRfxPreview,
    summary="Generate an AI-authored, deterministically priced random RFx preview",
    description=(
        "Uses OpenAI (zero tools) to author a coherent packaging procurement scenario, "
        "line-item specs (boxes, twine, tape/film, consumables), and optional tailored compliance questions. "
        "Pure Python Decimal logic validates physics and scales target annual quantities. "
        "Does not attach last-year vendor-analysis reference data unless explicitly requested. Performs zero RFx DB writes."
    ),
    responses={
        400: {"description": "Invalid options or missing organization configuration."},
        404: {"description": "Selected delivery office not found."},
        502: {"description": "OpenAI returned an empty, refused, or unusable draft."},
        503: {"description": "OpenAI timed out while authoring the draft."},
    },
)
def generate_random_rfx_preview_endpoint(body: RandomRfxOptions) -> RandomRfxPreview:
    try:
        return generate_random_rfx_preview(body)
    except RandomRfxGenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/generate-commit",
    response_model=RandomRfxCommitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Commit an edited random RFx preview atomically",
    description=(
        "Re-validates all line specs and recomputes weights and spend totals server-side in Decimal "
        "before inserting the RFx, line items, and questionnaire. Internal vendor-analysis reference data "
        "(`historical_prices` / `last_year_prices.xlsx`) is created only when `include_historical_benchmarks=true`. "
        "Supports `Idempotency-Key`."
    ),
)
def commit_random_rfx_endpoint(
    body: RandomRfxCommitRequest,
    response: Response,
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    idem = idempotency_key_header or body.idempotency_key
    try:
        payload, is_replay = commit_generated_rfx(body, idempotency_key=idem)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if is_replay:
        response.status_code = status.HTTP_200_OK
        response.headers["X-Idempotent-Replay"] = "true"
    return payload


@router.get(
    "/{rfx_id}",
    response_model=RfxSummaryResponse,
    summary="Get an active RFx by UUID",
    responses={404: {"description": "RFx not found or soft-deleted."}},
)
def get_rfx_endpoint(rfx_id: UUID) -> dict[str, Any]:
    try:
        return get_active_rfx_detail(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _handle_soft_delete(rfx_id: UUID, body: RfxDeleteRequest) -> dict[str, Any]:
    try:
        return soft_delete_rfx(rfx_id, password=body.password, reason=body.reason)
    except DeletePasswordConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DeletePasswordError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RfxConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete(
    "/{rfx_id}",
    response_model=RfxDeleteResponse,
    summary="Soft-delete an RFx (password-protected)",
    description=(
        "Performs a transactional soft delete of the RFx and its currently active child records "
        "without physically deleting any row or binary content. Requires `RFX_DELETE_PASSWORD`. "
        "The sequential RFx ID is never reused."
    ),
    responses={
        403: {"description": "Invalid deletion password."},
        404: {"description": "RFx not found."},
        409: {"description": "RFx is already soft-deleted."},
        503: {"description": "RFX_DELETE_PASSWORD is not configured on the server."},
    },
)
def delete_rfx_endpoint(rfx_id: UUID, body: RfxDeleteRequest) -> dict[str, Any]:
    return _handle_soft_delete(rfx_id, body)


@router.post(
    "/{rfx_id}/delete",
    response_model=RfxDeleteResponse,
    summary="Soft-delete an RFx via POST (proxy-safe alias)",
    description=(
        "Identical transactional soft-delete semantics to `DELETE /api/rfx/{rfx_id}` for clients "
        "or proxies that strip JSON bodies on HTTP DELETE requests."
    ),
    responses={
        403: {"description": "Invalid deletion password."},
        404: {"description": "RFx not found."},
        409: {"description": "RFx is already soft-deleted."},
        503: {"description": "RFX_DELETE_PASSWORD is not configured on the server."},
    },
)
def delete_rfx_post_alias(rfx_id: UUID, body: RfxDeleteRequest) -> dict[str, Any]:
    return _handle_soft_delete(rfx_id, body)


@router.post(
    "/{rfx_id}/restore",
    response_model=RfxRestoreResponse,
    summary="Restore a soft-deleted RFx",
    description=(
        "Transactionally restores a soft-deleted RFx and ONLY child records tagged with the same "
        "`deleted_batch_id`. Preserves original UUID, `rfx_number`, documents, binaries, and decisions. "
        "Does not restore unrelated previously deleted records."
    ),
    responses={
        404: {"description": "RFx not found."},
        409: {"description": "RFx is not currently soft-deleted."},
    },
)
def restore_rfx_endpoint(rfx_id: UUID, body: RfxRestoreRequest | None = None) -> dict[str, Any]:
    try:
        return restore_rfx(rfx_id, reason=body.reason if body else "")
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RfxConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get(
    "/{rfx_id}/audit-events",
    summary="List immutable RFx lifecycle audit events",
    description="Returns append-only audit trail events (created, soft-deleted, failed password attempts, restored).",
)
def audit_events_endpoint(rfx_id: UUID) -> list[dict[str, Any]]:
    return list_audit_events(rfx_id)
