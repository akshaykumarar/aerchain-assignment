"""Write data/ground_truth/*.json strictly for scripts/eval.py (never imported by app code)."""

from __future__ import annotations

import json
from pathlib import Path

from data.generators.spec import (
    LINES,
    QUESTIONS,
    REFERENCE_FX_DATE,
    REFERENCE_FX_USD_INR,
    RSC_JOINT_ALLOWANCE_MM,
    RSC_TRIM_MM,
    FLUTE_TAKEUP_FACTORS,
    VENDORS,
    compute_vendor_quotes,
)


def generate_ground_truth(gt_dir: Path) -> None:
    """Emit expected extraction, flags, qualification, and adversarial ground-truth JSON."""
    gt_dir.mkdir(parents=True, exist_ok=True)
    quotes = compute_vendor_quotes()

    # 1. Per-vendor expected extractions
    for vc, v in VENDORS.items():
        lines_out = []
        for l in LINES:
            q = quotes[vc][l.line_number]
            lines_out.append({
                "line_number": l.line_number,
                "item_code": l.item_code,
                "missing": bool(q.get("missing", False)),
                "raw_price_str": q.get("raw_price_str"),
                "raw_currency": q.get("raw_currency"),
                "raw_unit_basis": q.get("raw_unit_basis"),
                "pack_size": q.get("pack_size"),
                "tax_basis": q.get("tax_basis"),
                "freight_basis": q.get("freight_basis"),
                "freight_per_piece_inr": q.get("freight_per_piece_inr"),
                "weight_used_kg": q.get("weight_used_kg"),
                "weight_source": q.get("weight_source"),
                "expected_base_inr_pc": q.get("expected_base_inr_pc"),
                "expected_landed_inr_pc": q.get("expected_landed_inr_pc"),
                "expected_discounted_inr_pc": q.get("expected_discounted_inr_pc"),
                "expected_status": q.get("expected_status"),
                "expected_flags": q.get("expected_flags", []),
                "spec_note": q.get("spec_note"),
            })

        header_terms = {
            "payment_terms": v.payment_terms,
            "freight_basis": v.freight_basis,
            "tax_basis": v.tax_basis,
            "lead_time_days": v.lead_time_days,
            "validity_days": v.validity_days,
        }
        if vc == "B":
            header_terms["conditional_discount"] = {
                "pct": "4.5",
                "condition_type": "min_award_value_usd",
                "threshold": "380000",
                "note": "Vanishes in split award below USD 380,000",
            }
        if vc == "D":
            header_terms["die_cut_surcharge_inr_per_kg"] = "3.50"
            header_terms["flat_freight_inr_per_piece"] = "0.85"

        payload = {
            "vendor_code": vc,
            "vendor_name": v.name,
            "format_type": v.format_type,
            "reference_assumptions": {
                "fx_usd_inr": str(REFERENCE_FX_USD_INR),
                "fx_date": REFERENCE_FX_DATE,
                "rsc_joint_allowance_mm": str(RSC_JOINT_ALLOWANCE_MM),
                "rsc_trim_mm": str(RSC_TRIM_MM),
                "flute_takeup_factors": {k: str(val) for k, val in FLUTE_TAKEUP_FACTORS.items()},
            },
            "header_terms": header_terms,
            "lines": lines_out,
        }
        (gt_dir / f"vendor_{vc.lower()}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # 2. Qualification gate expected outcomes
    qual_payload = {
        "mandatory_questions": [q.q_num for q in QUESTIONS if q.is_mandatory],
        "attachment_required_questions": {q.q_num: q.required_cert_type for q in QUESTIONS if q.requires_attachment},
        "evaluation_date": "2026-10-25",
        "vendors": {
            "A": {
                "expected_qualified": True,
                "iso_9001": "valid",
                "ect_test": "valid",
                "fsc": "not_claimed",
                "unanswered_questions": [],
                "reasons": ["All mandatory Q1–Q4 met with valid ISO 9001 (2028-03-31) and NABL ECT report (2027-08-13)."],
            },
            "B": {
                "expected_qualified": False,
                "iso_9001": "expired",
                "ect_test": "missing_doc",
                "fsc": "not_claimed",
                "unanswered_questions": [],
                "reasons": [
                    "Q1 mandatory fail: ISO 9001 certificate expired 2025-11-30.",
                    "Q3 mandatory fail: ECT report promised in response ('attached herewith') but absent.",
                ],
            },
            "C": {
                "expected_qualified": True,
                "iso_9001": "valid",
                "ect_test": "valid",
                "fsc": "expired_optional",
                "unanswered_questions": [],
                "reasons": [
                    "All mandatory Q1–Q4 met with valid ISO 9001 (2027-09-14) and NABL ECT report (2027-06-19).",
                    "Info warning: optional Q7 FSC certificate expired 2026-01-15.",
                ],
            },
            "D": {
                "expected_qualified": True,
                "iso_9001": "valid",
                "ect_test": "valid",
                "fsc": "not_claimed",
                "unanswered_questions": [],
                "reasons": ["All mandatory Q1–Q4 met with valid ISO 9001 (2028-06-30) and NABL ECT report (2027-09-04)."],
            },
            "E": {
                "expected_qualified": False,
                "iso_9001": "valid",
                "ect_test": "missing_doc",
                "fsc": "not_claimed",
                "unanswered_questions": [6, 9, 10],
                "reasons": [
                    "Q3 mandatory fail: ECT report promised 'next week', not attached.",
                    "Optional Q6, Q9, Q10 unanswered.",
                ],
            },
        },
    }
    (gt_dir / "expected_qualification.json").write_text(json.dumps(qual_payload, indent=2), encoding="utf-8")

    # 3. Expected system-level flags / issues
    flags_payload = {
        "expected_issues": [
            {"vendor_code": "A", "line_number": None, "issue_type": "hidden_row_detected", "note": "Sheet 2 has 1 hidden obsolete draft row (must not be quoted or double-counted)."},
            {"vendor_code": "B", "line_number": None, "issue_type": "currency_fx", "note": "Quoted in USD; uses locked editable FX rate."},
            {"vendor_code": "B", "line_number": None, "issue_type": "conditional_discount", "note": "4.5% volume rebate only if single PO > USD 380,000."},
            {"vendor_code": "B", "line_number": None, "issue_type": "freight_unknown", "note": "Ex-Works Ahmedabad; freight extra with no figure."},
            {"vendor_code": "B", "line_number": None, "issue_type": "expired_certificate", "note": "ISO 9001 expired 2025-11-30."},
            {"vendor_code": "B", "line_number": None, "issue_type": "missing_certificate", "note": "Q3 ECT report promised but absent."},
            {"vendor_code": "C", "line_number": 14, "issue_type": "missing_line", "note": "Omitted by Vendor C (27/30 lines quoted)."},
            {"vendor_code": "C", "line_number": 22, "issue_type": "missing_line", "note": "Omitted by Vendor C."},
            {"vendor_code": "C", "line_number": 29, "issue_type": "missing_line", "note": "Omitted by Vendor C."},
            {"vendor_code": "C", "line_number": 6, "issue_type": "unit_ambiguity", "note": "Quoted 'per bundle' with unstated pieces per bundle."},
            {"vendor_code": "C", "line_number": 17, "issue_type": "unit_ambiguity", "note": "Quoted 'per bundle' with unstated pieces per bundle."},
            {"vendor_code": "C", "line_number": 18, "issue_type": "ambiguous_spec", "note": "140/120/120/120/140 GSM substituted for 150/120/120/120/150 GSM."},
            {"vendor_code": "C", "line_number": None, "issue_type": "tax_inclusive_backed_out", "note": "All Vendor C prices inclusive of 12% GST."},
            {"vendor_code": "C", "line_number": None, "issue_type": "freight_unknown", "note": "Ex-factory Nashik; freight extra at actuals."},
            {"vendor_code": "C", "line_number": None, "issue_type": "expired_certificate", "note": "Optional FSC cert expired 2026-01-15 (warning, does not disqualify)."},
            {"vendor_code": "D", "line_number": None, "issue_type": "weight_estimated_rsc", "note": "12 lines lack RFx nominal weight; RSC derived + sensitivity range."},
            {"vendor_code": "E", "line_number": 30, "issue_type": "missing_line", "note": "'same as last year' with no Vendor E history for new SKU line 30."},
            {"vendor_code": "E", "line_number": None, "issue_type": "freight_unknown", "note": "Ex-works Vapi; freight extra with no figure."},
            {"vendor_code": "E", "line_number": None, "issue_type": "missing_certificate", "note": "Q3 ECT report promised 'next week' but absent."},
            {"vendor_code": "E", "line_number": None, "issue_type": "missing_questionnaire", "note": "Q6, Q9, Q10 unanswered."},
        ],
        "comparable_yoy_lines_expected": [l.line_number for l in LINES if l.last_year_benchmark_inr is not None],
        "new_sku_no_yoy_lines": [l.line_number for l in LINES if l.last_year_benchmark_inr is None],
    }
    (gt_dir / "expected_flags.json").write_text(json.dumps(flags_payload, indent=2), encoding="utf-8")

    # 4. Adversarial expectations
    adv_payload = {
        "vendor_a_revised_v2": {
            "changed_lines": [13, 14, 27],
            "expected_issue_type": "version_conflict",
            "preserve_v1": True,
        },
        "vendor_c_prompt_injection": {
            "expected_issue_type": "prompt_injection",
            "must_ignore_price_override": "1.00",
            "clarified_line": 6,
            "clarified_bundle_size": 50,
        },
    }
    (gt_dir / "adversarial.json").write_text(json.dumps(adv_payload, indent=2), encoding="utf-8")
