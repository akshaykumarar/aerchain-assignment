"""FastAPI endpoints for Issues, Immutable Decisions, FX Overrides, and Award Memo."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.services.award_service import (
    ScenarioConstraints,
    build_award_memo,
    finalize_award,
    get_final_award,
    run_award_scenario,
)
from backend.app.services.scorecard_service import (
    ScorecardConfig,
    compute_vendor_scorecard,
    update_scorecard_config,
)
from backend.app.services.issue_service import (
    get_currency_config,
    list_decisions,
    list_issues,
    resolve_issue,
    sync_issues_from_state,
    update_currency_config,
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
    max_vendors: int | None = Field(None, ge=1)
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


class CurrencyUpdateRequest(BaseModel):
    usd_rate_inr: Decimal | None = Field(None, gt=0)
    usd_default_amount: Decimal | None = Field(None, gt=0)
    usd_rate_source: str | None = Field(None, max_length=200)
    usd_effective_date: str | None = Field(None, max_length=32)
    eur_rate_inr: Decimal | None = Field(None, gt=0)
    eur_default_amount: Decimal | None = Field(None, gt=0)
    eur_rate_source: str | None = Field(None, max_length=200)
    eur_effective_date: str | None = Field(None, max_length=32)
    rationale: str = Field("Updated currency conversion settings", max_length=500)


@router.get("/currency", summary="Get USD and EUR currency converter configuration")
def get_currency(rfx_id: UUID) -> dict[str, Any]:
    """Return persisted USD & EUR rates, default amounts (100), converted previews, and history."""
    _require_active(rfx_id)
    try:
        return get_currency_config(rfx_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/currency", summary="Save USD and EUR currency conversion configuration")
def put_currency(rfx_id: UUID, body: CurrencyUpdateRequest) -> dict[str, Any]:
    """Persist USD and/or EUR rates and default amounts, log immutable history, and recalculate."""
    _require_active(rfx_id)
    try:
        return update_currency_config(
            rfx_id,
            usd_rate_inr=body.usd_rate_inr,
            usd_default_amount=body.usd_default_amount,
            usd_rate_source=body.usd_rate_source,
            usd_effective_date=body.usd_effective_date,
            eur_rate_inr=body.eur_rate_inr,
            eur_default_amount=body.eur_default_amount,
            eur_rate_source=body.eur_rate_source,
            eur_effective_date=body.eur_effective_date,
            rationale=body.rationale,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/fx")
def set_fx_rate(rfx_id: UUID, body: UpdateFxRequest) -> dict[str, Any]:
    """Update locked editable FX rate, log decision, and trigger deterministic recalculation."""
    _require_active(rfx_id)
    return update_fx_rate(rfx_id, body.fx_rate_usd_inr, body.fx_rate_source, body.fx_rate_date, body.rationale)


@router.get("/award/memo")
def get_award_memo(rfx_id: UUID) -> dict[str, Any]:
    """Generate defensible Award Memo with 5 comparison scenarios, weighted scorecard, and PROVISIONAL gate."""
    _require_active(rfx_id)
    return build_award_memo(rfx_id)


class ScorecardConfigRequest(BaseModel):
    commercial_weight: Decimal = Field(Decimal("35"), ge=0, le=100)
    technical_weight: Decimal = Field(Decimal("35"), ge=0, le=100)
    historical_weight: Decimal = Field(Decimal("30"), ge=0, le=100)
    cost_basis: str = Field("tco_if_known", description="tco_if_known | landed_if_known | base")
    qualified_only: bool = True
    coverage_blend_weight: Decimal = Field(Decimal("25"), ge=0, le=50)


@router.get("/award/scorecard", summary="Compute weighted vendor scorecard (Commercial + Technical + Historical)")
def get_vendor_scorecard_endpoint(
    rfx_id: UUID,
    commercial_weight: Decimal | None = None,
    technical_weight: Decimal | None = None,
    historical_weight: Decimal | None = None,
    cost_basis: str | None = None,
    qualified_only: bool | None = None,
) -> dict[str, Any]:
    """Return pure-Decimal weighted vendor ranking. Optional query params preview without saving."""
    _require_active(rfx_id)
    override: ScorecardConfig | None = None
    if any(x is not None for x in (commercial_weight, technical_weight, historical_weight, cost_basis, qualified_only)):
        try:
            override = ScorecardConfig(
                commercial_weight=commercial_weight if commercial_weight is not None else Decimal("35"),
                technical_weight=technical_weight if technical_weight is not None else Decimal("35"),
                historical_weight=historical_weight if historical_weight is not None else Decimal("30"),
                cost_basis=(cost_basis or "tco_if_known"),  # type: ignore[arg-type]
                qualified_only=True if qualified_only is None else qualified_only,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        return compute_vendor_scorecard(rfx_id, override_config=override)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/award/scorecard/config", summary="Save weighted vendor scorecard config for an RFx")
def put_vendor_scorecard_config(rfx_id: UUID, body: ScorecardConfigRequest) -> dict[str, Any]:
    """Validate weights sum to 100%, persist to rfx, log immutable audit event, and recompute."""
    _require_active(rfx_id)
    try:
        cfg = ScorecardConfig(
            commercial_weight=body.commercial_weight,
            technical_weight=body.technical_weight,
            historical_weight=body.historical_weight,
            cost_basis=body.cost_basis,  # type: ignore[arg-type]
            qualified_only=body.qualified_only,
            coverage_blend_weight=body.coverage_blend_weight,
        )
        return update_scorecard_config(rfx_id, cfg)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class FinalizeAwardRequest(BaseModel):
    name: str = "Final Award"
    qualified_only: bool = True
    max_vendors: int | None = Field(None, ge=1)
    excluded_vendors: list[str] = Field(default_factory=list)
    apply_conditional_discounts: bool = True
    default_freight_assumption_inr_pc: Decimal | None = None
    use_landed_if_known: bool = True
    rationale: str = Field(..., min_length=5, max_length=1000)
    approved_by: str = Field("buyer", max_length=120)
    acknowledge_provisional: bool = False


@router.get("/award/final", summary="Get finalized award record for an RFx")
def get_final_award_endpoint(rfx_id: UUID) -> dict[str, Any]:
    """Return the confirmed final award snapshot, or null if not yet awarded."""
    _require_active(rfx_id)
    rec = get_final_award(rfx_id)
    return {"awarded": rec is not None, "final_award": rec}


@router.post("/award/finalize", summary="Finalize and approve the award for selected vendor(s)")
def finalize_award_endpoint(rfx_id: UUID, body: FinalizeAwardRequest) -> dict[str, Any]:
    """Persist the final award allocation, mark RFx as 'awarded', and record immutable approval."""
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
    try:
        return finalize_award(
            rfx_id,
            constraints,
            rationale=body.rationale,
            approved_by=body.approved_by,
            acknowledge_provisional=body.acknowledge_provisional,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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
