"""Tests for Complete Procurement Agent tools & human-in-the-loop action gating."""

from __future__ import annotations

from uuid import uuid4

import pytest

from backend.app.services.analyst_service import (
    TOOL_SPECS,
    _execute_tool,
    execute_agent_action,
)


def test_agent_tool_specs_include_revisions_and_propose_action() -> None:
    names = {t["function"]["name"] for t in TOOL_SPECS}
    assert "list_revisions_and_emails" in names
    assert "propose_action" in names
    assert "get_vendor_scorecard" in names
    assert "run_award_scenario" in names
    assert "run_readonly_sql" in names
    assert "make_chart" in names
    assert "prepare_export" in names


def test_propose_action_validates_uuid_and_never_writes_db() -> None:
    actions: list[dict] = []
    bad = _execute_tool(
        "propose_action",
        {
            "action_kind": "resolve_issue",
            "title": "Bad UUID test",
            "summary": "Should fail cleanly",
            "target_id": "not-a-uuid",
            "action": "dismiss",
            "rationale": "test",
        },
        uuid4(),
        uuid4(),
        [],
        [],
        [],
        [],
        actions,
    )
    assert "error" in bad
    assert actions == []

    target = str(uuid4())
    ok = _execute_tool(
        "propose_action",
        {
            "action_kind": "decide_revision",
            "title": "Ignore noisy email revision",
            "summary": "Marks revision ignored without overwriting active quote.",
            "target_id": target,
            "action": "ignore",
            "rationale": "Buyer asked to disregard this email.",
        },
        uuid4(),
        uuid4(),
        [],
        [],
        [],
        [],
        actions,
    )
    assert ok["status"] == "proposed_for_buyer_confirmation"
    assert len(actions) == 1
    assert actions[0]["status"] == "awaiting_buyer_confirmation"
    assert actions[0]["action"] == "ignore"
    assert actions[0]["target_id"] == target


def test_execute_agent_action_rejects_invalid_kinds_and_actions() -> None:
    with pytest.raises(ValueError, match="Unsupported action_kind"):
        execute_agent_action(rfx_id=uuid4(), action_kind="drop_tables", target_id=uuid4())

    with pytest.raises(ValueError, match="Unsupported revision action"):
        execute_agent_action(rfx_id=uuid4(), action_kind="decide_revision", target_id=uuid4(), action="force_delete")

    with pytest.raises(ValueError, match="Unsupported issue action"):
        execute_agent_action(rfx_id=uuid4(), action_kind="resolve_issue", target_id=uuid4(), action="nuke")
