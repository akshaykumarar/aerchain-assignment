"""Automated evaluation script — the ONLY file permitted to read data/ground_truth/.

Usage:
  python3 scripts/eval.py --self-check
  python3 scripts/eval.py --predictions path/to/predictions.json
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GT_DIR = ROOT / "data" / "ground_truth"
GEN_DIR = ROOT / "data" / "generated"

CANONICAL_STATUSES = {"stated", "derived", "assumed", "ambiguous", "missing", "buyer_confirmed"}
FLAGGED_UNCERTAIN = {"ambiguous", "missing", "assumed"}
PRICE_TOLERANCE_INR = Decimal("0.05")


def _to_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val))
    except InvalidOperation:
        return None


def self_check() -> int:
    """Validate Phase 1 generated files and ground-truth internal consistency."""
    required_files = [
        GEN_DIR / "rfx" / "rfx_spec.json",
        GEN_DIR / "rfx" / "rfx_lines.xlsx",
        GEN_DIR / "rfx" / "questionnaire.xlsx",
        GEN_DIR / "rfx" / "last_year_prices.xlsx",
        GEN_DIR / "vendor_a" / "sahyadri_packwell_quote.xlsx",
        GEN_DIR / "vendor_a" / "sahyadri_iso_9001_cert.pdf",
        GEN_DIR / "vendor_a" / "sahyadri_ect_nabl_report.pdf",
        GEN_DIR / "vendor_b" / "apex_corrugators_quote.pdf",
        GEN_DIR / "vendor_b" / "apex_iso_9001_cert.pdf",
        GEN_DIR / "vendor_c" / "deccan_boxcraft_quote.docx",
        GEN_DIR / "vendor_c" / "deccan_iso_9001_cert.pdf",
        GEN_DIR / "vendor_c" / "deccan_ect_nabl_report.pdf",
        GEN_DIR / "vendor_c" / "deccan_fsc_cert_expired.pdf",
        GEN_DIR / "vendor_d" / "rate_card_printable.pdf",
        GEN_DIR / "vendor_d" / "rate_card_printable.html",
        GEN_DIR / "vendor_d" / "ganesh_iso_9001_cert.pdf",
        GEN_DIR / "vendor_d" / "ganesh_ect_nabl_report.pdf",
        GEN_DIR / "vendor_e" / "western_paper_reply.eml",
        GEN_DIR / "vendor_e" / "western_iso_9001_cert.pdf",
        GEN_DIR / "adversarial" / "vendor_a_revised_v2.xlsx",
        GEN_DIR / "adversarial" / "vendor_c_prompt_injection.txt",
        GT_DIR / "expected_qualification.json",
        GT_DIR / "expected_flags.json",
        GT_DIR / "adversarial.json",
    ]
    errors: list[str] = []
    for f in required_files:
        if not f.exists() or f.stat().st_size == 0:
            errors.append(f"Missing or empty file: {f.relative_to(ROOT)}")

    # Verify absent promised certificates really do NOT exist
    for absent in [
        GEN_DIR / "vendor_b" / "apex_ect_nabl_report.pdf",
        GEN_DIR / "vendor_e" / "western_ect_nabl_report.pdf",
    ]:
        if absent.exists():
            errors.append(f"Promised-but-absent cert should not exist: {absent.relative_to(ROOT)}")

    # Verify each vendor ground truth has 30 lines and canonical statuses
    for vc in ("a", "b", "c", "d", "e"):
        gt_file = GT_DIR / f"vendor_{vc}.json"
        if not gt_file.exists():
            errors.append(f"Missing ground truth: {gt_file.relative_to(ROOT)}")
            continue
        data = json.loads(gt_file.read_text(encoding="utf-8"))
        lines = data.get("lines", [])
        if len(lines) != 30:
            errors.append(f"{gt_file.name}: expected 30 lines, got {len(lines)}")
        for row in lines:
            st = row.get("expected_status")
            if st not in CANONICAL_STATUSES:
                errors.append(f"{gt_file.name} L{row['line_number']}: non-canonical status {st!r}")
            if row.get("missing") and row.get("expected_base_inr_pc") is not None:
                errors.append(f"{gt_file.name} L{row['line_number']}: missing line has non-null price")

    # Check whether Vendor D real phone photo has been placed yet
    vd_photo_exists = any(
        (GEN_DIR / "vendor_d" / name).exists()
        for name in ("vendor_d_rate_card_photo.jpg", "vendor_d_rate_card_photo.jpeg", "vendor_d_rate_card_photo.png")
    )

    if errors:
        print("SELF-CHECK FAILED:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("SELF-CHECK PASSED")
    print(f"  Verified {len(required_files)} required artifacts & ground-truth files.")
    print(f"  All 5 vendor ground truths contain 30 lines with valid canonical statuses.")
    print(f"  Vendor D real phone photo present: {'YES' if vd_photo_exists else 'NO (pending human capture — clean PDF/HTML ready)'}")
    return 0


def evaluate_predictions(pred_path: Path) -> int:
    """Compare system predictions JSON against ground truth.

    Expected predictions format:
    {
      "vendors": {
        "A": {
          "lines": {"1": {"matched": true, "raw_currency": "INR", "raw_unit_basis": "per_100_pieces",
                          "base_inr_pc": "6.38", "status": "derived", "flags": []}},
          "qualified": true
        }
      },
      "issues": [{"vendor_code": "B", "line_number": null, "issue_type": "expired_certificate"}]
    }
    """
    preds = json.loads(pred_path.read_text(encoding="utf-8"))
    pred_vendors = preds.get("vendors", {})
    pred_issues = preds.get("issues", [])

    total_cells = 0
    matched_ok = 0
    price_checked = 0
    price_ok = 0
    unit_ok = 0
    curr_ok = 0
    silent_errors: list[dict[str, Any]] = []

    for vc in ("A", "B", "C", "D", "E"):
        gt = json.loads((GT_DIR / f"vendor_{vc.lower()}.json").read_text(encoding="utf-8"))
        pv_lines = pred_vendors.get(vc, {}).get("lines", {})
        for row in gt["lines"]:
            ln = str(row["line_number"])
            total_cells += 1
            pred = pv_lines.get(ln)
            if pred is None:
                if row["expected_status"] == "missing":
                    matched_ok += 1
                else:
                    silent_errors.append({"vendor": vc, "line": ln, "reason": "missing_prediction_for_quoted_line"})
                continue

            pred_status = pred.get("status", "missing")
            is_uncertain = pred_status in FLAGGED_UNCERTAIN or bool(pred.get("flags"))

            if row["missing"]:
                if pred_status == "missing" or pred.get("base_inr_pc") is None:
                    matched_ok += 1
                else:
                    silent_errors.append({"vendor": vc, "line": ln, "reason": "hallucinated_price_for_missing_line", "pred": pred.get("base_inr_pc")})
                continue

            if pred.get("matched", True):
                matched_ok += 1

            # Unit & currency accuracy
            if pred.get("raw_currency") == row.get("raw_currency"):
                curr_ok += 1
            elif not is_uncertain:
                silent_errors.append({"vendor": vc, "line": ln, "reason": "wrong_currency_unflagged", "gt": row.get("raw_currency"), "pred": pred.get("raw_currency")})

            if pred.get("raw_unit_basis") == row.get("raw_unit_basis"):
                unit_ok += 1
            elif not is_uncertain:
                silent_errors.append({"vendor": vc, "line": ln, "reason": "wrong_unit_unflagged", "gt": row.get("raw_unit_basis"), "pred": pred.get("raw_unit_basis")})

            # Price accuracy
            gt_price = _to_dec(row.get("expected_base_inr_pc"))
            pr_price = _to_dec(pred.get("base_inr_pc"))
            if gt_price is not None:
                price_checked += 1
                if pr_price is not None and abs(pr_price - gt_price) <= PRICE_TOLERANCE_INR:
                    price_ok += 1
                elif not is_uncertain:
                    silent_errors.append({
                        "vendor": vc,
                        "line": ln,
                        "reason": "wrong_price_shown_as_confident",
                        "gt": str(gt_price),
                        "pred": str(pr_price),
                        "pred_status": pred_status,
                    })
            else:
                # Expected ambiguous (e.g., Vendor C unstated bundle)
                if not is_uncertain and pr_price is not None:
                    silent_errors.append({
                        "vendor": vc,
                        "line": ln,
                        "reason": "guessed_price_for_ambiguous_line",
                        "pred": str(pr_price),
                        "pred_status": pred_status,
                    })

    # Qualification accuracy
    gt_qual = json.loads((GT_DIR / "expected_qualification.json").read_text(encoding="utf-8"))
    qual_ok = 0
    for vc, qinfo in gt_qual["vendors"].items():
        pq = pred_vendors.get(vc, {}).get("qualified")
        if pq == qinfo["expected_qualified"]:
            qual_ok += 1
        elif pq is True and not qinfo["expected_qualified"]:
            silent_errors.append({"vendor": vc, "line": None, "reason": "disqualified_vendor_marked_qualified"})

    # Issue/flag recall
    gt_flags = json.loads((GT_DIR / "expected_flags.json").read_text(encoding="utf-8"))["expected_issues"]
    pred_issue_keys = {
        (i.get("vendor_code"), i.get("line_number"), i.get("issue_type")) for i in pred_issues
    }
    flags_hit = sum(
        1 for f in gt_flags
        if (f["vendor_code"], f["line_number"], f["issue_type"]) in pred_issue_keys
    )

    non_missing = sum(1 for vc in ("a", "b", "c", "d", "e") for r in json.loads((GT_DIR / f"vendor_{vc}.json").read_text())["lines"] if not r["missing"])

    print("=== EVALUATION REPORT ===")
    print(f"Line-match accuracy:    {matched_ok}/{total_cells} ({matched_ok/total_cells*100:.1f}%)")
    print(f"Price accuracy (±₹0.05): {price_ok}/{price_checked} ({(price_ok/price_checked*100) if price_checked else 0:.1f}%)")
    print(f"Currency accuracy:      {curr_ok}/{non_missing} ({curr_ok/non_missing*100:.1f}%)")
    print(f"Unit basis accuracy:    {unit_ok}/{non_missing} ({unit_ok/non_missing*100:.1f}%)")
    print(f"Qualification accuracy: {qual_ok}/5 ({qual_ok/5*100:.1f}%)")
    print(f"Expected flags recalled:{flags_hit}/{len(gt_flags)} ({flags_hit/len(gt_flags)*100:.1f}%)")
    print(f"SILENT ERRORS:          {len(silent_errors)} (target: 0)")
    for se in silent_errors:
        print(f"  [SILENT ERROR] {se}")

    return 0 if len(silent_errors) == 0 else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate extraction & normalization vs ground truth.")
    parser.add_argument("--self-check", action="store_true", help="Verify generated dataset and ground truth.")
    parser.add_argument("--predictions", type=Path, help="Path to predictions JSON file.")
    args = parser.parse_args()

    if args.self_check:
        return self_check()
    if args.predictions:
        return evaluate_predictions(args.predictions)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
