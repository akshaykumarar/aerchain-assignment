"""FastAPI router for org default questionnaires, relative pricing rules, TCO, and flip thresholds."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from backend.app.services.questionnaire_service import list_default_templates, upsert_default_template
from backend.app.services.relative_rule_engine import (
    create_relative_rule,
    list_relative_rules,
    resolve_rfx_relative_rules_preview,
)
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx
from backend.app.services.tco_service import (
    compute_ranking_flip_thresholds,
    get_rfx_tco_summary,
    recompute_rfx_tco,
    update_rfx_tco_config,
    update_rfx_vendor_logistics,
)
from backend.app.services.vendor_profile_service import get_rfx_vendor_org_notes_summary

router = APIRouter(tags=["procurement-intelligence"])


def _require_active(rfx_id: UUID) -> None:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/settings/default-questionnaire", summary="List org default questionnaire templates", description="Returns the active org-default questionnaire items automatically seeded into new RFx events.")
def get_default_questionnaire() -> list[dict[str, Any]]:
    return list_default_templates()


@router.post("/api/settings/default-questionnaire", status_code=201, summary="Create or update org default question", description="Adds or updates an org-default questionnaire template item.")
def save_default_questionnaire_item(body: dict[str, Any]) -> dict[str, Any]:
    try:
        return upsert_default_template(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/rfx/{rfx_id}/relative-rules", summary="List relative commercial pricing rules", description="Lists active vendor relative price rules (e.g. +10% vs last year, -15% plastics) for an RFx.")
def get_relative_rules(rfx_id: UUID, vendor_id: UUID | None = Query(None)) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return list_relative_rules(rfx_id, vendor_id=vendor_id)


@router.post("/api/rfx/{rfx_id}/relative-rules", status_code=201, summary="Create relative commercial pricing rule", description="Registers a structured relative pricing rule evaluated deterministically in Decimal against org-wide vendor_quote_history.")
def add_relative_rule(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return create_relative_rule(rfx_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/rfx/{rfx_id}/relative-rules/resolve", summary="Resolve relative pricing rules deterministically", description="Evaluates all active relative rules against org-wide vendor quote history; flags overlapping collisions as ambiguous and missing anchors as missing.")
def resolve_rules(rfx_id: UUID, vendor_id: UUID | None = Query(None)) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return resolve_rfx_relative_rules_preview(rfx_id, vendor_id=vendor_id)


@router.get("/api/rfx/{rfx_id}/tco", summary="Get RFx TCO summary & flip thresholds", description="Returns buyer TCO assumptions, per-vendor origin/shipping/lead-time/credit/toll breakdown from v_vendor_tco_summary, and ranking-stability flip thresholds.")
def get_tco(rfx_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    return get_rfx_tco_summary(rfx_id)


@router.put("/api/rfx/{rfx_id}/tco/config", summary="Update RFx TCO assumptions & recompute", description="Updates buyer location, cost of capital % p.a. (0=disabled), credit benchmark days, target lead time, and delay cost %/day, then recomputes pure-Decimal TCO.")
def save_tco_config(rfx_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return update_rfx_tco_config(rfx_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/rfx/{rfx_id}/tco/recompute", summary="Recompute TCO values", description="Deterministically recomputes tolls/duties, working-capital credit cost, lead-time delay cost, and total TCO unit INR for current normalized cells.")
def run_tco_recompute(rfx_id: UUID) -> dict[str, Any]:
    _require_active(rfx_id)
    return recompute_rfx_tco(rfx_id)


@router.patch("/api/rfx/{rfx_id}/vendors/{vendor_id}/logistics", summary="Update per-RFx vendor logistics & tolls", description="Overrides vendor origin, shipping responsibility, quoted lead time, credit days, or toll/duty rates for this RFx and recomputes TCO.")
def patch_vendor_logistics(rfx_id: UUID, vendor_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
    _require_active(rfx_id)
    try:
        return update_rfx_vendor_logistics(rfx_id, vendor_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/rfx/{rfx_id}/flip-thresholds", summary="Compute ranking-stability flip thresholds", description="Calculates the exact INR/piece gap where the runner-up vendor overtakes the winning vendor on contested or assumption-driven lines.")
def get_flip_thresholds(rfx_id: UUID, qualified_only: bool = Query(True)) -> list[dict[str, Any]]:
    _require_active(rfx_id)
    return compute_ranking_flip_thresholds(rfx_id, qualified_only=qualified_only)


@router.get("/api/rfx/{rfx_id}/vendor-org-notes", summary="Get org-wide vendor note summaries for RFx", description="Returns compact org-level vendor behavioral notes, quirks, and logistics priors for each vendor participating in this RFx.")
def get_vendor_org_notes(rfx_id: UUID) -> dict[str, dict[str, Any]]:
    _require_active(rfx_id)
    return get_rfx_vendor_org_notes_summary(rfx_id)
