"""Evaluate Phase 3 normalized INR/piece values and vendor qualification against ground truth.

Strictly lives under scripts/ (sole reader of data/ground_truth/).
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn

GT_DIR = ROOT / "data" / "ground_truth"
TOLERANCE = Decimal("0.05")


def main() -> int:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM rfx LIMIT 1")
            rfx_id = cur.fetchone()["id"]

            cur.execute(
                """
                SELECT v.vendor_code, l.line_number, nv.base_unit_inr, nv.landed_ex_tax_inr,
                       nv.freight_basis, nv.status, nv.flags_jsonb
                FROM normalized_values nv
                JOIN vendors v ON v.id = nv.vendor_id
                JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id
                WHERE nv.rfx_id = %s AND nv.is_current = TRUE
                ORDER BY v.vendor_code, l.line_number
                """,
                (rfx_id,),
            )
            norm_rows = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id
                WHERE rv.rfx_id = %s ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            quals = list(cur.fetchall())

    by_cell = {(r["vendor_code"], int(r["line_number"])): r for r in norm_rows}
    total_priced = 0
    price_ok = 0
    missing_ok = 0
    missing_total = 0
    ambig_ok = 0
    ambig_total = 0
    silent_errors = []

    for vc in ("A", "B", "C", "D", "E"):
        gt = json.loads((GT_DIR / f"vendor_{vc.lower()}.json").read_text(encoding="utf-8"))
        v_ok = 0
        v_tot = 0
        for row in gt["lines"]:
            ln = int(row["line_number"])
            pr = by_cell.get((vc, ln))
            if pr is None:
                silent_errors.append((vc, ln, "cell_missing_in_db"))
                continue
            gt_base = Decimal(str(row["expected_base_inr_pc"])) if row["expected_base_inr_pc"] is not None else None
            pr_base = Decimal(str(pr["base_unit_inr"])) if pr["base_unit_inr"] is not None else None

            if row["missing"] or row.get("expected_status") == "missing":
                missing_total += 1
                if pr["status"] == "missing" and pr_base is None:
                    missing_ok += 1
                else:
                    silent_errors.append((vc, ln, f"expected_missing_got_{pr['status']}_{pr_base}"))
                continue

            if gt_base is None:
                ambig_total += 1
                if pr["status"] == "ambiguous" and pr_base is None:
                    ambig_ok += 1
                else:
                    silent_errors.append((vc, ln, f"expected_ambiguous_got_{pr['status']}_{pr_base}"))
                continue

            total_priced += 1
            v_tot += 1
            if pr_base is not None and abs(pr_base - gt_base) <= TOLERANCE:
                price_ok += 1
                v_ok += 1
            else:
                if pr["status"] not in ("ambiguous", "assumed"):
                    silent_errors.append((vc, ln, f"price_mismatch_gt={gt_base}_pred={pr_base}_status={pr['status']}"))
                else:
                    print(f"  [FLAGGED DIFF] {vc} L{ln:02d}: gt={gt_base} pred={pr_base} status={pr['status']} flags={pr['flags_jsonb']}")
        print(f"Vendor {vc}: priced match (±₹0.05) = {v_ok}/{v_tot}")

    gt_qual = json.loads((GT_DIR / "expected_qualification.json").read_text(encoding="utf-8"))["vendors"]
    qual_ok = 0
    print("\n=== QUALIFICATION GATE ===")
    for q in quals:
        vc = q["vendor_code"]
        expected = gt_qual[vc]["expected_qualified"]
        actual = q["qualification_status"] == "qualified"
        ok = actual == expected
        if ok:
            qual_ok += 1
        elif actual and not expected:
            silent_errors.append((vc, None, "disqualified_vendor_marked_qualified"))
        print(f"  Vendor {vc}: {q['qualification_status']:12s} (expected {'qualified' if expected else 'disqualified':12s}) {'OK' if ok else 'MISMATCH'} | {q['qualification_reasons_jsonb'].get('failures') or q['qualification_reasons_jsonb'].get('warnings')}")

    print("\n=== PHASE 3 NORMALIZED EVALUATION ===")
    print(f"Normalized INR/pc accuracy (±₹0.05): {price_ok}/{total_priced} ({price_ok/total_priced*100:.1f}%)")
    print(f"Missing lines accurately null:       {missing_ok}/{missing_total}")
    print(f"Ambiguous lines accurately flagged:  {ambig_ok}/{ambig_total}")
    print(f"Qualification accuracy:              {qual_ok}/5")
    print(f"SILENT ERRORS:                       {len(silent_errors)} (target: 0)")
    for se in silent_errors:
        print(f"  [SILENT ERROR] {se}")
    return 0 if len(silent_errors) == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
