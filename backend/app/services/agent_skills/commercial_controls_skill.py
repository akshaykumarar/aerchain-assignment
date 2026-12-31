"""Commercial controls skill: issues, overrides, FX, TCO, logistics, relative rules & recalc."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.app.services.agent_skills.resolvers import resolve_vendor_id
from backend.app.services.issue_service import (
    list_decisions,
    resolve_issue,
    sync_issues_from_state,
    update_currency_config,
)
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.relative_rule_engine import (
    create_relative_rule,
    list_relative_rules,
    resolve_rfx_relative_rules_preview,
)
from backend.app.services.tco_service import (
    compute_ranking_flip_thresholds,
    get_rfx_tco_summary,
    recompute_rfx_tco,
    update_rfx_tco_config,
    update_rfx_vendor_logistics,
)


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    return Decimal(str(val).replace(",", ""))


def read_tco_and_flips(rfx_id: UUID) -> dict[str, Any]:
    """Read TCO breakdown and ranking-stability flip thresholds."""
    return {
        "tco": get_rfx_tco_summary(rfx_id),
        "flip_thresholds": compute_ranking_flip_thresholds(rfx_id, qualified_only=True)[:15],
        "decisions_recent": list_decisions(rfx_id)[:15],
        "relative_rules": list_relative_rules(rfx_id)[:20],
    }


def execute_commercial_action(rfx_id: UUID, action_kind: str, payload: dict[str, Any], target_id: UUID | None = None, action: str | None = None, rationale: str = "", *, actor: str = "buyer") -> dict[str, Any]:
    """Execute a buyer-confirmed commercial control action."""
    clean_note = rationale.strip() or str(payload.get("rationale") or f"Buyer confirmed {action_kind}")

    if action_kind in ("resolve_issue", "draft_clarification"):
        issue_id = target_id or (UUID(str(payload["issue_id"])) if payload.get("issue_id") else None)
        if not issue_id:
            raise ValueError("issue_id is required.")
        act = "draft_clarification" if action_kind == "draft_clarification" else str(action or payload.get("action") or "confirm").strip().lower()
        if act not in ("confirm", "correct", "set_assumption", "draft_clarification", "dismiss"):
            raise ValueError(f"Unsupported issue action {act!r}.")
        ov_val = _dec(payload.get("override_value"))
        return resolve_issue(
            rfx_id=rfx_id,
            issue_id=issue_id,
            action_type=act,
            rationale=clean_note,
            override_type=payload.get("override_type"),
            override_value=ov_val,
            override_text=payload.get("override_text"),
            send_stub_email=bool(payload.get("send_stub_email", False)),
        )

    if action_kind == "update_currency_fx":
        return update_currency_config(
            rfx_id,
            usd_rate_inr=_dec(payload.get("usd_rate_inr")),
            usd_default_amount=_dec(payload.get("usd_default_amount")),
            usd_rate_source=payload.get("usd_rate_source"),
            usd_effective_date=payload.get("usd_effective_date"),
            eur_rate_inr=_dec(payload.get("eur_rate_inr")),
            eur_default_amount=_dec(payload.get("eur_default_amount")),
            eur_rate_source=payload.get("eur_rate_source"),
            eur_effective_date=payload.get("eur_effective_date"),
            rationale=clean_note,
            actor=actor,
        )

    if action_kind == "update_tco_config":
        return update_rfx_tco_config(rfx_id, dict(payload), actor=actor)

    if action_kind == "update_vendor_logistics":
        vref = payload.get("vendor_ref") or payload.get("vendor_id")
        if not vref:
            raise ValueError("vendor_ref is required.")
        vid = resolve_vendor_id(rfx_id, str(vref))
        patch = {k: v for k, v in payload.items() if k not in ("vendor_ref", "vendor_id", "rationale")}
        return update_rfx_vendor_logistics(rfx_id, vid, patch)

    if action_kind == "manage_relative_rules":
        op = str(payload.get("op") or "resolve").strip().lower()
        if op == "create":
            vref = payload.get("vendor_ref") or payload.get("vendor_id")
            if vref:
                payload = {**payload, "vendor_id": str(resolve_vendor_id(rfx_id, str(vref)))}
            return create_relative_rule(rfx_id, payload)
        return {"resolved": resolve_rfx_relative_rules_preview(rfx_id)}

    if action_kind == "recalculate_and_sync":
        rec = run_recalculation(rfx_id, trigger_reason="agent_recalc")
        tco = recompute_rfx_tco(rfx_id)
        iss = sync_issues_from_state(rfx_id)
        return {"recalc": rec, "tco": tco, "issues": iss}

    raise ValueError(f"Unknown commercial action_kind {action_kind!r}")
