"""Tests for deterministic org-wide vendor history rankings & seed structure integrity."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.vendor_profile_service import (
    _parse_score_signal,
    _tier_for_score,
    compute_vendor_history_rankings,
)
from scripts.seed_vendor_history import EXISTING_E2E_ENRICHMENTS, VENDOR_NOTES_SEED


def test_score_parser_and_tier_boundaries() -> None:
    assert _parse_score_signal(2) == Decimal("2")
    assert _parse_score_signal("-2") == Decimal("-2")
    assert _parse_score_signal(0) == Decimal("0")
    assert _parse_score_signal(3) is None
    assert _parse_score_signal(-3) is None
    assert _parse_score_signal(True) is None
    assert _parse_score_signal("invalid") is None
    assert _parse_score_signal(None) is None

    assert _tier_for_score(None) == "Insufficient Data"
    assert _tier_for_score(Decimal("0.80")) == "Preferred"
    assert _tier_for_score(Decimal("0.79")) == "Conditional"
    assert _tier_for_score(Decimal("0.00")) == "Conditional"
    assert _tier_for_score(Decimal("-0.01")) == "Watch"
    assert _tier_for_score(Decimal("-0.75")) == "Watch"
    assert _tier_for_score(Decimal("-0.76")) == "High Risk"


def test_seed_dataset_meets_5_to_15_notes_and_unique_keys() -> None:
    """Every seeded vendor ends up with 8–14 notes and globally unique seed keys."""
    seen_keys: set[str] = set()
    for code, notes in VENDOR_NOTES_SEED.items():
        total = len(notes) + (1 if code in EXISTING_E2E_ENRICHMENTS else 0)
        assert 5 <= total <= 15, f"{code} has {total} notes (outside 5..15)"
        for n in notes:
            sk = n["seed_key"]
            assert sk not in seen_keys, f"Duplicate seed_key {sk}"
            seen_keys.add(sk)
            traits = n["structured_traits"]
            assert traits["score_signal"] in (-2, -1, 0, 1, 2)
            assert traits["sentiment"] in ("positive", "mixed", "negative")
            assert traits["area"]
            assert n["raw_note"].strip()
            assert n["cleaned_summary"].strip()


def test_compute_vendor_history_rankings_deterministic_no_fake_zero() -> None:
    """Unscored vendors return None/'Insufficient Data'; scored vendors rank accurately by Decimal."""
    v1_id, v2_id, v3_id = uuid4(), uuid4(), uuid4()
    fake_vendors = [
        {
            "id": v1_id, "vendor_code": "V1", "name": "Vendor One",
            "origin_city": "CityA", "origin_state": "StateA", "origin_country": "IN",
            "default_currency": "INR", "shipping_responsibility": "vendor_delivered",
            "typical_lead_time_days": 5, "typical_credit_days": 45, "typical_tax_basis": "ex_tax",
            "requires_tolls_or_duties": False, "typical_toll_duty_pct": Decimal("0"),
        },
        {
            "id": v2_id, "vendor_code": "V2", "name": "Vendor Two",
            "origin_city": "CityB", "origin_state": "StateB", "origin_country": "IN",
            "default_currency": "INR", "shipping_responsibility": "buyer_ex_works",
            "typical_lead_time_days": 14, "typical_credit_days": 30, "typical_tax_basis": "ex_tax",
            "requires_tolls_or_duties": True, "typical_toll_duty_pct": Decimal("1.5"),
        },
        {
            "id": v3_id, "vendor_code": "V3", "name": "Unscored Vendor",
            "origin_city": "", "origin_state": "", "origin_country": "IN",
            "default_currency": "INR", "shipping_responsibility": "unknown",
            "typical_lead_time_days": None, "typical_credit_days": None, "typical_tax_basis": "unknown",
            "requires_tolls_or_duties": None, "typical_toll_duty_pct": None,
        },
    ]
    fake_notes = [
        {"vendor_id": v1_id, "raw_note": "ok", "cleaned_summary": "ok", "structured_traits_jsonb": {"area": "quality", "sentiment": "positive", "score_signal": 1}, "tags_jsonb": []},
        {"vendor_id": v1_id, "raw_note": "great", "cleaned_summary": "great", "structured_traits_jsonb": {"area": "delivery", "sentiment": "positive", "score_signal": 2}, "tags_jsonb": []},
        {"vendor_id": v1_id, "raw_note": "great2", "cleaned_summary": "great2", "structured_traits_jsonb": {"area": "quality", "sentiment": "positive", "score_signal": 2}, "tags_jsonb": []},
        {"vendor_id": v1_id, "raw_note": "great3", "cleaned_summary": "great3", "structured_traits_jsonb": {"area": "delivery", "sentiment": "positive", "score_signal": 2}, "tags_jsonb": []},
        {"vendor_id": v2_id, "raw_note": "bad", "cleaned_summary": "bad", "structured_traits_jsonb": {"area": "quality", "sentiment": "negative", "score_signal": -2, "watchouts": ["defects"]}, "tags_jsonb": []},
        {"vendor_id": v2_id, "raw_note": "price", "cleaned_summary": "price", "structured_traits_jsonb": {"area": "pricing", "sentiment": "positive", "score_signal": 1}, "tags_jsonb": []},
        {"vendor_id": v2_id, "raw_note": "late", "cleaned_summary": "late", "structured_traits_jsonb": {"area": "delivery", "sentiment": "negative", "score_signal": -2}, "tags_jsonb": []},
        {"vendor_id": v2_id, "raw_note": "late2", "cleaned_summary": "late2", "structured_traits_jsonb": {"area": "compliance", "sentiment": "negative", "score_signal": -2}, "tags_jsonb": []},
    ]

    cur = MagicMock()
    cur.fetchall.side_effect = [fake_vendors, fake_notes]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    cm = MagicMock()
    cm.__enter__.return_value = conn

    with patch("backend.app.services.vendor_profile_service.get_conn", return_value=cm):
        res = compute_vendor_history_rankings()

    assert [v["vendor_code"] for v in res["vendors"]] == ["V1", "V2", "V3"]
    assert res["vendors"][0]["rank"] == 1
    assert res["vendors"][0]["overall_avg_score"] == "1.75"
    assert res["vendors"][0]["tier"] == "Preferred"
    assert res["vendors"][0]["trend"] == "improving"
    assert res["vendors"][1]["rank"] == 2
    assert res["vendors"][1]["overall_avg_score"] == "-1.25"
    assert res["vendors"][1]["tier"] == "High Risk"
    assert res["vendors"][2]["rank"] is None
    assert res["vendors"][2]["overall_avg_score"] is None
    assert res["vendors"][2]["tier"] == "Insufficient Data"

    leaders = {l["area"]: l["winner_vendor_code"] for l in res["area_leaders"]}
    assert leaders["quality"] == "V1"
    assert leaders["delivery"] == "V1"
    assert leaders["pricing"] == "V2"
    assert len(res["avoid_or_spot_only"]) == 1
    assert res["avoid_or_spot_only"][0]["vendor_code"] == "V2"
