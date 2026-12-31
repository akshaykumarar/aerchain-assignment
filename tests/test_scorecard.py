"""Unit tests for the pure-Decimal Weighted Vendor Scorecard (Commercial + Technical + Historical)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.services.scorecard_service import ScorecardConfig, compute_scorecard_from_data


def _sample_ids():
    l1, l2 = uuid4(), uuid4()
    va, vb, vc, vd = uuid4(), uuid4(), uuid4(), uuid4()
    q1, q2, q3 = uuid4(), uuid4(), uuid4()
    return l1, l2, va, vb, vc, vd, q1, q2, q3


def test_scorecard_weight_validation() -> None:
    """Weights must sum to 100% and cannot be negative."""
    cfg = ScorecardConfig(commercial_weight=Decimal("33.33"), technical_weight=Decimal("33.33"), historical_weight=Decimal("33.34"))
    assert cfg.commercial_weight == Decimal("33.33")

    with pytest.raises(ValidationError):
        ScorecardConfig(commercial_weight=Decimal("50"), technical_weight=Decimal("50"), historical_weight=Decimal("10"))

    with pytest.raises(ValidationError):
        ScorecardConfig(commercial_weight=Decimal("-10"), technical_weight=Decimal("60"), historical_weight=Decimal("50"))


def test_scorecard_divergence_and_weight_flip() -> None:
    """Lowest cost differs from Best Overall under 35/35/30 and flips under 80/10/10."""
    l1, l2, va, vb, vc, _vd, q1, q2, q3 = _sample_ids()
    lines = [
        {"id": l1, "line_number": 1, "item_code": "SKU-1", "annual_qty": Decimal("1000")},
        {"id": l2, "line_number": 2, "item_code": "SKU-2", "annual_qty": Decimal("1000")},
    ]
    vendors = [
        {"id": va, "vendor_code": "S1", "name": "Supplier One", "city": "Pune", "qualification_status": "qualified"},
        {"id": vb, "vendor_code": "S2", "name": "Supplier Two", "city": "Surat", "qualification_status": "qualified"},
        {"id": vc, "vendor_code": "S3", "name": "Supplier Three", "city": "Vapi", "qualification_status": "disqualified"},
    ]
    cell_map = {
        (l1, va): {"base_unit_inr": Decimal("12.00"), "freight_per_piece_inr": Decimal("1.00"), "tco_unit_inr": Decimal("13.00"), "status": "stated"},
        (l2, va): {"base_unit_inr": Decimal("12.00"), "freight_per_piece_inr": Decimal("1.00"), "tco_unit_inr": Decimal("13.00"), "status": "stated"},
        (l1, vb): {"base_unit_inr": Decimal("9.50"), "freight_per_piece_inr": Decimal("0.50"), "tco_unit_inr": Decimal("10.00"), "status": "stated"},
        (l2, vb): {"base_unit_inr": Decimal("9.50"), "freight_per_piece_inr": Decimal("0.50"), "tco_unit_inr": Decimal("10.00"), "status": "stated"},
        # Disqualified vendor with cheapest price
        (l1, vc): {"base_unit_inr": Decimal("8.00"), "freight_per_piece_inr": Decimal("0.00"), "tco_unit_inr": Decimal("8.00"), "status": "stated"},
        (l2, vc): {"base_unit_inr": Decimal("8.00"), "freight_per_piece_inr": Decimal("0.00"), "tco_unit_inr": Decimal("8.00"), "status": "stated"},
    }
    questions = [
        {"id": q1, "q_num": 1, "category": "Quality", "is_mandatory": True, "requires_attachment": True, "required_cert_type": "CERT_A", "expected_answer_type": "yes_no"},
        {"id": q2, "q_num": 2, "category": "Delivery", "is_mandatory": True, "requires_attachment": False, "required_cert_type": None, "expected_answer_type": "number_days"},
        {"id": q3, "q_num": 3, "category": "Eco", "is_mandatory": False, "requires_attachment": False, "required_cert_type": None, "expected_answer_type": "text"},
    ]
    responses = {
        va: {
            q1: {"raw_answer": "Yes", "normalized_answer": "yes", "proof_status": "verified", "status": "stated"},
            q2: {"raw_answer": "10 days", "normalized_answer": "10 days", "proof_status": "not_required", "status": "stated"},
            q3: {"raw_answer": "Recycled kraft 80%", "normalized_answer": "Recycled kraft 80%", "proof_status": "not_required", "status": "stated"},
        },
        vb: {
            q1: {"raw_answer": "Yes", "normalized_answer": "yes", "proof_status": "verified", "status": "stated"},
            q2: {"raw_answer": "20 days", "normalized_answer": "20 days", "proof_status": "not_required", "status": "stated"},
            # Optional Q3 left blank
        },
        vc: {
            q1: {"raw_answer": "Yes", "normalized_answer": "yes", "proof_status": "expired_doc", "status": "stated"},
            q2: {"raw_answer": "", "normalized_answer": "blank", "proof_status": "not_required", "status": "missing"},
        },
    }
    certs = {
        va: {"CERT_A": {"cert_valid_until": "2028-01-01"}},
        vb: {"CERT_A": {"cert_valid_until": "2028-01-01"}},
        vc: {"CERT_A": {"cert_valid_until": "2020-01-01"}},
    }
    history = {
        "S1": {"overall_avg_score": "1.60", "tier": "Preferred", "scored_notes": 8, "total_notes": 8, "trend": "improving", "positive_count": 7, "mixed_count": 1, "negative_count": 0},
        "S2": {"overall_avg_score": "-0.80", "tier": "High Risk", "scored_notes": 5, "total_notes": 5, "trend": "declining", "positive_count": 1, "mixed_count": 0, "negative_count": 4},
        "S3": {"overall_avg_score": "0.00", "tier": "Conditional", "scored_notes": 2, "total_notes": 2, "trend": "insufficient_data", "positive_count": 1, "mixed_count": 0, "negative_count": 1},
    }

    balanced = compute_scorecard_from_data(
        rfx_number=9999,
        config=ScorecardConfig(commercial_weight=Decimal("35"), technical_weight=Decimal("35"), historical_weight=Decimal("30"), qualified_only=True),
        lines=lines,
        vendors=vendors,
        cell_map=cell_map,
        questions=questions,
        responses_by_vendor=responses,
        certs_by_vendor=certs,
        history_by_code=history,
        eval_date=date(2026, 12, 31),
    )
    assert balanced["leaders"]["lowest_cost"]["vendor_code"] == "S2"
    assert balanced["leaders"]["best_overall"]["vendor_code"] == "S1"
    assert balanced["divergence_note"] is not None
    # Disqualified vendor S3 must NOT beat qualified suppliers when qualified_only=True
    assert balanced["vendors"][-1]["vendor_code"] == "S3"
    assert balanced["vendors"][-1]["eligible_for_winner"] is False

    # Shift to heavy cost weight -> S2 overtakes S1
    cost_heavy = compute_scorecard_from_data(
        rfx_number=9999,
        config=ScorecardConfig(commercial_weight=Decimal("80"), technical_weight=Decimal("10"), historical_weight=Decimal("10"), qualified_only=True),
        lines=lines,
        vendors=vendors,
        cell_map=cell_map,
        questions=questions,
        responses_by_vendor=responses,
        certs_by_vendor=certs,
        history_by_code=history,
        eval_date=date(2026, 12, 31),
    )
    assert cost_heavy["leaders"]["best_overall"]["vendor_code"] == "S2"


def test_missing_historical_pillar_renormalizes_honestly() -> None:
    """New vendor with zero history notes reports None / Insufficient Data, never 0."""
    l1, l2, va, vb, _vc, _vd, q1, _q2, _q3 = _sample_ids()
    lines = [{"id": l1, "line_number": 1, "item_code": "SKU-1", "annual_qty": Decimal("500")}]
    vendors = [
        {"id": va, "vendor_code": "N1", "name": "New Supplier", "city": "Mumbai", "qualification_status": "qualified"},
        {"id": vb, "vendor_code": "N2", "name": "Unpriced Supplier", "city": "Delhi", "qualification_status": "pending_review"},
    ]
    cell_map = {
        (l1, va): {"base_unit_inr": Decimal("20.00"), "freight_per_piece_inr": None, "tco_unit_inr": None, "status": "stated"},
        (l1, vb): {"base_unit_inr": None, "freight_per_piece_inr": None, "tco_unit_inr": None, "status": "missing"},
    }
    questions = [
        {"id": q1, "q_num": 1, "category": "Quality", "is_mandatory": True, "requires_attachment": False, "required_cert_type": None, "expected_answer_type": "yes_no"},
    ]
    responses = {
        va: {q1: {"raw_answer": "Yes", "normalized_answer": "yes", "proof_status": "not_required", "status": "stated"}},
    }
    res = compute_scorecard_from_data(
        rfx_number=9999,
        config=ScorecardConfig(),
        lines=lines,
        vendors=vendors,
        cell_map=cell_map,
        questions=questions,
        responses_by_vendor=responses,
        certs_by_vendor={},
        history_by_code={},  # zero history notes
    )
    n1 = next(v for v in res["vendors"] if v["vendor_code"] == "N1")
    assert n1["historical"]["score"] is None
    assert n1["historical"]["tier"] == "Insufficient Data"
    assert n1["is_provisional_score"] is True
    assert n1["missing_pillars"] == ["historical"]
    assert n1["pillars_available"] == "2/3"
    assert n1["overall_score"] == "100.00"  # 100 on Comm & 100 on Tech, renormalized!

    n2 = next(v for v in res["vendors"] if v["vendor_code"] == "N2")
    assert n2["commercial"]["score"] is None
    assert n2["technical"]["score"] is None
    assert n2["overall_score"] is None


def test_empty_rfx_returns_clean_scorecard() -> None:
    """Zero lines, zero vendors, zero questions never raises ZeroDivisionError."""
    res = compute_scorecard_from_data(
        rfx_number=9999,
        config=ScorecardConfig(),
        lines=[],
        vendors=[],
        cell_map={},
        questions=[],
        responses_by_vendor={},
        certs_by_vendor={},
        history_by_code={},
    )
    assert res["vendors"] == []
    assert res["leaders"]["best_overall"] is None
    assert res["divergence_note"] is None
