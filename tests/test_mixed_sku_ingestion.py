"""Regression tests for mixed-SKU (nullable dimension) extraction and normalization."""

from __future__ import annotations

from decimal import Decimal

from backend.app.models.enums import ValueStatus
from backend.app.services.extraction_service import _format_rfx_line_for_match
from backend.app.services.normalization import (
    NormalizationInput,
    RscAssumptions,
    normalize_unit_price,
)
from backend.app.services.verification import compute_extraction_status, parse_price_decimal


def _assumptions() -> RscAssumptions:
    return RscAssumptions(
        joint_allowance_mm=Decimal("35"),
        trim_mm=Decimal("25"),
        flute_takeup={"B": Decimal("1.35"), "C": Decimal("1.42")},
    )


def _base_input(**overrides) -> NormalizationInput:
    defaults = dict(
        raw_price_str="0,40 EUR",
        parsed_price=Decimal("0.40"),
        raw_currency="EUR",
        raw_unit_basis="per_roll",
        pack_size=None,
        annual_qty=Decimal("1000"),
        fx_usd_inr=Decimal("95.00"),
        fx_date="2026-12-31",
        fx_source="org_default",
        fx_eur_inr=Decimal("100.00"),
        fx_eur_date="2026-12-31",
        fx_eur_source="org_default",
        tax_basis="ex_tax",
        tax_rate_pct=Decimal("18"),
        freight_basis="extra_unknown",
        freight_per_piece_inr=None,
        die_cut_surcharge_per_kg_inr=None,
        is_die_cut=False,
        nominal_weight_kg=None,
        rsc_spec=None,
        rsc_assumptions=_assumptions(),
        is_last_year_ref=False,
        vendor_last_year_price_inr=None,
        line_uom="roll",
    )
    defaults.update(overrides)
    return NormalizationInput(**defaults)


def test_format_rfx_line_for_match_handles_box_and_consumables() -> None:
    box_txt = _format_rfx_line_for_match({
        "line_number": 1,
        "item_code": "TST-BOX-01",
        "description": "5-Ply Carton",
        "ply": 5,
        "flute_type": "BC",
        "length_mm": Decimal("500"),
        "width_mm": Decimal("400"),
        "height_mm": Decimal("350"),
        "dimension_spec": "500 x 400 x 350 mm",
        "thickness_mm": None,
        "gsm_label": "150/120/120/120/150 GSM",
        "print_spec": "1-color print",
        "uom": "piece",
    })
    assert "5-ply BC" in box_txt
    assert "500x400x350mm" in box_txt
    assert "UOM piece" in box_txt

    tape_txt = _format_rfx_line_for_match({
        "line_number": 5,
        "item_code": "TST-TAP-05",
        "description": "Clear Packaging Tape",
        "ply": None,
        "flute_type": "",
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "dimension_spec": "48 mm x 100 m (45 micron)",
        "thickness_mm": Decimal("0.045"),
        "gsm_label": "45 micron film",
        "print_spec": "Clear",
        "uom": "roll",
    })
    assert "None-ply" not in tape_txt
    assert "48 mm x 100 m (45 micron)" in tape_txt
    assert "UOM roll" in tape_txt

    strap_txt = _format_rfx_line_for_match({
        "line_number": 8,
        "item_code": "TST-STR-08",
        "description": "PP Strapping Coil",
        "ply": None,
        "flute_type": "",
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "dimension_spec": "",
        "thickness_mm": Decimal("0.800000"),
        "gsm_label": "Virgin PP",
        "print_spec": "White",
        "uom": "kg",
    })
    assert "0.8mm thickness" in strap_txt
    assert "UOM kg" in strap_txt


def test_verification_accepts_consumable_units_and_comma_decimals() -> None:
    parsed = parse_price_decimal("0,40 EUR")
    assert parsed == Decimal("0.40")

    for unit in ("per_roll", "per_meter", "per_set"):
        ver = compute_extraction_status(
            raw_price_str="0,40 EUR",
            parsed_price=parsed,
            raw_unit_basis=unit,
            pack_size=None,
            verbatim_snippet="TST-TAP-05 | 0,40 EUR | per roll",
            source_text="TST-TAP-05 | 0,40 EUR | per roll",
            is_image_source=False,
            image_pass2_agrees=None,
            spec_deviation_note=None,
            ambiguity_note=None,
            match_status="matched",
        )
        assert ver.checks["unit_plausible"] is True
        assert ver.status == ValueStatus.STATED


def test_normalize_per_roll_and_native_per_kg_without_rsc_spec() -> None:
    roll_out = normalize_unit_price(_base_input(
        raw_price_str="0,40 EUR",
        parsed_price=Decimal("0.40"),
        raw_unit_basis="per_roll",
        line_uom="roll",
        annual_qty=Decimal("500"),
    ))
    assert roll_out.status == ValueStatus.DERIVED
    assert roll_out.base_unit_inr == Decimal("40.00")
    assert roll_out.annual_line_spend_inr == Decimal("20000.00")
    assert roll_out.weight_used_kg is None

    kg_out = normalize_unit_price(_base_input(
        raw_price_str="1,38 EUR",
        parsed_price=Decimal("1.38"),
        raw_unit_basis="per_kg",
        line_uom="kg",
        annual_qty=Decimal("200"),
    ))
    assert kg_out.status == ValueStatus.DERIVED
    assert kg_out.base_unit_inr == Decimal("138.00")
    assert kg_out.annual_line_spend_inr == Decimal("27600.00")
    assert kg_out.weight_used_kg is None


def test_normalize_flags_unit_mismatch_and_missing_box_weight_honestly() -> None:
    mismatch = normalize_unit_price(_base_input(
        raw_unit_basis="per_roll",
        line_uom="piece",
    ))
    assert mismatch.status == ValueStatus.AMBIGUOUS
    assert mismatch.base_unit_inr is None
    assert "unit_mismatch" in mismatch.flags

    no_wt = normalize_unit_price(_base_input(
        raw_price_str="1,38 EUR",
        parsed_price=Decimal("1.38"),
        raw_unit_basis="per_kg",
        line_uom="piece",
        rsc_spec=None,
        nominal_weight_kg=None,
    ))
    assert no_wt.status == ValueStatus.AMBIGUOUS
    assert no_wt.base_unit_inr is None
    assert "weight_unavailable" in no_wt.flags
