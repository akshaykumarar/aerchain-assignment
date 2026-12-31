"""Deterministic recalculation orchestrator populating normalized_values & conversion_records."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.models.enums import ValueStatus
from backend.app.services.normalization import (
    NormalizationInput,
    RscAssumptions,
    RscBoxSpec,
    normalize_unit_price,
)
from backend.app.services.qualification import evaluate_vendor_qualification
from backend.app.services.verification import parse_price_decimal

_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _parse_vendor_header_profile(header_terms: list[dict[str, Any]], default_gst_pct: Decimal) -> dict[str, Any]:
    """Derive generic commercial terms (tax, freight, surcharge, conditional discount) from extracted header rows."""
    profile: dict[str, Any] = {
        "tax_basis": "ex_tax",
        "tax_rate_pct": default_gst_pct,
        "freight_basis": "extra_unknown",
        "freight_per_piece_inr": None,
        "die_cut_surcharge_per_kg_inr": None,
        "conditional_discount": None,
    }
    for ht in header_terms:
        ttype = ht["term_type"]
        raw = (ht["raw_value"] or "").lower()
        struct = ht["structured_jsonb"] or {}

        if ttype == "tax":
            if "inclusive" in raw or "incl" in raw:
                profile["tax_basis"] = "inclusive"
                pct_str = struct.get("percentage_str")
                profile["tax_rate_pct"] = Decimal(str(pct_str)) if pct_str else None
            elif "extra" in raw or "exclude" in raw or "ex-gst" in raw or "ex gst" in raw:
                profile["tax_basis"] = "ex_tax"
                if struct.get("percentage_str"):
                    profile["tax_rate_pct"] = Decimal(str(struct["percentage_str"]))

        elif ttype == "freight":
            if "included" in raw or "for " in raw or "freight free" in raw:
                profile["freight_basis"] = "included"
                profile["freight_per_piece_inr"] = Decimal("0.00")
            elif struct.get("amount_str") and ("per piece" in raw or "/pc" in raw or "flat" in raw):
                profile["freight_basis"] = "extra_flat"
                profile["freight_per_piece_inr"] = Decimal(str(struct["amount_str"]))
            else:
                profile["freight_basis"] = "extra_unknown"
                profile["freight_per_piece_inr"] = None

        elif ttype == "surcharge":
            combined = f"{raw} {str(struct.get('condition_text') or '').lower()}"
            if "die-cut" in combined or "die cut" in combined or "partition" in combined:
                if struct.get("amount_str") and ("/kg" in combined or "per kg" in combined or "/ kg" in combined):
                    profile["die_cut_surcharge_per_kg_inr"] = Decimal(str(struct["amount_str"]))

        elif ttype == "discount":
            if struct.get("percentage_str"):
                profile["conditional_discount"] = {
                    "pct": str(struct["percentage_str"]),
                    "threshold_amount": str(struct["amount_str"]) if struct.get("amount_str") else None,
                    "currency": (struct.get("currency") or "INR").upper(),
                    "condition_text": struct.get("condition_text") or ht["raw_value"],
                    "raw_value": ht["raw_value"],
                }

    return profile


def _match_rate_card_rule(
    line: dict[str, Any],
    rate_rules: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, bool]:
    """Generically match a rate-card or short-email pricing rule to an RFx line item.

    Returns (rule_row, is_catchall_last_year).
    """
    ply = int(line["ply"]) if line.get("ply") is not None else None
    is_printed = bool(line["is_printed"])

    # 1. Exact (ply + print) match first
    for r in rate_rules:
        if ply is not None and r.get("ply_scope") is not None and int(r["ply_scope"]) == ply:
            ps = (r.get("print_scope") or "").lower()
            if ps:
                if is_printed and ("printed" in ps and "unprinted" not in ps):
                    return r, False
                if not is_printed and "unprinted" in ps:
                    return r, False

    # 2. Ply-only match (e.g. "₹42/kg for 5-ply", "38 for 3-ply")
    for r in rate_rules:
        if ply is not None and r.get("ply_scope") is not None and int(r["ply_scope"]) == ply and not (r.get("print_scope") or "").strip():
            return r, False

    # 3. Fallback: ply=None catch-all "same as last year" rule
    for r in rate_rules:
        raw_low = (r.get("raw_price_str") or "").lower()
        if r.get("ply_scope") is None and ("same as last year" in raw_low or "as per last" in raw_low):
            return r, True

    return None, False


def _infer_sibling_currency_unit(rate_rules: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """When one clause in a terse email says '₹42/kg' and sibling says '38', detect the sibling pattern."""
    currs = {r["raw_currency"].upper() for r in rate_rules if r.get("raw_currency")}
    units = {r["raw_unit_basis"] for r in rate_rules if r.get("raw_unit_basis")}
    inferred_curr = next(iter(currs)) if len(currs) == 1 else None
    inferred_unit = next(iter(units)) if len(units) == 1 else None
    return inferred_curr, inferred_unit


def run_recalculation(rfx_id: UUID, *, trigger_reason: str = "phase3_initial") -> dict[str, Any]:
    """Recompute all normalized_values, conversion_records, and vendor qualifications deterministically."""
    # 1. Refresh questionnaire qualification & certificate linkage
    qual_results = evaluate_vendor_qualification(rfx_id)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Serialize recalculations per RFx so parallel extraction workers never race on is_current flags
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"rfx_recalc:{rfx_id}",))
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError(f"RFx {rfx_id} not found")

            fx_rate = Decimal(str(rfx["fx_rate_usd_inr"]))
            fx_date = str(rfx["fx_rate_date"])
            fx_source = str(rfx["fx_rate_source"])
            fx_eur_rate = Decimal(str(rfx.get("fx_rate_eur_inr") or "93.50"))
            fx_eur_date = str(rfx.get("fx_eur_rate_date") or fx_date)
            fx_eur_source = str(rfx.get("fx_eur_rate_source") or fx_source)
            default_gst = Decimal(str(rfx["gst_default_rate_pct"]))
            takeup_raw = rfx["rsc_flute_takeup_jsonb"] or {}
            rsc_assumptions = RscAssumptions(
                joint_allowance_mm=Decimal(str(rfx["rsc_joint_allowance_mm"])),
                trim_mm=Decimal(str(rfx["rsc_trim_mm"])),
                flute_takeup={k: Decimal(str(v)) for k, v in takeup_raw.items()},
            )

            cur.execute(
                "SELECT * FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE ORDER BY line_number",
                (rfx_id,),
            )
            lines = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id
                WHERE rv.rfx_id = %s
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())

            # Historical vendor-specific prices
            cur.execute(
                "SELECT rfx_line_item_id, vendor_id, price_inr_per_piece FROM historical_prices WHERE rfx_id = %s AND vendor_id IS NOT NULL",
                (rfx_id,),
            )
            vendor_ly: dict[tuple[UUID, UUID], Decimal] = {
                (r["rfx_line_item_id"], r["vendor_id"]): Decimal(str(r["price_inr_per_piece"]))
                for r in cur.fetchall()
            }

            # Buyer overrides (active)
            cur.execute(
                "SELECT * FROM buyer_overrides WHERE rfx_id = %s AND is_active = TRUE ORDER BY created_at ASC",
                (rfx_id,),
            )
            overrides = list(cur.fetchall())
            ovr_by_cell: dict[tuple[UUID, UUID, str], dict[str, Any]] = {}
            ovr_by_vendor: dict[tuple[UUID, str], dict[str, Any]] = {}
            ovr_by_line: dict[tuple[UUID, str], dict[str, Any]] = {}
            for ov in overrides:
                if ov["vendor_id"] and ov["rfx_line_item_id"]:
                    ovr_by_cell[(ov["vendor_id"], ov["rfx_line_item_id"], ov["override_type"])] = ov
                elif ov["vendor_id"]:
                    ovr_by_vendor[(ov["vendor_id"], ov["override_type"])] = ov
                elif ov["rfx_line_item_id"]:
                    ovr_by_line[(ov["rfx_line_item_id"], ov["override_type"])] = ov

            # Open recalc run epoch
            cur.execute(
                "INSERT INTO recalc_runs (rfx_id, trigger_reason) VALUES (%s, %s) RETURNING id",
                (rfx_id, trigger_reason),
            )
            recalc_run_id: UUID = cur.fetchone()["id"]

            # Mark prior current rows inactive
            cur.execute("UPDATE normalized_values SET is_current = FALSE WHERE rfx_id = %s AND is_current = TRUE", (rfx_id,))

            total_cells = 0
            status_counts: dict[str, int] = {}

            for v in vendors:
                vid = v["id"]
                cur.execute(
                    "SELECT * FROM extracted_header_terms WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE",
                    (rfx_id, vid),
                )
                header_terms = list(cur.fetchall())
                profile = _parse_vendor_header_profile(header_terms, default_gst)

                # Vendor-level freight assumption override
                v_freight_ovr = ovr_by_vendor.get((vid, "freight_per_piece_inr"))
                if v_freight_ovr and v_freight_ovr["override_value_dec"] is not None:
                    profile["freight_basis"] = "extra_flat"
                    profile["freight_per_piece_inr"] = Decimal(str(v_freight_ovr["override_value_dec"]))
                    profile["freight_overridden_status"] = v_freight_ovr["status_label"]

                cur.execute(
                    """
                    SELECT * FROM extracted_values
                    WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE
                    ORDER BY created_at DESC
                    """,
                    (rfx_id, vid),
                )
                ext_rows = list(cur.fetchall())
                direct_by_line: dict[UUID, dict[str, Any]] = {}
                rate_rules: list[dict[str, Any]] = []
                for er in ext_rows:
                    if er["match_status"] == "rate_card_rule":
                        rate_rules.append(er)
                    elif er["matched_line_item_id"] is not None and er["matched_line_item_id"] not in direct_by_line:
                        direct_by_line[er["matched_line_item_id"]] = er

                sib_curr, sib_unit = _infer_sibling_currency_unit(rate_rules)

                for line in lines:
                    lid = line["id"]
                    gsm_json = line["gsm_spec_jsonb"] or {}
                    has_box_dims = (
                        line.get("length_mm") is not None
                        and line.get("width_mm") is not None
                        and line.get("height_mm") is not None
                    )
                    rsc_spec = (
                        RscBoxSpec(
                            length_mm=Decimal(str(line["length_mm"])),
                            width_mm=Decimal(str(line["width_mm"])),
                            height_mm=Decimal(str(line["height_mm"])),
                            liner_gsms=tuple(int(x) for x in gsm_json.get("liner_gsms", [])),
                            flute_gsms=tuple(int(x) for x in gsm_json.get("flute_gsms", [])),
                            flute_codes=tuple(str(x) for x in gsm_json.get("flute_codes", [])),
                            is_die_cut=bool(line["is_die_cut"]),
                        )
                        if has_box_dims
                        else None
                    )
                    line_uom = str(line.get("uom") or "piece").strip().lower()

                    # Buyer weight override?
                    wt_ovr = ovr_by_line.get((lid, "weight_kg")) or ovr_by_cell.get((vid, lid, "weight_kg"))
                    nom_wt = Decimal(str(wt_ovr["override_value_dec"])) if wt_ovr and wt_ovr["override_value_dec"] is not None else (
                        Decimal(str(line["nominal_weight_kg"])) if line["nominal_weight_kg"] is not None else None
                    )

                    # Buyer direct unit price override?
                    price_ovr = ovr_by_cell.get((vid, lid, "unit_price_inr_pc"))
                    pack_ovr = ovr_by_cell.get((vid, lid, "pack_size"))
                    spec_ovr = ovr_by_cell.get((vid, lid, "spec_accepted"))

                    src_ev = direct_by_line.get(lid)
                    if src_ev is None and rate_rules:
                        src_ev, _is_catchall = _match_rate_card_rule(line, rate_rules)

                    if price_ovr and price_ovr["override_value_dec"] is not None:
                        val = Decimal(str(price_ovr["override_value_dec"])).quantize(Decimal("0.01"))
                        freight_pc = profile["freight_per_piece_inr"] if profile["freight_basis"] in ("included", "extra_flat") else None
                        if profile["freight_basis"] == "included":
                            freight_pc = Decimal("0.00")
                        landed = (val + freight_pc).quantize(Decimal("0.01")) if freight_pc is not None else None
                        status_val = price_ovr["status_label"]
                        cur.execute(
                            """
                            INSERT INTO normalized_values (
                                recalc_run_id, rfx_id, rfx_line_item_id, vendor_id,
                                source_extracted_value_id, source_doc_version_id,
                                base_unit_inr, freight_per_piece_inr, landed_ex_tax_inr,
                                sensitivity_low_inr, sensitivity_high_inr, annual_line_spend_inr,
                                freight_basis, tax_basis, conversion_formula, flags_jsonb, status, is_current
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'ex_tax', %s, %s::jsonb, %s, TRUE)
                            RETURNING id
                            """,
                            (
                                recalc_run_id, rfx_id, lid, vid,
                                src_ev["id"] if src_ev else None,
                                src_ev["document_version_id"] if src_ev else None,
                                val, freight_pc, landed, val, val,
                                (val * Decimal(str(line["annual_qty"]))).quantize(Decimal("0.01")),
                                profile["freight_basis"],
                                f"Buyer override ({status_val}): ₹{val:.2f}/pc",
                                json.dumps(["buyer_override"]),
                                status_val,
                            ),
                        )
                        nv_id = cur.fetchone()["id"]
                        cur.execute(
                            """
                            INSERT INTO conversion_records (normalized_value_id, step_order, step_name, formula, inputs_jsonb, output_value, output_unit, note)
                            VALUES (%s, 1, 'Buyer Override / Confirmation', %s, %s::jsonb, %s, 'INR/pc', 'Logged in immutable Decision Log.')
                            """,
                            (nv_id, f"₹{val:.2f}/pc", json.dumps({"override_status": status_val}), val),
                        )
                        status_counts[status_val] = status_counts.get(status_val, 0) + 1
                        total_cells += 1
                        continue

                    if src_ev is None:
                        cur.execute(
                            """
                            INSERT INTO normalized_values (
                                recalc_run_id, rfx_id, rfx_line_item_id, vendor_id,
                                base_unit_inr, freight_basis, tax_basis, conversion_formula,
                                flags_jsonb, status, is_current
                            )
                            VALUES (%s, %s, %s, %s, NULL, %s, %s, 'Not quoted by vendor', '["missing_line"]'::jsonb, 'missing', TRUE)
                            """,
                            (recalc_run_id, rfx_id, lid, vid, profile["freight_basis"], profile["tax_basis"]),
                        )
                        status_counts["missing"] = status_counts.get("missing", 0) + 1
                        total_cells += 1
                        continue

                    raw_price_str = src_ev["raw_price_str"]
                    is_ly = "same as last year" in (raw_price_str or "").lower() or "as per last" in (raw_price_str or "").lower()
                    parsed_p = Decimal(str(src_ev["parsed_price"])) if src_ev["parsed_price"] is not None else parse_price_decimal(raw_price_str)

                    raw_curr = src_ev["raw_currency"]
                    inferred_curr = False
                    if not raw_curr and not is_ly and sib_curr:
                        raw_curr = sib_curr
                        inferred_curr = True

                    raw_unit = src_ev["raw_unit_basis"]
                    inferred_unit = False
                    if not raw_unit and not is_ly and sib_unit:
                        raw_unit = sib_unit
                        inferred_unit = True

                    pack_size = Decimal(str(pack_ovr["override_value_dec"])) if pack_ovr and pack_ovr["override_value_dec"] is not None else (
                        Decimal(str(src_ev["pack_size"])) if src_ev["pack_size"] is not None else None
                    )

                    # Tax basis: header governs unless the row's own verbatim text explicitly contradicts it
                    ev_snip = ""
                    if src_ev.get("evidence_id"):
                        cur.execute("SELECT verbatim_text FROM evidence WHERE id = %s", (src_ev["evidence_id"],))
                        ev_r = cur.fetchone()
                        ev_snip = (ev_r["verbatim_text"] or "").lower() if ev_r else ""
                    row_tax = (src_ev["tax_basis_raw"] or "").lower()
                    if "incl" in ev_snip or ("incl" in row_tax and profile["tax_basis"] == "inclusive"):
                        tax_basis = "inclusive"
                    elif "ex" in ev_snip or "extra" in ev_snip:
                        tax_basis = "ex_tax"
                    else:
                        tax_basis = profile["tax_basis"]

                    # Distinguish true spec deviations from echoed matching specs/informational remarks
                    spec_dev = src_ev["spec_deviation_note"]
                    if spec_dev:
                        sd_low = spec_dev.lower()
                        deviation_markers = ("alt", "substit", "instead", "in place of", "deviat", "downgrad", "upgrad", "modif", "custom", "differ")
                        has_marker = any(mk in sd_low for mk in deviation_markers)
                        # Check if a GSM pattern like 140/120/... appears and differs from RFx line.gsm_label
                        gsm_match = re.search(r"\d{2,3}(?:/\d{2,3}){2,6}", spec_dev)
                        gsm_differs = bool(gsm_match and gsm_match.group(0) != str(line["gsm_label"]))
                        if not has_marker and not gsm_differs:
                            spec_dev = None
                    if spec_ovr:
                        spec_dev = None

                    # Cell-level freight override takes precedence over vendor profile
                    c_freight_ovr = ovr_by_cell.get((vid, lid, "freight_per_piece_inr"))
                    freight_basis = profile["freight_basis"]
                    freight_pc_in = profile["freight_per_piece_inr"]
                    if c_freight_ovr and c_freight_ovr["override_value_dec"] is not None:
                        freight_basis = "extra_flat"
                        freight_pc_in = Decimal(str(c_freight_ovr["override_value_dec"]))

                    n_in = NormalizationInput(
                        raw_price_str=raw_price_str,
                        parsed_price=parsed_p,
                        raw_currency=raw_curr,
                        raw_unit_basis=raw_unit,
                        pack_size=pack_size,
                        annual_qty=Decimal(str(line["annual_qty"])),
                        fx_usd_inr=fx_rate,
                        fx_date=fx_date,
                        fx_source=fx_source,
                        fx_eur_inr=fx_eur_rate,
                        fx_eur_date=fx_eur_date,
                        fx_eur_source=fx_eur_source,
                        tax_basis=tax_basis,
                        tax_rate_pct=profile["tax_rate_pct"],
                        freight_basis=freight_basis,
                        freight_per_piece_inr=freight_pc_in,
                        die_cut_surcharge_per_kg_inr=profile["die_cut_surcharge_per_kg_inr"],
                        is_die_cut=bool(line["is_die_cut"]),
                        nominal_weight_kg=nom_wt,
                        rsc_spec=rsc_spec,
                        rsc_assumptions=rsc_assumptions,
                        line_uom=line_uom,
                        is_last_year_ref=is_ly,
                        vendor_last_year_price_inr=vendor_ly.get((lid, vid)),
                        spec_deviation_note=spec_dev,
                        inferred_currency_from_sibling=inferred_curr,
                        inferred_unit_from_sibling=inferred_unit,
                        has_dual_reading=src_ev["alt_reading_group_id"] is not None,
                        match_ambiguous=src_ev["match_status"] == "ambiguous",
                    )
                    n_out = normalize_unit_price(n_in)

                    # If buyer supplied a pack-size override or accepted spec deviation, record confirmation
                    out_status = n_out.status.value
                    out_flags = list(n_out.flags)
                    if pack_ovr and out_status != "ambiguous" and out_status != "missing":
                        out_status = pack_ovr["status_label"]
                        out_flags.append("buyer_pack_size_override")
                    if spec_ovr and out_status != "ambiguous" and out_status != "missing":
                        out_status = spec_ovr["status_label"]
                        out_flags.append("buyer_spec_accepted")

                    cur.execute(
                        """
                        INSERT INTO normalized_values (
                            recalc_run_id, rfx_id, rfx_line_item_id, vendor_id,
                            source_extracted_value_id, source_doc_version_id,
                            base_unit_inr, freight_per_piece_inr, landed_ex_tax_inr,
                            sensitivity_low_inr, sensitivity_high_inr, annual_line_spend_inr,
                            freight_basis, tax_basis, weight_used_kg, weight_source,
                            conversion_formula, flags_jsonb, status, is_current
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, TRUE)
                        RETURNING id
                        """,
                        (
                            recalc_run_id, rfx_id, lid, vid,
                            src_ev["id"], src_ev["document_version_id"],
                            n_out.base_unit_inr, n_out.freight_per_piece_inr, n_out.landed_ex_tax_inr,
                            n_out.sensitivity_low_inr, n_out.sensitivity_high_inr, n_out.annual_line_spend_inr,
                            n_out.freight_basis, n_out.tax_basis, n_out.weight_used_kg, n_out.weight_source,
                            n_out.conversion_formula, json.dumps(sorted(set(out_flags))), out_status,
                        ),
                    )
                    nv_id = cur.fetchone()["id"]
                    for step in n_out.steps:
                        cur.execute(
                            """
                            INSERT INTO conversion_records (
                                normalized_value_id, step_order, step_name, formula,
                                inputs_jsonb, output_value, output_unit, note
                            )
                            VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                            """,
                            (
                                nv_id, step.step_order, step.step_name, step.formula,
                                json.dumps(step.inputs), step.output_value, step.output_unit, step.note,
                            ),
                        )

                    status_counts[out_status] = status_counts.get(out_status, 0) + 1
                    total_cells += 1

            summary = {
                "total_cells": total_cells,
                "status_counts": status_counts,
                "qualification": {k: v["qualified"] for k, v in qual_results.items()},
            }
            cur.execute(
                "UPDATE recalc_runs SET completed_at = NOW(), summary_jsonb = %s::jsonb WHERE id = %s",
                (json.dumps(summary), recalc_run_id),
            )

    return {"recalc_run_id": str(recalc_run_id), **summary}
