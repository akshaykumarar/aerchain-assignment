"""Unit tests for finalize_award validation and contract."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.award_service import ScenarioConstraints, finalize_award


def test_finalize_award_requires_rationale() -> None:
    with pytest.raises(ValueError, match="rationale"):
        finalize_award(uuid4(), ScenarioConstraints(name="Test"), rationale="ok")


def test_finalize_award_blocks_infeasible_scenario() -> None:
    with patch("backend.app.services.award_service.run_award_scenario", return_value={"feasible": False, "covered_lines": 0, "scenario_id": None}):
        with pytest.raises(ValueError, match="infeasible"):
            finalize_award(uuid4(), ScenarioConstraints(name="Test"), rationale="Valid buyer rationale")


def test_finalize_award_blocks_unacknowledged_provisional() -> None:
    with patch(
        "backend.app.services.award_service.run_award_scenario",
        return_value={"feasible": True, "covered_lines": 10, "scenario_id": str(uuid4()), "is_provisional": True},
    ):
        with pytest.raises(ValueError, match="provisional"):
            finalize_award(
                uuid4(),
                ScenarioConstraints(name="Test"),
                rationale="Valid buyer rationale",
                acknowledge_provisional=False,
            )
