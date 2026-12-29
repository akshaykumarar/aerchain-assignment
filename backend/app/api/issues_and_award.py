"""FastAPI endpoints for Issues, Immutable Decisions, FX Overrides, and Award Memo."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.services.award_service import ScenarioConstraints, build_award_memo, run_award_scenario
from backend.app.services.issue_service import (
    list_decisions,
    list_issues,
    resolve_issue,
    sync_issues_from_state,
    update_fx_rate,
)
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx

router = APIRouter(prefix="/api/rfx/{rfx_id}", tags=["issues-and-award"])


class ResolveIssueRequest(BaseModel):
    action_type: str = Field(..., description="confirm | correct | set_assumption | draft_clarification | dismiss")
    rationale: str = Field(..., min_length=3)
    override_type: str | None = None
    override_value: Decimal | None = None
    override_text: str | None = None
    send_stub_email: bool = False


class UpdateFxRequest(BaseModel):
    fx_rate_usd_inr: Decimal = Field(..., gt=0)
    fx_rate_source: str = "Buyer updated reference rate"
    fx_rate_date: str
    rationale: str = Field(..., min_length=3)


class CustomScenarioRequest(BaseModel):
    name: str = "Custom Scenario"
    qualified_only: bool = True
    max_vendors: int | None = Field(None, ge=1, le=5)
    excluded_vendors: list[str] = Field(default_factory=list)
    apply_conditional_discounts: bool = True
    default_freight_assumption_inr_pc: Decimal | None = None
    use_landed_if_known: bool = True


def _require_active(rfx_id: UUID) -> None:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/issues")
def get_issues(
    rfx_id: UUID,
    status: str | None = None,
    severity: str | None = None,
    vendor_code: str | None = None,
) -> dict[str, Any]:
    """List issues ranked by INR impact descending."""
    _require_active(rfx_id)
    return list_issues(rfx_id, status_filter=status, severity_filter=severity, vendor_code=vendor_code)


@router.post("/issues/sync")
def sync_issues(rfx_id: UUID) -> dict[str, Any]:
    """Deterministically detect/refresh issues ranked by ₹ at stake."""
    _require_active(rfx_id)
    return sync_issues_from_state(rfx_id)


@router.post("/issues/{issue_id}/resolve")
def resolve_issue_endpoint(rfx_id: UUID, issue_id: UUID, body: ResolveIssueRequest) -> dict[str, Any]:
    """Apply Confirm / Correct / Set Assumption / Draft Clarification / Dismiss with immutable audit log."""
    _require_active(rfx_id)
    try:
        return resolve_issue(
            rfx_id=rfx_id,
            issue_id=issue_id,
            action_type=body.action_type,
            rationale=body.rationale,
            override_type=body.override_type,
            override_value=body.override_value,
            override_text=body.override_text,
            send_stub_email=body.send_stub_email,
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/decisions")
def get_decisions(rfx_id: UUID) -> list[dict[str, Any]]:
    """Return immutable buyer decision log."""
    _require_active(rfx_id)
    return list_decisions(rfx_id)


@router.post("/fx")
def set_fx_rate(rfx_id: UUID, body: UpdateFxRequest) -> dict[str, Any]:
    """Update locked editable FX rate, log decision, and trigger deterministic recalculation."""
    _require_active(rfx_id)
    return update_fx_rate(rfx_id, body.fx_rate_usd_inr, body.fx_rate_source, body.fx_rate_date, body.rationale)


@router.get("/award/memo")
def get_award_memo(rfx_id: UUID) -> dict[str, Any]:
    """Generate defensible Award Memo with 5 comparison scenarios and PROVISIONAL gate."""
    _require_active(rfx_id)
    return build_award_memo(rfx_id)


@router.post("/award/scenario")
def run_custom_scenario(rfx_id: UUID, body: CustomScenarioRequest) -> dict[str, Any]:
    """Run a custom parameterized deterministic award scenario."""
    _require_active(rfx_id)
    constraints = ScenarioConstraints(
        name=body.name,
        qualified_only=body.qualified_only,
        max_vendors=body.max_vendors,
        excluded_vendors=tuple(body.excluded_vendors),
        apply_conditional_discounts=body.apply_conditional_discounts,
        default_freight_assumption_inr_pc=body.default_freight_assumption_inr_pc,
        use_landed_if_known=body.use_landed_if_known,
    )
    return run_award_scenario(rfx_id, constraints, persist=True)
