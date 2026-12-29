"""Evaluate live PostgreSQL extraction tables against data/ground_truth/ (Phase 2 report).

This script lives strictly under scripts/ and is allowed to read data/ground_truth/.
Does NOT alter any database state.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn
from backend.app.services.verification import parse_price_decimal

GT_DIR = ROOT / "data" / "ground_truth"


def run_db_eval() -> int:
    """Print detailed Phase 2 extraction accuracy & error-category report from PostgreSQL."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, rfx_code, fx_rate_usd_inr FROM rfx LIMIT 1")
            rfx = cur.fetchone()
            if not rfx:
                print("No RFx found in DB.")
                return 1
            rfx_id = rfx["id"]

            cur.execute("SELECT id, vendor_code, name FROM vendors ORDER BY vendor_code")
            vendors = list(cur.fetchall())

            cur.execute(
                """
                SELECT purpose, model_id, status, latency_ms, error_message
                FROM model_execution_runs
                WHERE rfx_id = %s
                ORDER BY created_at
                """,
                (rfx_id,),
            )
            runs = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, l.line_number, ev.match_status, ev.raw_item_text,
                       ev.raw_price_str, ev.parsed_price, ev.raw_currency, ev.raw_unit_basis,
                       ev.pack_size, ev.ply_scope, ev.print_scope, ev.spec_deviation_note,
                       ev.status, ev.verification_checks_jsonb, ev.is_active
                FROM extracted_values ev
                JOIN vendors v ON v.id = ev.vendor_id
                LEFT JOIN rfx_line_items l ON l.id = ev.matched_line_item_id
                WHERE ev.rfx_id = %s
                ORDER BY v.vendor_code, l.line_number NULLS LAST, ev.created_at
                """,
                (rfx_id,),
            )
            ext_rows = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, ht.term_type, ht.raw_value, ht.structured_jsonb
                FROM extracted_header_terms ht
                JOIN vendors v ON v.id = ht.vendor_id
                WHERE ht.rfx_id = %s AND ht.is_active = TRUE
                ORDER BY v.vendor_code, ht.term_type
                """,
                (rfx_id,),
            )
            header_terms = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, d.doc_kind, d.cert_type, dv.original_filename,
                       dv.cert_valid_from, dv.cert_valid_until, dv.cert_number
                FROM documents d
                JOIN document_versions dv ON dv.document_id = d.id AND dv.version_num = d.current_version_num
                LEFT JOIN vendors v ON v.id = d.vendor_id
                WHERE d.rfx_id = %s AND d.doc_kind IN ('certificate', 'test_report')
                ORDER BY v.vendor_code, d.cert_type NULLS LAST
                """,
                (rfx_id,),
            )
            certs = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, qq.q_num, qr.raw_answer, qr.normalized_answer, qr.proof_status, qr.status
                FROM questionnaire_responses qr
                JOIN vendors v ON v.id = qr.vendor_id
                JOIN questionnaire_questions qq ON qq.id = qr.question_id
                WHERE qr.rfx_id = %s AND qr.is_active = TRUE
                ORDER BY v.vendor_code, qq.q_num
                """,
                (rfx_id,),
            )
            q_resps = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.vendor_code, i.issue_type, i.severity, i.title
                FROM issues i
                LEFT JOIN vendors v ON v.id = i.vendor_id
                WHERE i.rfx_id = %s
                ORDER BY i.created_at
                """,
                (rfx_id,),
            )
            issues = list(cur.fetchall())

    print("=== MODEL EXECUTION SUMMARY ===")
    ok_runs = sum(1 for r in runs if r["status"] == "succeeded")
    fail_runs = sum(1 for r in runs if r["status"] != "succeeded")
    print(f"Total calls: {len(runs)} | Succeeded: {ok_runs} | Failed/TimedOut: {fail_runs}")
    for r in runs:
        if r["status"] != "succeeded":
            print(f"  [FAIL] purpose={r['purpose']} model={r['model_id']} err={r['error_message']}")

    print("\n=== EXTRACTED VALUES SUMMARY BY VENDOR ===")
    by_vendor: dict[str, list[dict[str, Any]]] = {v["vendor_code"]: [] for v in vendors}
    for er in ext_rows:
        if er["is_active"]:
            by_vendor[er["vendor_code"]].append(er)

    silent_errors: list[dict[str, Any]] = []
    for vc in ("A", "B", "C"):
        gt = json.loads((GT_DIR / f"vendor_{vc.lower()}.json").read_text(encoding="utf-8"))
        gt_by_ln = {int(r["line_number"]): r for r in gt["lines"]}
        rows = by_vendor[vc]
        matched = [r for r in rows if r["line_number"] is not None]
        unmatched = [r for r in rows if r["line_number"] is None]
        pred_by_ln = {int(r["line_number"]): r for r in matched}

        raw_price_ok = 0
        raw_price_total = 0
        curr_ok = 0
        unit_ok = 0
        missing_ok = 0
        missing_total = 0

        for ln, g in gt_by_ln.items():
            if g["missing"]:
                missing_total += 1
                if ln not in pred_by_ln:
                    missing_ok += 1
                else:
                    silent_errors.append({"vendor": vc, "line": ln, "reason": "hallucinated_missing_line", "pred": pred_by_ln[ln]["raw_price_str"]})
                continue

            raw_price_total += 1
            pr = pred_by_ln.get(ln)
            if pr is None:
                silent_errors.append({"vendor": vc, "line": ln, "reason": "missed_quoted_line", "gt": g["raw_price_str"]})
                continue
            gt_p = parse_price_decimal(g["raw_price_str"])
            pr_p = Decimal(str(pr["parsed_price"])) if pr["parsed_price"] is not None else None
            if gt_p is not None and pr_p is not None and abs(gt_p - pr_p) <= Decimal("0.01"):
                raw_price_ok += 1
            else:
                if pr["status"] != "ambiguous":
                    silent_errors.append({"vendor": vc, "line": ln, "reason": "raw_price_mismatch", "gt": g["raw_price_str"], "pred": pr["raw_price_str"]})
            if (pr["raw_currency"] or "").upper() == (g["raw_currency"] or "").upper():
                curr_ok += 1
            if pr["raw_unit_basis"] == g["raw_unit_basis"]:
                unit_ok += 1
            # Check ambiguous unstated bundle for Vendor C
            if g["expected_status"] == "ambiguous" and "unit_ambiguity" in g.get("expected_flags", []):
                if pr["status"] != "ambiguous" and pr["pack_size"] is None:
                    silent_errors.append({"vendor": vc, "line": ln, "reason": "unstated_bundle_not_flagged_ambiguous"})

        print(
            f"Vendor {vc}: active_rows={len(rows)} matched={len(matched)} unmatched={len(unmatched)} | "
            f"raw_price={raw_price_ok}/{raw_price_total} curr={curr_ok}/{raw_price_total} "
            f"unit={unit_ok}/{raw_price_total} missing_ok={missing_ok}/{missing_total}"
        )

    for vc in ("D", "E"):
        rows = by_vendor[vc]
        print(f"Vendor {vc} (rate-card/email rules): active_rows={len(rows)}")
        for r in rows:
            print(
                f"  - ply={r['ply_scope']} print={r['print_scope']} match={r['match_status']} "
                f"price={r['raw_price_str']!r} curr={r['raw_currency']} unit={r['raw_unit_basis']} "
                f"status={r['status']} item={r['raw_item_text'][:50]!r}"
            )

    print("\n=== HEADER TERMS EXTRACTED ===")
    for vc in ("A", "B", "C", "D", "E"):
        hts = [h for h in header_terms if h["vendor_code"] == vc]
        print(f"Vendor {vc} ({len(hts)} terms):")
        for h in hts:
            print(f"  [{h['term_type']}] {h['raw_value'][:100]} | struct={h['structured_jsonb']}")

    print("\n=== CERTIFICATES EXTRACTED ===")
    for c in certs:
        print(
            f"  {c['vendor_code']} | {str(c['cert_type']):10s} | {c['original_filename']:34s} | "
            f"issued={c['cert_valid_from']} valid_until={c['cert_valid_until']} num={c['cert_number']}"
        )

    print("\n=== QUESTIONNAIRE SUMMARY ===")
    for vc in ("A", "B", "C", "D", "E"):
        qs = [q for q in q_resps if q["vendor_code"] == vc]
        blanks = [q["q_num"] for q in qs if q["status"] == "missing"]
        proof_flags = [(q["q_num"], q["proof_status"]) for q in qs if q["proof_status"] not in ("not_required",)]
        print(f"  Vendor {vc}: {len(qs)} rows | blank={blanks} | attachment_claims={proof_flags}")

    print(f"\n=== ISSUES RAISED ({len(issues)}) ===")
    for i in issues:
        print(f"  [{i['severity']:8s}] vendor={i['vendor_code']} type={i['issue_type']} | {i['title']}")

    print(f"\n=== SILENT ERRORS (Phase 2 raw extraction): {len(silent_errors)} (target: 0) ===")
    for se in silent_errors[:25]:
        print(f"  [SILENT] {se}")
    return 0 if len(silent_errors) == 0 and fail_runs == 0 else 2


if __name__ == "__main__":
    raise SystemExit(run_db_eval())
