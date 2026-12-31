"""Regression tests for award constraints, dynamic qualification, and Analyst follow-ups."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.analyst_service import extract_follow_ups, verify_prose_numbers
from backend.app.services.qualification import is_answer_compliant


def test_is_answer_compliant_handles_all_expected_types() -> None:
    # yes_no requires affirmative answer
    assert is_answer_compliant(expected_answer_type="yes_no", raw_answer="Yes", normalized_answer="yes", status="stated") is True
    assert is_answer_compliant(expected_answer_type="yes_no", raw_answer="No", normalized_answer="no", status="stated") is False
    assert is_answer_compliant(expected_answer_type="yes_no", raw_answer=None, normalized_answer="blank", status="missing") is False

    # text accepts substantive text, rejects blank / n/a / no / tbd
    assert is_answer_compliant(
        expected_answer_type="text",
        raw_answer="Closed-container 24h sniff test at 40C using water-based inks.",
        normalized_answer="text",
        status="stated",
    ) is True
    assert is_answer_compliant(expected_answer_type="text", raw_answer="N/A", normalized_answer="text", status="stated") is False
    assert is_answer_compliant(expected_answer_type="text", raw_answer="TBD", normalized_answer="text", status="stated") is False
    assert is_answer_compliant(expected_answer_type="text", raw_answer="no", normalized_answer="no", status="stated") is False

    # number_days requires numeric value
    assert is_answer_compliant(expected_answer_type="number_days", raw_answer="7 calendar days", normalized_answer="numeric", status="stated") is True
    assert is_answer_compliant(expected_answer_type="number_days", raw_answer="Will confirm later", normalized_answer="text", status="stated") is False


def test_extract_follow_ups_strips_block_before_number_verification() -> None:
    raw = (
        "Currently **0** vendors cleared the strict gate. Unfiltered total is **₹51.91 L**.\n\n"
        "[[FOLLOW_UPS]]\n"
        '{"needs_clarification": true, "questions": ["Should we optimize for lowest cost or reliability?", "Single-source or split award?"]}\n'
        "[[/FOLLOW_UPS]]"
    )
    prose, fqs, needs_clar = extract_follow_ups(raw)
    assert "[[FOLLOW_UPS]]" not in prose
    assert needs_clar is True
    assert len(fqs) == 2
    ver = verify_prose_numbers(prose, [{"total_cost_inr": "5191000"}])
    assert ver["all_verified"] is True


def test_extract_follow_ups_handles_missing_or_bad_json_gracefully() -> None:
    prose, fqs, needs_clar = extract_follow_ups("Plain grounded answer with no block.")
    assert prose == "Plain grounded answer with no block."
    assert fqs == []
    assert needs_clar is False

    prose2, fqs2, needs_clar2 = extract_follow_ups("Answer.\n[[FOLLOW_UPS]]{broken[[/FOLLOW_UPS]]")
    assert prose2 == "Answer."
    assert fqs2 == []
    assert needs_clar2 is False
