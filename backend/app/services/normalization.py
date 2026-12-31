"""Pure Decimal packaging normalization engine (zero floats, zero LLM calls, zero DB imports).

Normalizes corrugated packaging quotes to: INR per piece, ex-tax, with freight basis shown.
Every function returns exact values plus step-by-step audit formulas and inputs used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from backend.app.models.enums import ValueStatus

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")
DEFAULT_RSC_SENSITIVITY_PCT = Decimal("0.07")  # ±7% blank-weight derivation uncertainty


def q_money(val: Decimal) -> Decimal:
    """Round monetary output to 2 decimal places using commercial HALF_UP."""
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ConversionStep:
    """One auditable deterministic calculation step."""

    step_order: int
    step_name: str
    formula: str
    inputs: dict[str, str]
    output_value: Decimal | None
    output_unit: str
    note: str = ""


@dataclass(frozen=True)
class RscBoxSpec:
    """Geometric & kraft GSM inputs needed for RSC blank-weight estimation."""

    length_mm: Decimal
    width_mm: Decimal
    height_mm: Decimal
    liner_gsms: tuple[int, ...]
    flute_gsms: tuple[int, ...]
    flute_codes: tuple[str, ...]
    is_die_cut: bool = False


@dataclass(frozen=True)
class RscAssumptions:
    """Editable RFx-level engineering defaults for RSC box weight calculation."""

    joint_allowance_mm: Decimal
    trim_mm: Decimal
    flute_takeup: dict[str, Decimal]
    sensitivity_pct: Decimal = DEFAULT_RSC_SENSITIVITY_PCT


@dataclass(frozen=True)
class WeightResult:
    """Resolved box weight (nominal or derived RSC) with provenance."""

    weight_kg: Decimal
    source: str  # nominal | rsc_derived
    sensitivity_low_kg: Decimal
    sensitivity_high_kg: Decimal
    formula: str
    inputs: dict[str, str]


@dataclass(frozen=True)
class NormalizationInput:
    """All deterministic inputs required to normalize one vendor × line cell."""

    raw_price_str: str
    parsed_price: Decimal | None
    raw_currency: str | None
    raw_unit_basis: str | None
    pack_size: Decimal | None
    annual_qty: Decimal
    fx_usd_inr: Decimal
    fx_date: str
    fx_source: str
    # Tax handling
    tax_basis: str  # ex_tax | inclusive | unknown
    tax_rate_pct: Decimal | None
    # Freight handling
    freight_basis: str  # included | extra_flat | extra_unknown | unknown
    freight_per_piece_inr: Decimal | None
    # Surcharge (e.g. die-cut /kg)
    die_cut_surcharge_per_kg_inr: Decimal | None
    is_die_cut: bool
    # Weight (used for per_kg on piece-based box lines; None for non-box consumables)
    nominal_weight_kg: Decimal | None
    rsc_spec: RscBoxSpec | None
    rsc_assumptions: RscAssumptions
    # History (for "same as last year")
    is_last_year_ref: bool
    vendor_last_year_price_inr: Decimal | None
    # Uncertainty hints carried from extraction
    spec_deviation_note: str | None = None
    inferred_currency_from_sibling: bool = False
    inferred_unit_from_sibling: bool = False
    has_dual_reading: bool = False
    match_ambiguous: bool = False
    # Optional EUR reference rate (defaults cleanly for callers passing USD only)
    fx_eur_inr: Decimal | None = None
    fx_eur_date: str = ""
    fx_eur_source: str = ""
    # RFx line native UOM (e.g. piece, kg, roll, meter, set)
    line_uom: str = "piece"


@dataclass
class NormalizationOutput:
    """Auditable normalized result for one vendor × line cell."""

    base_unit_inr: Decimal | None
    freight_per_piece_inr: Decimal | None
    landed_ex_tax_inr: Decimal | None
    sensitivity_low_inr: Decimal | None
    sensitivity_high_inr: Decimal | None
    annual_line_spend_inr: Decimal | None
    freight_basis: str
    tax_basis: str
    weight_used_kg: Decimal | None
    weight_source: str | None
    conversion_formula: str
    steps: list[ConversionStep] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    status: ValueStatus = ValueStatus.STATED


def compute_rsc_weight_kg(spec: RscBoxSpec, assumptions: RscAssumptions) -> WeightResult:
    """Estimate RSC corrugated box weight in kg using pure Decimal arithmetic.

    Formula:
      blank_length = 2 * (L + W) + joint_allowance
      blank_width  = W + H + trim
      area_m2      = (blank_length * blank_width) / 1,000,000
      gsm_eff      = sum(liner_gsms) + sum(flute_gsm * take_up_factor)
      weight_kg    = (area_m2 * gsm_eff) / 1,000
    """
    blank_len = Decimal("2") * (spec.length_mm + spec.width_mm) + assumptions.joint_allowance_mm
    blank_wid = (spec.width_mm + spec.height_mm) + assumptions.trim_mm
    area_m2 = (blank_len * blank_wid) / Decimal("1000000")
    liner_total = Decimal(sum(spec.liner_gsms))
    flute_total = Decimal("0")
    for gsm, code in zip(spec.flute_gsms, spec.flute_codes):
        factor = assumptions.flute_takeup.get(code)
        if factor is None:
            factor = Decimal("1.40")
        flute_total += Decimal(gsm) * factor
    gsm_eff = liner_total + flute_total
    wt = ((area_m2 * gsm_eff) / Decimal("1000")).quantize(Q4, rounding=ROUND_HALF_UP)
    lo = (wt * (Decimal("1") - assumptions.sensitivity_pct)).quantize(Q4, rounding=ROUND_HALF_UP)
    hi = (wt * (Decimal("1") + assumptions.sensitivity_pct)).quantize(Q4, rounding=ROUND_HALF_UP)
    formula = (
        f"((2*({spec.length_mm}+{spec.width_mm})+{assumptions.joint_allowance_mm}) * "
        f"({spec.width_mm}+{spec.height_mm}+{assumptions.trim_mm}) / 1e6) * {gsm_eff:.2f} / 1000 = {wt:.4f} kg"
    )
    return WeightResult(
        weight_kg=wt,
        source="rsc_derived",
        sensitivity_low_kg=lo,
        sensitivity_high_kg=hi,
        formula=formula,
        inputs={
            "length_mm": str(spec.length_mm),
            "width_mm": str(spec.width_mm),
            "height_mm": str(spec.height_mm),
            "joint_allowance_mm": str(assumptions.joint_allowance_mm),
            "trim_mm": str(assumptions.trim_mm),
            "liner_gsm_sum": str(liner_total),
            "flute_gsm_weighted": str(flute_total.quantize(Q2, rounding=ROUND_HALF_UP)),
            "area_m2": str(area_m2.quantize(Q4, rounding=ROUND_HALF_UP)),
            "sensitivity_pct": str(assumptions.sensitivity_pct * Decimal("100")) + "%",
        },
    )


def resolve_box_weight(
    nominal_weight_kg: Decimal | None,
    rsc_spec: RscBoxSpec,
    rsc_assumptions: RscAssumptions,
) -> WeightResult:
    """Use stated RFx nominal weight if present; otherwise derive RSC blank weight."""
    if nominal_weight_kg is not None and nominal_weight_kg > 0:
        wt = nominal_weight_kg.quantize(Q4, rounding=ROUND_HALF_UP)
        return WeightResult(
            weight_kg=wt,
            source="nominal",
            sensitivity_low_kg=wt,
            sensitivity_high_kg=wt,
            formula=f"RFx nominal weight = {wt:.4f} kg/pc",
            inputs={"nominal_weight_kg": str(wt)},
        )
    return compute_rsc_weight_kg(rsc_spec, rsc_assumptions)


def normalize_unit_price(inp: NormalizationInput) -> NormalizationOutput:
    """Normalize a single vendor × RFx line quote into INR/piece ex-tax with full audit trail."""
    steps: list[ConversionStep] = []
    flags: list[str] = []
    order = 1

    # Case 1: "Same as last year" reference
    if inp.is_last_year_ref:
        if inp.vendor_last_year_price_inr is None:
            steps.append(ConversionStep(
                step_order=1,
                step_name="Historical Price Lookup",
                formula="Lookup last-year price for (line, vendor) -> NOT FOUND",
                inputs={"raw_reference": inp.raw_price_str},
                output_value=None,
                output_unit="INR/pc",
                note="No matching last-year vendor price exists. Never averaged or filled with zero.",
            ))
            return NormalizationOutput(
                base_unit_inr=None,
                freight_per_piece_inr=None,
                landed_ex_tax_inr=None,
                sensitivity_low_inr=None,
                sensitivity_high_inr=None,
                annual_line_spend_inr=None,
                freight_basis=inp.freight_basis,
                tax_basis="ex_tax",
                weight_used_kg=None,
                weight_source=None,
                conversion_formula="Missing — no last-year price history for this vendor & SKU",
                steps=steps,
                flags=["last_year_reference_missing", "missing_line", *( ["freight_unknown"] if inp.freight_basis == "extra_unknown" else [] )],
                status=ValueStatus.MISSING,
            )
        ly = q_money(inp.vendor_last_year_price_inr)
        steps.append(ConversionStep(
            step_order=1,
            step_name="Historical Price Lookup",
            formula=f"Last-year vendor PO rate = INR {ly:.2f}/pc",
            inputs={"raw_reference": inp.raw_price_str, "last_year_inr_pc": str(ly)},
            output_value=ly,
            output_unit="INR/pc",
            note="Resolved from FY2025-26 last-year price file. Marked Assumed.",
        ))
        freight_pc = inp.freight_per_piece_inr if inp.freight_basis in ("included", "extra_flat") else None
        if inp.freight_basis == "included":
            freight_pc = Decimal("0.00")
        landed = q_money(ly + freight_pc) if freight_pc is not None else None
        if inp.freight_basis == "extra_unknown":
            flags.append("freight_unknown")
        flags.append("last_year_reference")
        return NormalizationOutput(
            base_unit_inr=ly,
            freight_per_piece_inr=freight_pc,
            landed_ex_tax_inr=landed,
            sensitivity_low_inr=ly,
            sensitivity_high_inr=ly,
            annual_line_spend_inr=q_money(ly * inp.annual_qty),
            freight_basis=inp.freight_basis,
            tax_basis="ex_tax",
            weight_used_kg=None,
            weight_source=None,
            conversion_formula=f"FY25-26 last-year vendor rate = ₹{ly:.2f}/pc",
            steps=steps,
            flags=sorted(set(flags)),
            status=ValueStatus.ASSUMED,
        )

    # Case 2: Unparseable / missing numeric price
    if inp.parsed_price is None or inp.parsed_price <= 0:
        return NormalizationOutput(
            base_unit_inr=None,
            freight_per_piece_inr=None,
            landed_ex_tax_inr=None,
            sensitivity_low_inr=None,
            sensitivity_high_inr=None,
            annual_line_spend_inr=None,
            freight_basis=inp.freight_basis,
            tax_basis=inp.tax_basis,
            weight_used_kg=None,
            weight_source=None,
            conversion_formula="Missing — no numeric price quoted",
            steps=steps,
            flags=["missing_line"],
            status=ValueStatus.MISSING,
        )

    curr = (inp.raw_currency or "INR").upper()
    if inp.inferred_currency_from_sibling:
        flags.append("currency_inferred_assumed")
    if inp.inferred_unit_from_sibling:
        flags.append("unit_inferred_assumed")

    price_work = inp.parsed_price
    derived = False
    assumed = inp.inferred_currency_from_sibling or inp.inferred_unit_from_sibling
    ambiguous = inp.has_dual_reading or inp.match_ambiguous

    if inp.has_dual_reading:
        flags.append("dual_reading")
    if inp.match_ambiguous:
        flags.append("line_match_ambiguous")
    if inp.spec_deviation_note:
        flags.append("ambiguous_spec")
        ambiguous = True

    steps.append(ConversionStep(
        step_order=order,
        step_name="Quoted Value",
        formula=f"{curr} {price_work} ({inp.raw_unit_basis or 'unit unclear'})",
        inputs={"raw_price_str": inp.raw_price_str, "currency": curr, "unit": str(inp.raw_unit_basis)},
        output_value=price_work,
        output_unit=f"{curr}/{inp.raw_unit_basis or 'unknown'}",
        note="Currency/unit inferred from sibling clause in same email." if assumed else "Verbatim extracted quote.",
    ))
    order += 1

    # Step: Currency conversion (USD / EUR -> INR)
    if curr == "USD":
        prev = price_work
        price_work = price_work * inp.fx_usd_inr
        derived = True
        flags.append("currency_fx")
        steps.append(ConversionStep(
            step_order=order,
            step_name="FX Conversion (USD → INR)",
            formula=f"${prev} × ₹{inp.fx_usd_inr}/USD = ₹{price_work:.4f}",
            inputs={
                "usd_value": str(prev),
                "fx_usd_inr": str(inp.fx_usd_inr),
                "fx_date": inp.fx_date,
                "fx_source": inp.fx_source,
            },
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit=f"INR/{inp.raw_unit_basis or 'unknown'}",
            note=f"Locked reference rate ({inp.fx_date}). Editable by buyer.",
        ))
        order += 1
    elif curr == "EUR" and inp.fx_eur_inr is not None and inp.fx_eur_inr > 0:
        prev = price_work
        price_work = price_work * inp.fx_eur_inr
        derived = True
        flags.append("currency_fx")
        steps.append(ConversionStep(
            step_order=order,
            step_name="FX Conversion (EUR → INR)",
            formula=f"€{prev} × ₹{inp.fx_eur_inr}/EUR = ₹{price_work:.4f}",
            inputs={
                "eur_value": str(prev),
                "fx_eur_inr": str(inp.fx_eur_inr),
                "fx_date": inp.fx_eur_date or inp.fx_date,
                "fx_source": inp.fx_eur_source or inp.fx_source,
            },
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit=f"INR/{inp.raw_unit_basis or 'unknown'}",
            note=f"Locked EUR reference rate ({inp.fx_eur_date or inp.fx_date}). Editable by buyer.",
        ))
        order += 1
    elif curr != "INR":
        flags.append("unsupported_currency")
        return NormalizationOutput(
            base_unit_inr=None,
            freight_per_piece_inr=None,
            landed_ex_tax_inr=None,
            sensitivity_low_inr=None,
            sensitivity_high_inr=None,
            annual_line_spend_inr=None,
            freight_basis=inp.freight_basis,
            tax_basis=inp.tax_basis,
            weight_used_kg=None,
            weight_source=None,
            conversion_formula=f"Ambiguous — unsupported currency {curr} (no FX rate configured)",
            steps=steps,
            flags=sorted(set(flags)),
            status=ValueStatus.AMBIGUOUS,
        )

    # Step: Unit normalization -> INR/piece
    weight_used: Decimal | None = None
    weight_source: str | None = None
    sens_low: Decimal | None = None
    sens_high: Decimal | None = None
    unit = inp.raw_unit_basis
    line_uom = (inp.line_uom or "piece").strip().lower()

    if unit == "per_piece":
        pass
    elif unit in ("per_roll", "per_meter", "per_set"):
        expected_uom = unit.removeprefix("per_")
        if line_uom != expected_uom:
            flags.append("unit_mismatch")
            return NormalizationOutput(
                base_unit_inr=None,
                freight_per_piece_inr=None,
                landed_ex_tax_inr=None,
                sensitivity_low_inr=None,
                sensitivity_high_inr=None,
                annual_line_spend_inr=None,
                freight_basis=inp.freight_basis,
                tax_basis=inp.tax_basis,
                weight_used_kg=None,
                weight_source=None,
                conversion_formula=f"Ambiguous — quoted {unit} against RFx UOM '{line_uom}'",
                steps=steps,
                flags=sorted(set(flags)),
                status=ValueStatus.AMBIGUOUS,
            )
    elif unit == "per_100_pieces":
        prev = price_work
        price_work = price_work / Decimal("100")
        derived = True
        steps.append(ConversionStep(
            step_order=order,
            step_name="Unit Conversion (per 100 pcs → per pc)",
            formula=f"₹{prev:.4f} ÷ 100 = ₹{price_work:.4f}/pc",
            inputs={"rate_per_100": str(prev), "divisor": "100"},
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit="INR/pc",
        ))
        order += 1
    elif unit == "per_1000_pieces":
        prev = price_work
        price_work = price_work / Decimal("1000")
        derived = True
        steps.append(ConversionStep(
            step_order=order,
            step_name="Unit Conversion (per 1000 pcs → per pc)",
            formula=f"₹{prev:.4f} ÷ 1000 = ₹{price_work:.4f}/pc",
            inputs={"rate_per_1000": str(prev), "divisor": "1000"},
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit="INR/pc",
        ))
        order += 1
    elif unit in ("per_bundle", "per_box", "per_pack"):
        if inp.pack_size is None or inp.pack_size <= 0:
            flags.append("unit_ambiguity")
            steps.append(ConversionStep(
                step_order=order,
                step_name="Unit Conversion (Pack Size Missing)",
                formula=f"Quoted {unit} without pieces-per-pack stated",
                inputs={"unit": unit, "pack_size": "MISSING"},
                output_value=None,
                output_unit="INR/pc",
                note="Cannot divide without buyer-confirmed pack size.",
            ))
            return NormalizationOutput(
                base_unit_inr=None,
                freight_per_piece_inr=None,
                landed_ex_tax_inr=None,
                sensitivity_low_inr=None,
                sensitivity_high_inr=None,
                annual_line_spend_inr=None,
                freight_basis=inp.freight_basis,
                tax_basis=inp.tax_basis,
                weight_used_kg=None,
                weight_source=None,
                conversion_formula=f"Ambiguous — quoted {unit}, pieces per pack not stated",
                steps=steps,
                flags=sorted(set(flags)),
                status=ValueStatus.AMBIGUOUS,
            )
        prev = price_work
        price_work = price_work / inp.pack_size
        derived = True
        flags.append("bundle_unit_stated")
        steps.append(ConversionStep(
            step_order=order,
            step_name=f"Unit Conversion ({unit} → per pc)",
            formula=f"₹{prev:.4f} ÷ {inp.pack_size} pcs = ₹{price_work:.4f}/pc",
            inputs={"rate_per_pack": str(prev), "pack_size": str(inp.pack_size)},
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit="INR/pc",
        ))
        order += 1
    elif unit == "per_kg":
        if line_uom == "kg":
            pass
        elif inp.nominal_weight_kg is None and inp.rsc_spec is None:
            flags.append("weight_unavailable")
            steps.append(ConversionStep(
                step_order=order,
                step_name="Box Weight Resolution (Unavailable)",
                formula=f"Quoted per_kg against RFx UOM '{line_uom}' with no nominal weight or box dimensions",
                inputs={"unit": unit, "line_uom": line_uom},
                output_value=None,
                output_unit=f"INR/{line_uom}",
                note="Cannot convert per-kg quote without nominal weight or L×W×H dimensions.",
            ))
            return NormalizationOutput(
                base_unit_inr=None,
                freight_per_piece_inr=None,
                landed_ex_tax_inr=None,
                sensitivity_low_inr=None,
                sensitivity_high_inr=None,
                annual_line_spend_inr=None,
                freight_basis=inp.freight_basis,
                tax_basis=inp.tax_basis,
                weight_used_kg=None,
                weight_source=None,
                conversion_formula=f"Ambiguous — quoted per_kg without weight or box dimensions (RFx UOM: {line_uom})",
                steps=steps,
                flags=sorted(set(flags)),
                status=ValueStatus.AMBIGUOUS,
            )
        else:
            wt_res = resolve_box_weight(inp.nominal_weight_kg, inp.rsc_spec, inp.rsc_assumptions)  # type: ignore[arg-type]
            weight_used = wt_res.weight_kg
            weight_source = wt_res.source
            derived = True
            flags.append("rate_per_kg_derived")
            if wt_res.source == "rsc_derived":
                flags.append("weight_estimated_rsc")
            steps.append(ConversionStep(
                step_order=order,
                step_name="Box Weight Resolution" + (" (RFx Nominal)" if wt_res.source == "nominal" else " (RSC Estimated)"),
                formula=wt_res.formula,
                inputs=wt_res.inputs,
                output_value=wt_res.weight_kg,
                output_unit="kg/pc",
                note=(
                    f"Estimated ±{int(inp.rsc_assumptions.sensitivity_pct * 100)}% range: "
                    f"{wt_res.sensitivity_low_kg:.4f}–{wt_res.sensitivity_high_kg:.4f} kg/pc."
                    if wt_res.source == "rsc_derived"
                    else "Using RFx-stated nominal carton weight."
                ),
            ))
            order += 1

            rate_per_kg = price_work
            if inp.is_die_cut and inp.die_cut_surcharge_per_kg_inr:
                rate_per_kg = rate_per_kg + inp.die_cut_surcharge_per_kg_inr
                flags.append("die_cut_surcharge_applied")
                steps.append(ConversionStep(
                    step_order=order,
                    step_name="Die-Cut / Partition Surcharge",
                    formula=f"₹{price_work:.2f}/kg + ₹{inp.die_cut_surcharge_per_kg_inr:.2f}/kg = ₹{rate_per_kg:.2f}/kg",
                    inputs={"base_rate_kg": str(price_work), "surcharge_kg": str(inp.die_cut_surcharge_per_kg_inr)},
                    output_value=rate_per_kg.quantize(Q6, rounding=ROUND_HALF_UP),
                    output_unit="INR/kg",
                ))
                order += 1

            price_work = rate_per_kg * wt_res.weight_kg
            sens_low = rate_per_kg * wt_res.sensitivity_low_kg
            sens_high = rate_per_kg * wt_res.sensitivity_high_kg
            steps.append(ConversionStep(
                step_order=order,
                step_name="Weight Multiplication (per kg → per pc)",
                formula=f"₹{rate_per_kg:.2f}/kg × {wt_res.weight_kg:.4f} kg = ₹{price_work:.4f}/pc",
                inputs={"rate_per_kg": str(rate_per_kg), "weight_kg": str(wt_res.weight_kg)},
                output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
                output_unit="INR/pc",
            ))
            order += 1
    else:
        flags.append("unit_unclear")
        return NormalizationOutput(
            base_unit_inr=None,
            freight_per_piece_inr=None,
            landed_ex_tax_inr=None,
            sensitivity_low_inr=None,
            sensitivity_high_inr=None,
            annual_line_spend_inr=None,
            freight_basis=inp.freight_basis,
            tax_basis=inp.tax_basis,
            weight_used_kg=None,
            weight_source=None,
            conversion_formula=f"Ambiguous — unclear unit basis ({unit!r})",
            steps=steps,
            flags=sorted(set(flags)),
            status=ValueStatus.AMBIGUOUS,
        )

    # Step: Tax back-out (inclusive GST -> ex-tax)
    tax_basis_out = inp.tax_basis
    if inp.tax_basis == "inclusive":
        if inp.tax_rate_pct is None or inp.tax_rate_pct <= 0:
            flags.append("tax_ambiguity")
            return NormalizationOutput(
                base_unit_inr=None,
                freight_per_piece_inr=None,
                landed_ex_tax_inr=None,
                sensitivity_low_inr=None,
                sensitivity_high_inr=None,
                annual_line_spend_inr=None,
                freight_basis=inp.freight_basis,
                tax_basis="inclusive_rate_unknown",
                weight_used_kg=weight_used,
                weight_source=weight_source,
                conversion_formula="Ambiguous — tax-inclusive quote without stated tax rate",
                steps=steps,
                flags=sorted(set(flags)),
                status=ValueStatus.AMBIGUOUS,
            )
        divisor = Decimal("1") + (inp.tax_rate_pct / Decimal("100"))
        prev = price_work
        price_work = price_work / divisor
        if sens_low is not None and sens_high is not None:
            sens_low = sens_low / divisor
            sens_high = sens_high / divisor
        derived = True
        tax_basis_out = "backed_out"
        flags.append("tax_inclusive_backed_out")
        steps.append(ConversionStep(
            step_order=order,
            step_name=f"GST Back-Out ({inp.tax_rate_pct}% incl. → ex-tax)",
            formula=f"₹{prev:.4f} ÷ {divisor:.4f} = ₹{price_work:.4f}/pc (ex-GST)",
            inputs={"tax_inclusive_price": str(prev.quantize(Q4, rounding=ROUND_HALF_UP)), "gst_rate_pct": str(inp.tax_rate_pct)},
            output_value=price_work.quantize(Q6, rounding=ROUND_HALF_UP),
            output_unit="INR/pc (ex-tax)",
        ))
        order += 1

    # Step: Freight basis
    freight_pc: Decimal | None = None
    if inp.freight_basis == "included":
        freight_pc = Decimal("0.00")
    elif inp.freight_basis == "extra_flat" and inp.freight_per_piece_inr is not None:
        freight_pc = q_money(inp.freight_per_piece_inr)
    else:
        flags.append("freight_unknown")

    base_out = q_money(price_work)
    landed_out = q_money(base_out + freight_pc) if freight_pc is not None else None
    lo_out = q_money(sens_low) if sens_low is not None else base_out
    hi_out = q_money(sens_high) if sens_high is not None else base_out
    annual_spend = q_money(base_out * inp.annual_qty)

    # Canonical status precedence: ambiguous > assumed > derived > stated
    if ambiguous:
        final_status = ValueStatus.AMBIGUOUS
    elif assumed:
        final_status = ValueStatus.ASSUMED
    elif derived:
        final_status = ValueStatus.DERIVED
    else:
        final_status = ValueStatus.STATED

    summary_formula = " → ".join(s.formula.split(" = ")[-1] if " = " in s.formula else s.formula for s in steps)
    return NormalizationOutput(
        base_unit_inr=base_out,
        freight_per_piece_inr=freight_pc,
        landed_ex_tax_inr=landed_out,
        sensitivity_low_inr=lo_out,
        sensitivity_high_inr=hi_out,
        annual_line_spend_inr=annual_spend,
        freight_basis=inp.freight_basis,
        tax_basis=tax_basis_out,
        weight_used_kg=weight_used,
        weight_source=weight_source,
        conversion_formula=summary_formula[:400],
        steps=steps,
        flags=sorted(set(flags)),
        status=final_status,
    )
