"""Deterministic coverage tests for the 20 real-world procurement edge cases."""

from __future__ import annotations

from decimal import Decimal

from backend.app.services.edge_case_detectors import (
    PriceTier,
    detect_substitution_language,
    detect_unit_vocabulary_drift,
    parse_lead_time_range,
    parse_locale_decimal,
    select_price_tier,
)


def test_case_6_mixed_unit_vocabulary_detected() -> None:
    rows = [
        {"matched_line_number": 1, "raw_unit_basis": "per_box"},
        {"matched_line_number": 2, "raw_unit_basis": "per_100_pieces"},
        {"matched_line_number": 3, "raw_unit_basis": "per_pallet"},
    ]
    res = detect_unit_vocabulary_drift(rows)
    assert res["has_drift"] is True
    assert res["flag"] == "mixed_unit_vocabulary"
    assert len(res["distinct_units"]) == 3


def test_case_7_tiered_pricing_selection() -> None:
    tiers = [
        PriceTier(Decimal("1"), Decimal("4999"), Decimal("1.45"), "Standard"),
        PriceTier(Decimal("5000"), None, Decimal("1.20"), "Bulk 5k+"),
    ]
    bulk = select_price_tier(tiers, Decimal("6000"))
    assert bulk["status"] == "derived"
    assert bulk["selected_price"] == "1.20"

    small = select_price_tier(tiers, Decimal("2500"))
    assert small["status"] == "derived"
    assert small["selected_price"] == "1.45"


def test_case_8_ambiguous_lead_time_range() -> None:
    r = parse_lead_time_range("4–6 weeks subject to capacity")
    assert r["min_days"] == 28
    assert r["max_days"] == 42
    assert r["status"] == "ambiguous"
    assert "conditional_capacity" in r["flags"]

    exact = parse_lead_time_range("10 days")
    assert exact["min_days"] == 10
    assert exact["max_days"] == 10
    assert exact["status"] == "stated"

    missing = parse_lead_time_range("")
    assert missing["status"] == "missing"


def test_case_16_substitute_product_flagged() -> None:
    s = detect_substitution_language("We don't make that exact grade; here is our closest equivalent at €4.20")
    assert s["is_substitute"] is True
    assert s["flag"] == "proposed_substitute"
    assert s["status"] == "ambiguous"


def test_case_19_locale_decimal_parsing() -> None:
    eu1 = parse_locale_decimal("€1.234,56")
    assert eu1["value"] == Decimal("1234.56")
    assert eu1["locale_format"] == "european_dot_thousands_comma_dec"
    assert eu1["is_ambiguous"] is False

    eu2 = parse_locale_decimal("EUR 42,50 / kg")
    assert eu2["value"] == Decimal("42.50")
    assert eu2["locale_format"] == "european_comma_decimal"

    std = parse_locale_decimal("$1,234.56")
    assert std["value"] == Decimal("1234.56")
    assert std["is_ambiguous"] is False

    amb = parse_locale_decimal("€1,234")
    assert amb["value"] == Decimal("1234")
    assert amb["is_ambiguous"] is True
