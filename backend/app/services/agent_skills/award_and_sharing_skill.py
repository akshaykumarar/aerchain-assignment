"""Award, scorecard config, sharing export, and internal org vendor-memory skill."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.app.services.agent_skills.resolvers import resolve_vendor_id
from backend.app.services.award_service import ScenarioConstraints, finalize_award, get_final_award
from backend.app.services.scorecard_service import ScorecardConfig, update_scorecard_config
from backend.app.services.sharing_service import save_share_email_stub
from backend.app.services.vendor_profile_service import (
    clean_vendor_feedback_note,
    compute_vendor_history_rankings,
    create_vendor_note,
    get_rfx_vendor_org_notes_summary,
)


def read_vendor_memory_and_award(rfx_id: UUID) -> dict[str, Any]:
    """Read org vendor notes, rankings, and finalized award state."""
    return {
        "org_vendor_notes": get_rfx_vendor_org_notes_summary(rfx_id),
        "rankings": compute_vendor_history_rankings(),
        "final_award": get_final_award(rfx_id),
    }


def execute_award_or_share_action(rfx_id: UUID, action_kind: str, payload: dict[str, Any], rationale: str = "", *, actor: str = "buyer") -> dict[str, Any]:
    """Execute a buyer-confirmed scorecard, award, share, or vendor-note action."""
    clean_note = rationale.strip() or str(payload.get("rationale") or "")

    if action_kind == "update_scorecard_config":
        cfg = ScorecardConfig(
            commercial_weight=Decimal(str(payload.get("commercial_weight", 35))),
            technical_weight=Decimal(str(payload.get("technical_weight", 35))),
            historical_weight=Decimal(str(payload.get("historical_weight", 30))),
            cost_basis=str(payload.get("cost_basis") or "tco_if_known"),
            qualified_only=bool(payload.get("qualified_only", True)),
        )
        return update_scorecard_config(rfx_id, cfg, actor=actor)

    if action_kind == "finalize_award":
        if len(clean_note) < 5:
            raise ValueError("Final award rationale must be at least 5 characters.")
        constraints = ScenarioConstraints(
            name=str(payload.get("scenario_name") or "Final Approved Award"),
            qualified_only=bool(payload.get("qualified_only", True)),
            max_vendors=payload.get("max_vendors"),
            excluded_vendors=tuple(str(x).upper() for x in (payload.get("excluded_vendors") or [])),
            apply_conditional_discounts=bool(payload.get("apply_conditional_discounts", True)),
        )
        return finalize_award(
            rfx_id,
            constraints,
            rationale=clean_note,
            approved_by=actor,
            acknowledge_provisional=bool(payload.get("acknowledge_provisional", False)),
        )

    if action_kind == "save_stub_email_share":
        raw_recips = payload.get("recipients") or ([payload["to_email"]] if payload.get("to_email") else [])
        recipients = [str(r).strip() for r in raw_recips if str(r).strip()]
        if not recipients:
            raise ValueError("At least one recipient email is required.")
        sections = list(payload.get("sections") or ["line_items", "vendors", "comparison", "issues"])
        return save_share_email_stub(
            rfx_id,
            recipients=recipients,
            subject=str(payload.get("subject") or "RFx Package Share"),
            body_text=str(payload.get("body_text") or payload.get("message") or ""),
            selected_sections=sections,
            actor=actor,
        )

    if action_kind == "create_vendor_feedback_note":
        vref = payload.get("vendor_ref") or payload.get("vendor_id")
        if not vref:
            raise ValueError("vendor_ref is required.")
        vid = resolve_vendor_id(rfx_id, str(vref), org_wide=True)
        raw_note = str(payload.get("raw_note") or "").strip()
        if not raw_note:
            raise ValueError("raw_note is required.")
        cleaned = clean_vendor_feedback_note(raw_note)
        return create_vendor_note(
            vid,
            raw_note=raw_note,
            cleaned_summary=cleaned.get("cleaned_summary") or raw_note,
            structured_traits=cleaned.get("structured_traits") or {},
            rfx_id=rfx_id,
            actor=actor,
        )

    raise ValueError(f"Unknown award/share action_kind {action_kind!r}")
