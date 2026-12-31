"""FastAPI router for org-wide Vendor Registry, rough-to-clean feedback notes & catalog."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.services.vendor_profile_service import (
    add_vendor_quote_history,
    apply_note_traits_to_vendor_profile,
    clean_vendor_feedback_note,
    compute_vendor_history_rankings,
    create_catalog_item,
    create_item_category,
    create_org_vendor,
    create_vendor_note,
    get_org_vendor_detail,
    get_vendor_note_revisions,
    list_catalog_items,
    list_item_categories,
    list_org_vendors,
    update_org_vendor_profile,
    update_vendor_note,
)

router = APIRouter(tags=["org-vendors-and-catalog"])


class CleanNoteRequest(BaseModel):
    raw_note: str = Field(..., min_length=3)
    vendor_name: str = ""


class CreateNoteRequest(BaseModel):
    raw_note: str = Field(..., min_length=1)
    cleaned_summary: str = ""
    structured_traits: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    source: str = "buyer_manual"
    rfx_id: UUID | None = None


class UpdateNoteRequest(BaseModel):
    raw_note: str | None = None
    cleaned_summary: str | None = None
    structured_traits: dict[str, Any] | None = None
    tags: list[str] | None = None
    status: str | None = None
    source: str | None = None
    change_reason: str = "Updated by buyer"


class CreateCategoryRequest(BaseModel):
    code: str = ""
    name: str = Field(..., min_length=1)
    description: str = ""


class CreateCatalogItemRequest(BaseModel):
    sku_code: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    uom: str = "piece"
    category_codes: list[str] = Field(default_factory=list)


@router.get("/api/vendors", summary="List org-wide vendors", description="Returns all active vendors across the entire organization with RFx participation, feedback note, and quote history counts.")
def list_vendors(q: str | None = Query(None, description="Search by vendor name, code, city, state, or notes.")) -> list[dict[str, Any]]:
    return list_org_vendors(search=q)


@router.post("/api/vendors", status_code=201, summary="Create org-wide vendor", description="Adds a vendor to the global org directory with optional origin location, currency, shipping responsibility, lead time, credit days, and toll/duty priors.")
def create_vendor(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return create_org_vendor(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "duplicate key" in str(exc).lower():
            raise HTTPException(status_code=409, detail="Vendor code already exists.") from exc
        raise


@router.get("/api/vendors/rankings", summary="Rank vendors from org-wide feedback history", description="Deterministically ranks active vendors using pure Decimal aggregation of active vendor_feedback_notes score_signal values, including per-area leaders, trends, and high-risk watchouts.")
def get_vendor_rankings(codes: str | None = Query(None, description="Optional comma-separated vendor codes to scope the ranking.")) -> dict[str, Any]:
    code_list = [c.strip() for c in codes.split(",") if c.strip()] if codes else None
    return compute_vendor_history_rankings(vendor_codes=code_list)


@router.get("/api/vendors/{vendor_id}", summary="Get org vendor profile & history", description="Returns the vendor's full org profile, active/archived feedback notes, cross-RFx participation, and longitudinal quote history.")
def get_vendor(vendor_id: UUID) -> dict[str, Any]:
    try:
        return get_org_vendor_detail(vendor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/api/vendors/{vendor_id}", summary="Update org vendor profile", description="Updates org-level logistics, currency, credit, lead time, tax basis, and toll/duty traits; logs an immutable audit event.")
def patch_vendor(vendor_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return update_org_vendor_profile(vendor_id, body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/vendors/{vendor_id}/notes/clean", summary="AI-clean rough buyer vendor note", description="Uses zero-tool OpenAI structured output to turn rough buyer feedback into an editable preview of summary, quirks, and logistics traits. Never mutates DB automatically.")
def clean_note_preview(vendor_id: UUID, body: CleanNoteRequest) -> dict[str, Any]:
    try:
        detail = get_org_vendor_detail(vendor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return clean_vendor_feedback_note(body.raw_note, vendor_name=body.vendor_name or detail["vendor"]["name"])


@router.post("/api/vendors/{vendor_id}/notes", status_code=201, summary="Save internal buyer feedback note", description="Persists a verbatim rough note (plus optional cleaned summary and structured traits) and creates revision 1 in immutable vendor_note_revisions.")
def add_note(vendor_id: UUID, body: CreateNoteRequest) -> dict[str, Any]:
    try:
        return create_vendor_note(
            vendor_id,
            raw_note=body.raw_note,
            cleaned_summary=body.cleaned_summary,
            structured_traits=body.structured_traits,
            tags=body.tags,
            source=body.source,
            rfx_id=body.rfx_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/api/vendors/{vendor_id}/notes/{note_id}", summary="Edit or archive vendor note", description="Updates a vendor feedback note and appends a new immutable revision to vendor_note_revisions.")
def edit_note(vendor_id: UUID, note_id: UUID, body: UpdateNoteRequest) -> dict[str, Any]:
    try:
        return update_vendor_note(
            vendor_id,
            note_id,
            body.model_dump(exclude_none=True, exclude={"change_reason"}),
            change_reason=body.change_reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/vendors/{vendor_id}/notes/{note_id}/revisions", summary="List immutable note revisions", description="Returns the append-only revision history of an internal buyer vendor feedback note.")
def note_revisions(vendor_id: UUID, note_id: UUID) -> list[dict[str, Any]]:
    return get_vendor_note_revisions(vendor_id, note_id)


@router.post("/api/vendors/{vendor_id}/notes/{note_id}/apply-to-profile", summary="Apply note traits to org vendor profile", description="Explicitly promotes buyer-reviewed structured traits from a note into the org-wide vendor profile.")
def apply_note(vendor_id: UUID, note_id: UUID) -> dict[str, Any]:
    try:
        return apply_note_traits_to_vendor_profile(vendor_id, note_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/vendors/{vendor_id}/quote-history", status_code=201, summary="Add historical quote anchor", description="Adds a retained last-awarded/last-quoted/contract price to org-wide vendor_quote_history for relative rule resolution.")
def add_history(vendor_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return add_vendor_quote_history(vendor_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/catalog/categories", summary="List org spend categories", description="Returns active item categories used for multi-tag SKU classification and relative pricing rules.")
def get_categories() -> list[dict[str, Any]]:
    return list_item_categories()


@router.post("/api/catalog/categories", status_code=201, summary="Create or update org spend category", description="Creates or updates an org-level item category (e.g. paper_products, plastics, packing_tape).")
def add_category(body: CreateCategoryRequest) -> dict[str, Any]:
    return create_item_category(body.code, body.name, body.description)


@router.get("/api/catalog/items", summary="List canonical org catalog SKUs", description="Returns org-wide catalog SKUs with linked multi-category tags.")
def get_catalog_items() -> list[dict[str, Any]]:
    return list_catalog_items()


@router.post("/api/catalog/items", status_code=201, summary="Create canonical org catalog SKU", description="Creates or updates a canonical SKU and links it to one or more categories (supports intentional overlap detection).")
def add_catalog_item(body: CreateCatalogItemRequest) -> dict[str, Any]:
    return create_catalog_item(body.sku_code, body.name, body.uom, body.category_codes)
