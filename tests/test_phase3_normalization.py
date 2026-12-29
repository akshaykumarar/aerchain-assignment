"""Unit tests for the pure Decimal packaging normalization engine (zero floats, zero mocks)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.models.enums import ValueStatus
from backend.app.services.normalization import (
    NormalizationInput,
    RscAssumptions,
    RscBoxSpec,
    compute_rsc_weight_kg,
    normalize_unit_price,
)

ASSUMPTIONS = RscAssumptions(
    joint_allowance_mm=Decimal("35"),
    trim_mm=Decimal("15"),
    flute_takeup={"E": Decimal("1.27"), "B": Decimal("1.36"), "C": Decimal("1.43"), "BC": Decimal("1.40"), "BCE": Decimal("1.45")},
)
BOX_5P = RscBoxSpec(
    length_mm=Decimal("410"), width_mm=Decimal("310"), height_mm=Decimal("285"),
    liner_gsms=(150, 120, 150), flute_gsms=(120, 120), flute_codes=("B", "C"),
)


def _base_input(**overrides) -> NormalizationInput:
    defaults = dict(
        raw_price_str="100.00",
        parsed_price=Decimal("100.00"),
        raw_currency="INR",
        raw_unit_basis="per_piece",
        pack_size=None,
        annual_qty=Decimal("10000"),
        fx_usd_inr=Decimal("86.50"),
        fx_date="2026-10-15",
        fx_source="Reference",
        tax_basis="ex_tax",
        tax_rate_pct=Decimal("12"),
        freight_basis="included",
        freight_per_piece_inr=Decimal("0.00"),
        die_cut_surcharge_per_kg_inr=None,
        is_die_cut=False,
        nominal_weight_kg=Decimal("0.6950"),
        rsc_spec=BOX_5P,
        rsc_assumptions=ASSUMPTIONS,
        is_last_year_ref=False,
        vendor_last_year_price_inr=None,
    )
    defaults.update(overrides)
    return NormalizationInput(**defaults)


def test_per_100_pieces_conversion() -> None:
    out = normalize_unit_price(_base_input(raw_price_str="638.00", parsed_price=Decimal("638.00"), raw_unit_basis="per_100_pieces"))
    assert out.base_unit_inr == Decimal("6.38")
    assert out.landed_ex_tax_inr == Decimal("6.38")
    assert out.status == ValueStatus.DERIVED
    assert any("100" in s.formula for s in out.steps)


def test_usd_fx_conversion_and_freight_unknown() -> None:
    out = normalize_unit_price(_base_input(
        raw_price_str="$0.0657", parsed_price=Decimal("0.0657"),
        raw_currency="USD", raw_unit_basis="per_piece",
        freight_basis="extra_unknown", freight_per_piece_inr=None,
    ))
    assert out.base_unit_inr == Decimal("5.68")  # 0.0657 * 86.50 = 5.68305
    assert out.landed_ex_tax_inr is None
    assert "freight_unknown" in out.flags
    assert "currency_fx" in out.flags
    assert out.status == ValueStatus.DERIVED


def test_bundle_stated_vs_unstated() -> None:
    stated = normalize_unit_price(_base_input(
        raw_price_str="Rs. 179.50", parsed_price=Decimal("179.50"),
        raw_unit_basis="per_bundle", pack_size=Decimal("25"),
        tax_basis="inclusive", tax_rate_pct=Decimal("12"),
        freight_basis="extra_unknown", freight_per_piece_inr=None,
    ))
    # 179.50 / 25 / 1.12 = 6.4107 -> 6.41
    assert stated.base_unit_inr == Decimal("6.41")
    assert stated.status == ValueStatus.DERIVED
    assert "tax_inclusive_backed_out" in stated.flags

    unstated = normalize_unit_price(_base_input(
        raw_price_str="Rs. 159.00", parsed_price=Decimal("159.00"),
        raw_unit_basis="per_bundle", pack_size=None,
        tax_basis="inclusive", tax_rate_pct=Decimal("12"),
    ))
    assert unstated.base_unit_inr is None
    assert unstated.status == ValueStatus.AMBIGUOUS
    assert "unit_ambiguity" in unstated.flags


def test_per_kg_nominal_and_rsc_derived_with_die_cut() -> None:
    nom = normalize_unit_price(_base_input(
        raw_price_str="Rs. 48.50/kg", parsed_price=Decimal("48.50"),
        raw_unit_basis="per_kg", nominal_weight_kg=Decimal("0.6950"),
        freight_basis="extra_flat", freight_per_piece_inr=Decimal("0.85"),
    ))
    assert nom.base_unit_inr == Decimal("33.71")
    assert nom.landed_ex_tax_inr == Decimal("34.56")
    assert nom.weight_source == "nominal"

    rsc_res = compute_rsc_weight_kg(BOX_5P, ASSUMPTIONS)
    assert Decimal("0.65") <= rsc_res.weight_kg <= Decimal("0.72")
    assert rsc_res.sensitivity_low_kg < rsc_res.weight_kg < rsc_res.sensitivity_high_kg

    est = normalize_unit_price(_base_input(
        raw_price_str="Rs. 45.00/kg", parsed_price=Decimal("45.00"),
        raw_unit_basis="per_kg", nominal_weight_kg=None,
        die_cut_surcharge_per_kg_inr=Decimal("3.50"), is_die_cut=True,
    ))
    assert est.weight_source == "rsc_derived"
    assert "weight_estimated_rsc" in est.flags
    assert "die_cut_surcharge_applied" in est.flags
    assert est.sensitivity_low_inr < est.base_unit_inr < est.sensitivity_high_inr


def test_tax_inclusive_without_rate_is_ambiguous() -> None:
    out = normalize_unit_price(_base_input(
        tax_basis="inclusive", tax_rate_pct=None,
    ))
    assert out.base_unit_inr is None
    assert out.status == ValueStatus.AMBIGUOUS
    assert "tax_ambiguity" in out.flags


def test_same_as_last_year_hit_and_miss() -> None:
    hit = normalize_unit_price(_base_input(
        raw_price_str="same as last year", parsed_price=None,
        is_last_year_ref=True, vendor_last_year_price_inr=Decimal("91.50"),
        freight_basis="extra_unknown", freight_per_piece_inr=None,
    ))
    assert hit.base_unit_inr == Decimal("91.50")
    assert hit.status == ValueStatus.ASSUMED
    assert "last_year_reference" in hit.flags

    miss = normalize_unit_price(_base_input(
        raw_price_str="same as last year", parsed_price=None,
        is_last_year_ref=True, vendor_last_year_price_inr=None,
        freight_basis="extra_unknown", freight_per_piece_inr=None,
    ))
    assert miss.base_unit_inr is None
    assert miss.status == ValueStatus.MISSING


def test_sibling_inferred_currency_unit_marked_assumed() -> None:
    out = normalize_unit_price(_base_input(
        raw_price_str="38", parsed_price=Decimal("38"),
        raw_currency="INR", raw_unit_basis="per_kg",
        inferred_currency_from_sibling=True, inferred_unit_from_sibling=True,
    ))
    assert out.base_unit_inr is not None
    assert out.status == ValueStatus.ASSUMED
    assert "currency_inferred_assumed" in out.flags
    assert "unit_inferred_assumed" in out.flags
