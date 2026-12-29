"""Phase 4 unit tests for exact award scenario subset solver & conditional discount logic."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.award_service import ScenarioConstraints, _evaluate_subset


def test_conditional_discount_triggers_above_threshold_and_vanishes_in_split() -> None:
    """Conditional volume rebate MUST apply when threshold is met and vanish when split below."""
    vid_a, vid_b = uuid4(), uuid4()
    l1, l2 = uuid4(), uuid4()
    lines = [
        {"id": l1, "line_number": 1, "item_code": "T1", "description": "Box 1", "annual_qty": Decimal("100000")},
        {"id": l2, "line_number": 2, "item_code": "T2", "description": "Box 2", "annual_qty": Decimal("100000")},
    ]
    vendor_by_id = {
        vid_a: {"id": vid_a, "vendor_code": "A", "name": "Alpha"},
        vid_b: {"id": vid_b, "vendor_code": "B", "name": "Beta"},
    }
    profiles = {
        vid_a: {"conditional_discount": None},
        vid_b: {"conditional_discount": {"pct": "5", "threshold_amount": "100000", "currency": "USD"}},
    }
    # FX = 86.50 -> threshold = INR 8,650,000
    cell_map = {
        (l1, vid_a): {"base_unit_inr": Decimal("50"), "freight_per_piece_inr": Decimal("0"), "status": "derived"},
        (l2, vid_a): {"base_unit_inr": Decimal("50"), "freight_per_piece_inr": Decimal("0"), "status": "derived"},
        # Beta cheaper on both lines if given full volume (10M > 8.65M) -> rebate triggers!
        (l1, vid_b): {"base_unit_inr": Decimal("48"), "freight_per_piece_inr": Decimal("0"), "status": "derived"},
        (l2, vid_b): {"base_unit_inr": Decimal("48"), "freight_per_piece_inr": Decimal("0"), "status": "derived"},
    }
    ly_bench = {l1: Decimal("52")}  # ONLY 1 of 2 lines comparable!

    full_b = _evaluate_subset(
        subset_ids=(vid_b,), lines=lines, cell_map=cell_map,
        vendor_by_id=vendor_by_id, profiles=profiles, ly_bench=ly_bench,
        fx_rate=Decimal("86.50"),
        constraints=ScenarioConstraints(name="Full B", qualified_only=False, apply_conditional_discounts=True),
    )
    assert full_b["discount_active_codes"] == ["B"]
    # 200,000 * (48 * 0.95) = 9,120,000
    assert full_b["total_cost_inr"] == Decimal("9120000.00")
    # YoY computed strictly on 1 comparable line! (52 - 45.60) * 100,000 = 640,000
    assert full_b["yoy_lines_count"] == 1
    assert full_b["yoy_savings_inr"] == Decimal("640000.00")

    # Now make Beta win ONLY line 1 (4.8M < 8.65M) -> rebate MUST VANISH!
    cell_map[(l2, vid_a)]["base_unit_inr"] = Decimal("40")
    split = _evaluate_subset(
        subset_ids=(vid_a, vid_b), lines=lines, cell_map=cell_map,
        vendor_by_id=vendor_by_id, profiles=profiles, ly_bench=ly_bench,
        fx_rate=Decimal("86.50"),
        constraints=ScenarioConstraints(name="Split", qualified_only=False, apply_conditional_discounts=True),
    )
    assert split["discount_active_codes"] == []
    # L1 -> B at 48 (4.8M), L2 -> A at 40 (4.0M) => 8.8M
    assert split["total_cost_inr"] == Decimal("8800000.00")
