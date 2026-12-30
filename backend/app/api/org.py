"""FastAPI router for Organization Profile & Delivery Offices (single-org multi-plant)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException

from backend.app.services.org_service import (
    OfficeInUseError,
    archive_org_office,
    create_org_office,
    get_org_profile_and_offices,
    list_org_offices,
    update_org_office,
    update_org_profile,
)

router = APIRouter(prefix="/api/org", tags=["org-profile-and-offices"])


@router.get("", summary="Get organization profile and delivery offices", description="Returns the buying organization's legal profile, defaults, and all active delivery offices/plants.")
def get_org() -> dict[str, Any]:
    return get_org_profile_and_offices()


@router.put("", summary="Update organization profile & default policies", description="Updates the company legal name, default currency, credit benchmark, cost of capital %, and standard tax/payment terms.")
def put_org(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return update_org_profile(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/offices", summary="List active delivery offices/plants", description="Returns all active delivery locations used in the RFx creation wizard (e.g. Bangalore, Mysore, Mumbai, Chennai).")
def get_offices() -> list[dict[str, Any]]:
    return list_org_offices()


@router.post("/offices", status_code=201, summary="Create a delivery office/plant", description="Adds a new office/plant address with city, state, country, postal code, and optional GSTIN.")
def add_office(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return create_org_office(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "duplicate key" in str(exc).lower():
            raise HTTPException(status_code=409, detail="An office with this code already exists.") from exc
        raise


@router.patch("/offices/{office_id}", summary="Update a delivery office/plant", description="Edits address, GSTIN, or default status for one delivery office.")
def patch_office(office_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return update_org_office(office_id, body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/offices/{office_id}", summary="Archive a delivery office/plant", description="Soft-archives a delivery office. Blocked with 409 Conflict if any active RFx delivers to it.")
def delete_office(office_id: UUID) -> dict[str, Any]:
    try:
        return archive_org_office(office_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OfficeInUseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
