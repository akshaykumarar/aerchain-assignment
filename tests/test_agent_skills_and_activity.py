"""Tests for modular RFx Agent Skills, InteractivePrompt, Line Import, Checklist & Activity Feed."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from backend.app.services.agent_skills import ALL_ACTION_KINDS, InteractivePrompt
from backend.app.services.analyst_service import TOOL_SPECS, _execute_tool, execute_agent_action
from backend.app.services.line_import_service import validate_import_line


def test_tool_specs_unique_and_cover_full_skill_registry() -> None:
    names = [t["function"]["name"] for t in TOOL_SPECS]
    assert len(names) == len(set(names)), "Duplicate tool names in TOOL_SPECS!"
    for expected in (
        "describe_data",
        "run_readonly_sql",
        "get_vendor_scorecard",
        "run_award_scenario",
        "get_tco_and_flip_thresholds",
        "get_pending_vendors",
        "get_vendor_memory_and_award",
        "get_checklist",
        "get_template_download_link",
        "recalculate_and_sync_now",
        "ask_user_interactive",
        "navigate_stage",
        "list_revisions_and_emails",
        "propose_action",
    ):
        assert expected in names, f"Missing tool {expected}"

    propose = next(t for t in TOOL_SPECS if t["function"]["name"] == "propose_action")
    enum_vals = set(propose["function"]["parameters"]["properties"]["action_kind"]["enum"])
    assert enum_vals == ALL_ACTION_KINDS


def test_interactive_prompt_always_enforces_custom_input() -> None:
    p = InteractivePrompt(
        id="p1",
        question="How should we handle missing freight?",
        input_mode="single_choice",
        options=[{"label": "Assume Rs 1.50/pc", "value": "1.50", "recommended": True}],
    )
    assert p.allow_custom is True

    prompts: list[dict] = []
    out = _execute_tool(
        "ask_user_interactive",
        {
            "question": "Pick target lead time",
            "input_mode": "number",
            "custom_placeholder": "Enter days…",
        },
        uuid4(),
        uuid4(),
        [],
        [],
        [],
        [],
        [],
        prompts,
        [],
    )
    assert out["status"] == "interactive_prompt_attached"
    assert len(prompts) == 1
    assert prompts[0]["allow_custom"] is True


def test_navigate_stage_and_propose_rfx_level_action() -> None:
    ui: list[dict] = []
    actions: list[dict] = []
    out_nav = _execute_tool(
        "navigate_stage",
        {"stage": "compare"},
        uuid4(),
        uuid4(),
        [],
        [],
        [],
        [],
        actions,
        [],
        ui,
    )
    assert out_nav["status"] == "stage_switch_requested"
    assert ui == [{"kind": "navigate_stage", "stage": "compare"}]

    out_prop = _execute_tool(
        "propose_action",
        {
            "action_kind": "update_currency_fx",
            "title": "Update USD to 96.00 INR",
            "summary": "Bank forward rate update",
            "payload_json": '{"usd_rate_inr": "96.00"}',
            "rationale": "Treasury guidance",
        },
        uuid4(),
        uuid4(),
        [],
        [],
        [],
        [],
        actions,
        [],
        ui,
    )
    assert out_prop["status"] == "proposed_for_buyer_confirmation"
    assert actions[0]["target_id"] is None
    assert actions[0]["payload"]["usd_rate_inr"] == "96.00"


def test_validate_import_line_boxes_and_consumables() -> None:
    box = validate_import_line({
        "description": "5-Ply Export Carton",
        "item_kind": "corrugated_box",
        "uom": "piece",
        "annual_qty_str": "12,500",
        "ply": 5,
        "length_mm": "500",
        "width_mm": "400",
        "height_mm": "300",
    }, 0)
    assert box["annual_qty"] == "12500"
    assert box["ply"] == 5
    assert Decimal(box["length_mm"]) == Decimal("500")

    tape = validate_import_line({
        "description": "Clear BOPP Tape",
        "item_kind": "film_or_tape",
        "uom": "roll",
        "annual_qty_str": "2000",
        "ply": 3,
        "thickness_mm": "0.045",
        "dimension_spec": "48mm x 100m",
    }, 1)
    assert tape["ply"] is None
    assert tape["length_mm"] is None
    assert tape["uom"] == "roll"

    with pytest.raises(ValueError, match="missing description"):
        validate_import_line({"description": "  "}, 0)


def test_execute_agent_action_rejects_bad_kind() -> None:
    with pytest.raises(ValueError, match="Unsupported action_kind"):
        execute_agent_action(rfx_id=uuid4(), action_kind="wipe_db", payload={})
