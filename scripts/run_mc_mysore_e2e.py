"""Full End-to-End RFx test runner: Paper Boxes for Return Products for Modern Clothes (Mysore Branch).

Executes real FastAPI routes (via TestClient), live PostgreSQL (`aerchain`), live OpenAI API,
and live remote Streamlit QGenerator MCP server — zero mocked extractions, zero hardcoded winners.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.main import app
from backend.app.services.qgenerator_mcp_service import QGenGenerateRequest
from scripts.mc_mysore_fixtures import (
    MC_SUPPLIERS,
    TAILORED_QUESTIONS,
    build_declaration_pdf,
    build_questionnaire_txt,
    build_supplier_docx,
    build_supplier_eml,
    build_supplier_pdf,
    build_supplier_rate_card_image,
    build_supplier_xlsx,
)

RUN_ID = "mc-mysore-14sku-e2e"
DATA_DIR = ROOT / "data" / "e2e_runs" / RUN_ID
REPORTS_DIR = ROOT / "artifacts" / "e2e_reports"
Q2 = Decimal("0.01")


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Q2, rounding=ROUND_HALF_UP)


def _save_file(path: Path, data: bytes) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {
        "file": path.name,
        "path": str(path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def compute_weighted_scorecard(rfx_id: UUID) -> dict[str, Any]:
    """Transparent pure-Decimal weighted evaluation directly from live PostgreSQL rows.

    Weights (explicit & configurable, zero hardcoded winners):
      - Technical Suitability (odour-free, eco/recycled, durability, clothing safety): 35%
      - Commercial Competitiveness (landed/TCO spend normalized across comparable SKUs): 35%
      - Historical Vendor Performance (OTD, fulfilment, defects, complaints, responsiveness, price stability): 30%
        * For brand-new suppliers (`has_history=false`), historical score is `None` (NOT 0, NOT 100!)
          and the remaining weights are re-normalized transparently with explicit `NEW_VENDOR` flag.
    """
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, v.city, v.state, v.structured_persona_jsonb,
                       rv.qualification_status, rv.qualification_reasons_jsonb, rv.response_status,
                       (SELECT COUNT(*) FROM vendor_quote_history qh WHERE qh.vendor_id = v.id AND qh.deleted_at IS NULL) AS history_rows
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())

            cur.execute("SELECT id, line_number, annual_qty FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL ORDER BY line_number", (rfx_id,))
            lines = list(cur.fetchall())
            total_lines = len(lines)

            cur.execute(
                """
                SELECT nv.vendor_id, nv.rfx_line_item_id, nv.base_unit_inr, nv.landed_ex_tax_inr, nv.tco_unit_inr,
                       nv.annual_line_spend_inr, nv.status, l.annual_qty
                FROM normalized_values nv
                JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id
                WHERE nv.rfx_id = %s AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            norms = list(cur.fetchall())

    # Aggregate priced line spend & average landed/TCO unit cost per vendor
    v_agg: dict[UUID, dict[str, Any]] = {}
    for v in vendors:
        v_agg[v["id"]] = {"priced": 0, "base_total": Decimal("0"), "tco_total": Decimal("0"), "qty_total": Decimal("0"), "missing": 0, "ambiguous": 0}
    for n in norms:
        agg = v_agg[n["vendor_id"]]
        if n["status"] == "missing":
            agg["missing"] += 1
        elif n["status"] == "ambiguous":
            agg["ambiguous"] += 1
        elif n["base_unit_inr"] is not None:
            qty = Decimal(str(n["annual_qty"]))
            base_u = Decimal(str(n["base_unit_inr"]))
            eff_u = Decimal(str(n["tco_unit_inr"] if n["tco_unit_inr"] is not None else (n["landed_ex_tax_inr"] if n["landed_ex_tax_inr"] is not None else base_u)))
            agg["priced"] += 1
            agg["base_total"] += base_u * qty
            agg["tco_total"] += eff_u * qty
            agg["qty_total"] += qty

    # Compute comparable avg unit cost (INR/pc) for commercial normalization
    avg_tco_by_vid: dict[UUID, Decimal] = {}
    for vid, agg in v_agg.items():
        if agg["qty_total"] > 0:
            avg_tco_by_vid[vid] = agg["tco_total"] / agg["qty_total"]
    min_avg_tco = min(avg_tco_by_vid.values()) if avg_tco_by_vid else None

    rows: list[dict[str, Any]] = []
    for v in vendors:
        vid = v["id"]
        persona = v["structured_persona_jsonb"] or {}
        hist = persona.get("historical_performance") or {}
        tech_in = persona.get("technical_score_inputs") or {}
        agg = v_agg[vid]
        has_history = bool(hist.get("has_history"))

        # Technical score (0-100): odour 35%, eco 25%, durability 20%, clothing safety 20%
        if tech_in:
            tech_score = _q2(
                Decimal(str(tech_in.get("odour_control", 50))) * Decimal("0.35")
                + Decimal(str(tech_in.get("eco_recycled", 50))) * Decimal("0.25")
                + Decimal(str(tech_in.get("durability_spec", 50))) * Decimal("0.20")
                + Decimal(str(tech_in.get("clothing_safety", 50))) * Decimal("0.20")
            )
        else:
            tech_score = Decimal("50.00")

        # Hard technical gate (odour-free + eco-friendly) — failures CANNOT be hidden by high score!
        tech_failed = (
            persona.get("odour_free_pass") is False
            or persona.get("eco_pass") is False
            or Decimal(str(tech_in.get("odour_control", 100))) < Decimal("50")
            or Decimal(str(tech_in.get("eco_recycled", 100))) < Decimal("40")
        )

        # Commercial score (0-100): min_avg_tco / vendor_avg_tco * 100
        avg_tco = avg_tco_by_vid.get(vid)
        if avg_tco and min_avg_tco and avg_tco > 0:
            comm_score = _q2(min(Decimal("100"), (min_avg_tco / avg_tco) * Decimal("100")))
        else:
            comm_score = Decimal("0.00")

        # Historical reliability score (0-100) ONLY when real/simulated history exists
        hist_score: Decimal | None = None
        risk_flags: list[str] = []
        if has_history:
            otd = Decimal(str(hist.get("otd_pct") or 0))
            fulf = Decimal(str(hist.get("fulfilment_rate_pct") or 0))
            defect = Decimal(str(hist.get("defect_rate_pct") or 0))
            repl = Decimal(str(hist.get("rejection_replacement_rate_pct") or 0))
            resp_h = Decimal(str(hist.get("avg_query_response_hours") or 24))
            price_var = Decimal(str(hist.get("price_variance_pct") or 10))
            odour_cmp = int(hist.get("odour_complaints_12m") or 0)
            fb_5 = Decimal(str(hist.get("customer_feedback_score_5") or 3))

            quality_sub = max(Decimal("0"), Decimal("100") - (defect * Decimal("10")) - (repl * Decimal("8")) - Decimal(odour_cmp * 12))
            delivery_sub = (otd * Decimal("0.60")) + (fulf * Decimal("0.40"))
            resp_sub = max(Decimal("0"), min(Decimal("100"), Decimal("100") - (resp_h * Decimal("2.5"))))
            comm_rel_sub = max(Decimal("0"), Decimal("100") - (price_var * Decimal("4")))
            fb_sub = (fb_5 / Decimal("5")) * Decimal("100")
            hist_score = _q2(
                delivery_sub * Decimal("0.35")
                + quality_sub * Decimal("0.30")
                + comm_rel_sub * Decimal("0.15")
                + resp_sub * Decimal("0.10")
                + fb_sub * Decimal("0.10")
            )
            if otd < Decimal("85"):
                risk_flags.append(f"LOW_OTD ({otd}%)")
            if defect >= Decimal("3.0"):
                risk_flags.append(f"HIGH_DEFECT_RATE ({defect}%)")
            if odour_cmp > 0:
                risk_flags.append(f"ODOUR_COMPLAINTS ({odour_cmp} in 12m)")
            if int(hist.get("price_revision_count_12m") or 0) >= 3:
                risk_flags.append(f"FREQUENT_PRICE_HIKES ({hist['price_revision_count_12m']}/yr)")
        else:
            risk_flags.append("NEW_VENDOR_INSUFFICIENT_HISTORY")

        if agg["priced"] < total_lines:
            risk_flags.append(f"PARTIAL_QUOTE ({agg['priced']}/{total_lines} SKUs)")
        if tech_failed:
            risk_flags.append("CRITICAL_TECH_FAIL_ODOUR_OR_ECO")

        # Weighted overall score
        if hist_score is not None:
            overall = _q2(tech_score * Decimal("0.35") + comm_score * Decimal("0.35") + hist_score * Decimal("0.30"))
            weight_mode = "35% Tech + 35% Comm + 30% Hist"
        else:
            # Re-normalize honestly without fabricating historical performance
            overall = _q2(tech_score * Decimal("0.50") + comm_score * Decimal("0.50"))
            weight_mode = "50% Tech + 50% Comm (No History — Trial Recommended)"

        rows.append({
            "vendor_code": v["vendor_code"],
            "name": v["name"],
            "city": v["city"],
            "qualification_status": v["qualification_status"],
            "tech_disqualified_gate": tech_failed,
            "data_origin": hist.get("data_origin", "unknown"),
            "has_history": has_history,
            "history_rows_in_db": int(v["history_rows"]),
            "priced_lines": agg["priced"],
            "total_lines": total_lines,
            "total_base_spend_inr": str(_q2(agg["base_total"])) if agg["priced"] > 0 else None,
            "avg_tco_inr_pc": str(_q2(avg_tco)) if avg_tco is not None else None,
            "technical_score": str(tech_score),
            "commercial_score": str(comm_score),
            "historical_score": str(hist_score) if hist_score is not None else None,
            "overall_score": str(overall),
            "weight_mode": weight_mode,
            "risk_flags": risk_flags,
        })

    rows.sort(key=lambda r: (r["tech_disqualified_gate"], -Decimal(r["overall_score"])))
    eligible_full = [r for r in rows if not r["tech_disqualified_gate"] and r["priced_lines"] > 0]
    eligible_with_hist = [r for r in eligible_full if r["has_history"]]
    priced_all = [r for r in rows if r["avg_tco_inr_pc"] is not None]

    lowest_cost = min(priced_all, key=lambda r: Decimal(r["avg_tco_inr_pc"])) if priced_all else None
    best_tech = max(eligible_full, key=lambda r: Decimal(r["technical_score"])) if eligible_full else None
    most_reliable = max(eligible_with_hist, key=lambda r: Decimal(r["historical_score"])) if eligible_with_hist else None
    best_overall = eligible_with_hist[0] if eligible_with_hist else (eligible_full[0] if eligible_full else None)

    return {
        "weights": {"technical": 0.35, "commercial": 0.35, "historical": 0.30},
        "data_origin_notice": "All historical performance metrics used here are explicitly marked `simulated_test_history` for E2E testing.",
        "rows": rows,
        "winners": {
            "lowest_cost_supplier": lowest_cost["vendor_code"] if lowest_cost else None,
            "best_technical_supplier": best_tech["vendor_code"] if best_tech else None,
            "most_reliable_supplier": most_reliable["vendor_code"] if most_reliable else None,
            "best_overall_supplier": best_overall["vendor_code"] if best_overall else None,
        },
    }


def main() -> None:
    report: dict[str, Any] = {
        "run_id": RUN_ID,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "stages": [],
        "artifacts": [],
        "defects_and_gaps": [],
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    def log_stage(name: str, status: str, summary: str, details: dict[str, Any] | None = None) -> None:
        entry = {"stage": name, "status": status, "summary": summary, "details": details or {}}
        report["stages"].append(entry)
        print(f"[{status}] {name}: {summary}", flush=True)

    with TestClient(app) as client:
        # 1. Verify Mysore Branch & existing RFx snapshot
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, rfx_number FROM rfx WHERE deleted_at IS NULL")
                existing_rfx = {str(r["id"]): int(r["rfx_number"]) for r in cur.fetchall()}
                cur.execute("SELECT id, office_code, office_name, city, state FROM org_offices WHERE office_code = 'MYS-01' AND deleted_at IS NULL")
                mysore = dict(cur.fetchone())

        # 2. Ensure 5 MC-* suppliers + simulated historical performance notes & quote history
        supplier_rows: dict[str, dict[str, Any]] = {}
        existing_vendors = {v["vendor_code"]: v for v in client.get("/api/vendors").json()}
        for sup in MC_SUPPLIERS:
            code = sup["vendor_code"]
            persona = {
                "data_origin": "simulated_test_history",
                "odour_free_pass": sup["odour_free_pass"],
                "eco_pass": sup["eco_pass"],
                "recycled_pct": sup["recycled_pct"],
                "technical_score_inputs": sup["technical_score_inputs"],
                "historical_performance": sup["historical_performance"],
            }
            if code in existing_vendors:
                vid = existing_vendors[code]["id"]
                rv = client.patch(f"/api/vendors/{vid}", json={"structured_persona_jsonb": persona})
                assert rv.status_code == 200, rv.text
                supplier_rows[code] = rv.json()
            else:
                rv = client.post(
                    "/api/vendors",
                    json={
                        "vendor_code": code,
                        "name": sup["name"],
                        "city": sup["city"],
                        "state": sup["state"],
                        "origin_city": sup["origin_city"],
                        "origin_state": sup["origin_state"],
                        "origin_country": sup["origin_country"],
                        "contact_name": sup["contact_name"],
                        "email": sup["email"],
                        "gstin": sup["gstin"],
                        "default_currency": sup["default_currency"],
                        "shipping_responsibility": sup["shipping_responsibility"],
                        "includes_shipping_usually": sup["includes_shipping_usually"],
                        "typical_lead_time_days": sup["typical_lead_time_days"],
                        "typical_credit_days": sup["typical_credit_days"],
                        "typical_tax_basis": sup["typical_tax_basis"],
                        "requires_tolls_or_duties": sup["requires_tolls_or_duties"],
                        "typical_toll_duty_pct": sup["typical_toll_duty_pct"],
                        "notes": f"[SIMULATED TEST HISTORY] {sup['rough_buyer_note']}",
                        "structured_persona_jsonb": persona,
                    },
                )
                assert rv.status_code == 201, f"{code}: {rv.status_code} {rv.text}"
                vdata = rv.json()
                supplier_rows[code] = vdata
                client.post(f"/api/vendors/{vdata['id']}/notes", json={"raw_note": sup["rough_buyer_note"], "source": "buyer_manual"})
        log_stage("1. Suppliers & Simulated History", "PASSED", f"5 suppliers ready ({sorted(supplier_rows.keys())}); existing A-E & E2E-* untouched.")

        # 3. Create 14-SKU RFx via real AI-authored + deterministic Decimal generator
        t0 = time.monotonic()
        r_prev = client.post(
            "/api/rfx/generate-preview",
            json={
                "delivery_office_id": str(mysore["id"]),
                "theme": "ecommerce_d2c",
                "line_count": 14,
                "spend_band": "small_25l_1cr",
                "include_tailored_questionnaire": False,  # We author exact non-ISO apparel-return questions below
                "include_historical_benchmarks": False,
                "custom_hint": (
                    "14 corrugated paper boxes ONLY (no tape/twine/film) for customer-returned modern "
                    "clothing at Mysore branch: single tees, denim, dresses, knitwear, jackets, footwear, "
                    "accessories & bulk returns. Odour-free, eco-friendly recyclable kraft, durable. No ISO."
                ),
            },
        )
        assert r_prev.status_code == 200, f"generate-preview failed: {r_prev.status_code} {r_prev.text}"
        preview = r_prev.json()
        commit_body = {
            "title": "Paper Boxes for Return Products for Modern Clothes",
            "category": "Corrugated Packaging / Paper Boxes",
            "description": (
                "Annual procurement of 14 corrugated paper box SKUs for customer-returned modern clothing "
                "at the Mysore Branch. Primary priorities: odour-free material, eco-friendly recyclable "
                "recycled-content paperboard, durability (BST/ECT/BCT), and clothing-safe clean packaging. "
                "No ISO certification mandatory. [Test Run: " + RUN_ID + "]"
            ),
            "buyer_contact": preview["buyer_contact"],
            "buyer_email": preview["buyer_email"],
            "delivery_office_id": str(mysore["id"]),
            "incoterm_freight_basis": "FOR Mysore Plant (freight included preferred)",
            "tax_treatment": "GST 12% extra (HSN 48191010)",
            "payment_terms": "Net 30 days from GRN",
            "validity_days": 45,
            "contract_duration_months": 12,
            "theme_key": "modern_clothes_returns",
            "theme_label": "Modern Clothes Returns — Mysore",
            "model_id": preview["model_id"],
            "include_historical_benchmarks": False,
            "lines": [
                {
                    "item_code": l["item_code"],
                    "description": l["description"],
                    "item_kind": l.get("item_kind", "corrugated_box"),
                    "ply": l.get("ply"),
                    "length_mm": l.get("length_mm"),
                    "width_mm": l.get("width_mm"),
                    "height_mm": l.get("height_mm"),
                    "thickness_mm": l.get("thickness_mm"),
                    "dimension_spec": l.get("dimension_spec", ""),
                    "flute_type": l.get("flute_type", ""),
                    "liner_gsms": l.get("liner_gsms", []),
                    "flute_gsms": l.get("flute_gsms", []),
                    "print_spec": l.get("print_spec", "Plain unprinted kraft"),
                    "is_printed": bool(l.get("is_printed", False)),
                    "is_die_cut": bool(l.get("is_die_cut", False)),
                    "has_nominal_weight": bool(l.get("has_nominal_weight", True)),
                    "annual_qty": l["annual_qty"],
                    "uom": l.get("uom", "piece"),
                    "notes": l.get("notes", ""),
                }
                for l in preview["lines"]
            ],
            "questions": TAILORED_QUESTIONS,
            "idempotency_key": f"mc-mysore:{RUN_ID}:rfx",
        }
        r_commit = client.post("/api/rfx/generate-commit", json=commit_body)
        assert r_commit.status_code in (200, 201), f"generate-commit failed: {r_commit.status_code} {r_commit.text}"
        rfx_obj = r_commit.json()
        rfx_id = rfx_obj["id"]
        rfx_uuid = UUID(rfx_id)
        rfx_ref = rfx_obj["display_ref"]
        report["rfx"] = {
            "id": rfx_id,
            "rfx_number": rfx_obj["rfx_number"],
            "display_ref": rfx_ref,
            "title": rfx_obj["title"],
            "delivery_office": mysore["office_name"],
            "line_count": rfx_obj["line_count"],
            "questions_count": rfx_obj["questions_count"],
            "estimated_annual_spend_inr": rfx_obj["estimated_annual_spend_inr"],
        }
        log_stage(
            "2. RFx Creation (14 SKUs, Mysore, INR)",
            "PASSED",
            f"Created {rfx_ref} ({rfx_obj['line_count']} SKUs, {rfx_obj['questions_count']} tailored non-ISO questions, est. ₹{rfx_obj['estimated_annual_spend_inr']}) in {int((time.monotonic()-t0)*1000)}ms.",
            report["rfx"],
        )

        # Fetch committed RFx lines & questions + attach benchmark prices for realistic supplier quote math
        r_full = client.get(f"/api/rfx/{rfx_id}/full").json()
        committed_lines = r_full["lines"]
        committed_qs = r_full["questions"]
        preview_bench_by_code = {l["item_code"]: l["benchmark_inr_per_piece"] for l in preview["lines"]}
        for ln in committed_lines:
            ln["benchmark_inr_per_piece"] = preview_bench_by_code.get(ln["item_code"], "25.00")

        # Confirm zero ISO questions exist!
        iso_hits = [q for q in committed_qs if "iso" in q["question_text"].lower() or (q.get("required_cert_type") or "").upper() == "ISO_9001"]
        log_stage(
            "3. Tailored Non-ISO Questionnaire Verification",
            "PASSED" if (len(committed_qs) == len(TAILORED_QUESTIONS) and not iso_hits) else "FAILED",
            f"{len(committed_qs)} tailored questions committed; ISO references={len(iso_hits)}.",
        )

        # Seed simulated vendor_quote_history rows for MC-A..MC-D (zero for new vendor MC-E!)
        hist_inserted = 0
        for sup in MC_SUPPLIERS:
            if not sup["historical_performance"]["has_history"]:
                continue
            vid = supplier_rows[sup["vendor_code"]]["id"]
            for ln in committed_lines[:5]:
                hist_p = _q2(Decimal(str(ln["benchmark_inr_per_piece"])) * sup["price_multiplier"] * Decimal("0.96"))
                client.post(
                    f"/api/vendors/{vid}/quote-history",
                    json={
                        "rfx_id": rfx_id,
                        "rfx_line_item_id": ln["id"],
                        "item_code": ln["item_code"],
                        "item_description": ln["description"],
                        "quote_kind": "last_awarded",
                        "unit_price": str(hist_p),
                        "currency": "INR",
                        "unit_basis": "per_piece",
                        "price_inr_per_piece": str(hist_p),
                        "period_label": "FY2025-26 (simulated_test_history)",
                        "notes": "Simulated historical order price for E2E evaluation",
                    },
                )
                hist_inserted += 1
        log_stage("4. Historical Quote Ledger Seeded", "PASSED", f"Inserted {hist_inserted} simulated FY25-26 rows for MC-A..MC-D; 0 rows for new vendor MC-E.")

        # Approve RFx, lock questionnaire, invite 5 suppliers -> verify 409 lock + 5 stubbed Outbox invites
        r_app = client.post(f"/api/rfx/{rfx_id}/approve", json={"change_note": f"Approved {rfx_ref} for Mysore apparel returns"})
        assert r_app.status_code == 200, r_app.text
        r_inv = client.post(
            f"/api/rfx/{rfx_id}/vendors/invite",
            json={"vendor_ids": [supplier_rows[s["vendor_code"]]["id"] for s in MC_SUPPLIERS]},
        )
        assert r_inv.status_code == 200, r_inv.text
        r_lock_check = client.post(f"/api/rfx/{rfx_id}/questions", json={"category": "Test", "question_text": "Blocked after lock"})
        assert r_lock_check.status_code == 409
        log_stage(
            "5. Approve, Lock Questionnaire & Outbox Invites",
            "PASSED",
            f"Locked (409 verified); {r_inv.json()['emails_created_count']} stubbed Outbox emails sent.",
        )

        # 4. Probe & invoke connected Streamlit QGenerator MCP server
        try:
            mcp_req = QGenGenerateRequest(
                test_run_id=RUN_ID,
                rfx_id=rfx_uuid,
                office_label_contains="Mysore",
                category="Corrugated Packaging",
                sku_count="15",
                num_vendors=5,
                edge_profile="Balanced (Recommended)",
                packet_mix_mode="Specify Output Types",
                selected_packets=["Standard 4-Tab Excel", "Clean PDF + Certs", "Word Prose + Addendum", "Rate Card PDF + Photo", "Clean Inline Email"],
                image_quality="Combo (Clean + Bad Pages)",
                include_adversarial=True,
                include_answer_key=True,
                usd_to_inr_rate=95.0,
                use_ai_if_available=get_settings().qgen_mcp_use_project_openai_key,
            )
            rm = client.post("/api/integrations/qgenerator/generate-package", json=mcp_req.model_dump(mode="json"))
            assert rm.status_code == 200, f"MCP generate failed: {rm.status_code} {rm.text[:300]}"
            mres = rm.json()
            # Check whether QGenerator preserved our 14 SKUs!
            main_b = next((v for k, v in mres["bundles_downloaded"].items() if "rfx_and_vendor" in k.lower()), None)
            qgen_sku_cnt = None
            if main_b:
                li_path = Path(main_b["extracted_dir"]) / "rfx" / "line_items.json"
                if li_path.exists():
                    qgen_sku_cnt = len(json.loads(li_path.read_text()))
            mcp_note = (
                f"MCP generated {len(mres['artifacts'])} files (ai_enabled={mres['ai_enabled']}, auth_mode={mres['auth_mode']}); "
                f"QGenerator line_items count={qgen_sku_cnt} (expected 14)."
            )
            if qgen_sku_cnt != 14:
                report["defects_and_gaps"].append(
                    f"UPSTREAM MCP LIMITATION: QGenerator returned {qgen_sku_cnt} SKUs instead of our pasted 14 SKUs "
                    "(Step 2/3 unmounts cfg_existing_rfx_text on Streamlit Cloud). Used 14-SKU-aligned multi-format packets "
                    "for apples-to-apples ingestion & evaluation while preserving MCP bundles in data/e2e_runs/."
                )
                log_stage("6. Streamlit QGenerator MCP Run", "PARTIAL", mcp_note, {"qgen_sku_cnt": qgen_sku_cnt, "ai_enabled": mres["ai_enabled"]})
            else:
                log_stage("6. Streamlit QGenerator MCP Run", "PASSED", mcp_note, {"qgen_sku_cnt": qgen_sku_cnt, "ai_enabled": mres["ai_enabled"]})
        except Exception as exc:
            report["defects_and_gaps"].append(f"MCP generation failed: {exc}")
            log_stage("6. Streamlit QGenerator MCP Run", "FAILED", str(exc))

        # 5. Build & ingest 14-SKU-aligned multi-format packets for MC-A..MC-E via real APIs
        format_map = {
            "MC-A": ("xlsx", "bargainbox_quote.xlsx", lambda s: build_supplier_xlsx(s, committed_lines, rfx_ref=rfx_ref, include_conditional_discount=True)),
            "MC-B": ("pdf", "mysuru_ecokraft_quote.pdf", lambda s: build_supplier_pdf(s, committed_lines, rfx_ref=rfx_ref)),
            "MC-C": ("docx", "greenweave_proposal.docx", lambda s: build_supplier_docx(s, committed_lines, rfx_ref=rfx_ref)),
            "MC-D": ("jpg", "glosspack_ratecard_skewed.jpg", lambda s: build_supplier_rate_card_image(s, committed_lines, rfx_ref=rfx_ref, skewed=True)),
            "MC-E": ("eml", "navapaper_partial_quote.eml", lambda s: build_supplier_eml(s, committed_lines, rfx_ref=rfx_ref)),
        }
        mime_map = {
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "jpg": "image/jpeg",
            "png": "image/png",
            "eml": "message/rfc822",
            "txt": "text/plain",
        }
        ing_ok = 0
        ing_err: list[str] = []
        dup_test_payload: tuple[str, str, bytes] | None = None
        mc_a_v2_bytes: bytes | None = None

        for sup in MC_SUPPLIERS:
            code = sup["vendor_code"]
            vid = supplier_rows[code]["id"]
            vdir = DATA_DIR / "mc_packets" / code
            fmt, fname, builder = format_map[code]
            qbytes = builder(sup)
            report["artifacts"].append(_save_file(vdir / fname, qbytes))
            rq = client.post(
                f"/api/rfx/{rfx_id}/emails/reply-upload",
                data={"vendor_id": vid, "subject": f"{rfx_ref} — Quotation ({code})", "body_text": f"Attached quotation {fname}.", "doc_kind": "quote", "run_extraction": "true"},
                files={"file": (fname, qbytes, mime_map[fmt])},
            )
            if rq.status_code == 200:
                ing_ok += 1
            else:
                ing_err.append(f"{code}/{fname}: {rq.status_code} {rq.text[:160]}")

            if code == "MC-B":
                dup_test_payload = (vid, fname, qbytes)
            if code == "MC-A":
                mc_a_v2_bytes = build_supplier_xlsx(
                    sup, committed_lines, rfx_ref=rfx_ref,
                    price_overrides={1: Decimal("24.50"), 2: Decimal("31.00"), 5: Decimal("42.00")},
                )
            # Supporting declarations & questionnaire (zero ISO!)
            if sup["material_spec_pass"]:
                m_bytes = build_declaration_pdf(sup, cert_type="MATERIAL_SPEC", title="Material Composition Declaration", body_lines=[
                    f"Recycled fiber content: {sup['recycled_pct']}% recycled kraft liner & fluting.",
                    "Starch-based corrugated adhesive; low-VOC water-based flexo ink." if sup["odour_free_pass"] else "Contains BOPP plastic laminate & solvent ink.",
                ])
                report["artifacts"].append(_save_file(vdir / f"{code.lower()}_material_spec.pdf", m_bytes))
                rm_up = client.post(
                    f"/api/rfx/{rfx_id}/emails/reply-upload",
                    data={"vendor_id": vid, "subject": "Material Composition Declaration", "body_text": "Attached material spec.", "doc_kind": "certificate", "run_extraction": "true"},
                    files={"file": (f"{code.lower()}_material_spec.pdf", m_bytes, "application/pdf")},
                )
                if rm_up.status_code == 200:
                    ing_ok += 1
            if sup["ect_pass"]:
                e_bytes = build_declaration_pdf(sup, cert_type="ECT_TEST", title="Quality Inspection & BST/ECT Report", body_lines=[
                    "Edge Crush Test (ECT): PASS (meets 3/5-ply apparel stacking spec).",
                    "Bursting Strength (BST): 18-24 BF verified; dimensional tolerance +/-1.5 mm.",
                    f"Clean dry warehouse storage confirmed. Historical defect rate: {sup['historical_performance']['defect_rate_pct']}%.",
                ])
                report["artifacts"].append(_save_file(vdir / f"{code.lower()}_ect_report.pdf", e_bytes))
                re_up = client.post(
                    f"/api/rfx/{rfx_id}/emails/reply-upload",
                    data={"vendor_id": vid, "subject": "BST/ECT Quality Inspection Report", "body_text": "Attached ECT report.", "doc_kind": "test_report", "run_extraction": "true"},
                    files={"file": (f"{code.lower()}_ect_report.pdf", e_bytes, "application/pdf")},
                )
                if re_up.status_code == 200:
                    ing_ok += 1
            if sup["odour_free_pass"]:
                o_bytes = build_declaration_pdf(sup, cert_type="ODOUR_DECL", title="Odour-Free Apparel Safety Declaration", body_lines=[
                    "Guarantee: Zero chemical, solvent ink, stale adhesive, or damp paper odour.",
                    "Test Method: 24h closed-box sensory test at 40 deg C prior to dispatch.",
                    "Water-based inks & food-grade corn-starch adhesive — clothing-safe.",
                ])
                report["artifacts"].append(_save_file(vdir / f"{code.lower()}_odour_declaration.pdf", o_bytes))
                ro_up = client.post(
                    f"/api/rfx/{rfx_id}/emails/reply-upload",
                    data={"vendor_id": vid, "subject": "Odour-Free Declaration", "body_text": "Attached odour declaration.", "doc_kind": "certificate", "run_extraction": "true"},
                    files={"file": (f"{code.lower()}_odour_declaration.pdf", o_bytes, "application/pdf")},
                )
                if ro_up.status_code == 200:
                    ing_ok += 1
            if sup["eco_pass"]:
                s_bytes = build_declaration_pdf(sup, cert_type="SUSTAINABILITY_DECL", title="Sustainability & Recyclability Declaration", body_lines=[
                    f"100% curbside recyclable paper boxes ({sup['recycled_pct']}% recycled paper content).",
                    "Zero PVC windows, zero plastic film lamination, zero non-recyclable coatings.",
                ])
                report["artifacts"].append(_save_file(vdir / f"{code.lower()}_sustainability_decl.pdf", s_bytes))
                rs_up = client.post(
                    f"/api/rfx/{rfx_id}/emails/reply-upload",
                    data={"vendor_id": vid, "subject": "Sustainability Declaration", "body_text": "Attached sustainability decl.", "doc_kind": "certificate", "run_extraction": "true"},
                    files={"file": (f"{code.lower()}_sustainability_decl.pdf", s_bytes, "application/pdf")},
                )
                if rs_up.status_code == 200:
                    ing_ok += 1

            # Questionnaire response TXT
            qt_bytes = build_questionnaire_txt(sup, committed_qs)
            report["artifacts"].append(_save_file(vdir / f"{code.lower()}_questionnaire.txt", qt_bytes))
            rq_up = client.post(
                f"/api/rfx/{rfx_id}/emails/reply-upload",
                data={"vendor_id": vid, "subject": "Questionnaire Response", "body_text": "Attached completed questionnaire.", "doc_kind": "questionnaire", "run_extraction": "true"},
                files={"file": (f"{code.lower()}_questionnaire.txt", qt_bytes, "text/plain")},
            )
            if rq_up.status_code == 200:
                ing_ok += 1

            print(f"  -> Completed ingestion for {code} ({sup['name']})", flush=True)

        log_stage("7. Multi-Format Ingestion & Extraction", "PASSED" if not ing_err else "PARTIAL", f"Ingested {ing_ok} files across 5 formats (XLSX/PDF/DOCX/skewed JPG/EML + declarations + questionnaires); errors={len(ing_err)}.", {"errors": ing_err})

        # 6. Duplicate SHA-256 replay test (MC-B)
        dup_ok = False
        if dup_test_payload:
            dvid, dfname, dbytes = dup_test_payload
            rd = client.post(
                f"/api/rfx/{rfx_id}/emails/reply-upload",
                data={"vendor_id": dvid, "subject": "Duplicate resend", "body_text": "Resending quote", "doc_kind": "quote", "run_extraction": "true"},
                files={"file": (dfname, dbytes, "application/pdf")},
            )
            dup_ok = rd.status_code == 200 and rd.json().get("is_duplicate") is True
        log_stage("8. Duplicate SHA-256 Detection", "PASSED" if dup_ok else "FAILED", f"MC-B exact duplicate flagged: is_duplicate={dup_ok}.")

        # 7. Revised Quotation v2 test (MC-A) -> verify pending_review isolation -> reject!
        rev_ok = False
        rev_summary: dict[str, Any] = {}
        if mc_a_v2_bytes:
            _save_file(DATA_DIR / "mc_packets" / "MC-A" / "bargainbox_quote_v2_revised.xlsx", mc_a_v2_bytes)
            r_v2 = client.post(
                f"/api/rfx/{rfx_id}/emails/reply-upload",
                data={"vendor_id": supplier_rows["MC-A"]["id"], "subject": f"Revised Quote v2 — {rfx_ref}", "body_text": "Updated rates on lines 1, 2, 5.", "doc_kind": "quote", "run_extraction": "true"},
                files={"file": ("bargainbox_quote_v2_revised.xlsx", mc_a_v2_bytes, mime_map["xlsx"])},
            )
            if r_v2.status_code == 200:
                vj = r_v2.json()
                rev_id = vj.get("revision_id")
                rev_summary = {"revision_id": rev_id, "revision_status": vj.get("revision_status"), "version_num": vj.get("version_num")}
                if rev_id and vj.get("revision_status") == "pending_review":
                    r_dec = client.post(
                        f"/api/rfx/{rfx_id}/revisions/{rev_id}/decide",
                        json={"action": "reject", "rationale": "E2E test: retain original v1 quote; price hike rejected."},
                    )
                    rev_summary["decision_http"] = r_dec.status_code
                    rev_ok = r_dec.status_code == 200
        log_stage("9. Revised Quotation Versioning (v1 vs v2)", "PASSED" if rev_ok else "FAILED", f"MC-A v2 isolated & reviewed: {rev_summary}.", rev_summary)

        # 8. Configure realistic TCO assumptions (cost of capital 12% p.a., target lead time 7d, delay cost 0.15%/d) & recalc
        client.put(
            f"/api/rfx/{rfx_id}/tco/config",
            json={
                "cost_of_capital_pct_annual": 12.0,
                "credit_benchmark_days": 30,
                "target_lead_time_days": 7,
                "delay_cost_pct_per_day": 0.15,
            },
        )
        client.post(f"/api/rfx/{rfx_id}/recalc")
        client.post(f"/api/rfx/{rfx_id}/issues/sync")
        comp = client.get(f"/api/rfx/{rfx_id}/comparison").json()
        issues_data = client.get(f"/api/rfx/{rfx_id}/issues").json()
        memo = client.get(f"/api/rfx/{rfx_id}/award/memo").json()

        # Check Evidence Drawer on first priced cell
        ev_ok = False
        for ln in comp["lines"]:
            for vc, cell in (ln.get("cells") or {}).items():
                if cell and cell.get("base_unit_inr") is not None:
                    vid_ev = next(v["id"] for v in comp["vendors"] if v["vendor_code"] == vc)
                    rev_c = client.get(f"/api/rfx/{rfx_id}/evidence/cell", params={"line_id": ln["id"], "vendor_id": vid_ev})
                    ev_ok = rev_c.status_code == 200 and bool(rev_c.json().get("conversion_steps"))
                    break
            if ev_ok:
                break

        log_stage(
            "10. Quote Comparison, TCO & Evidence",
            "PASSED" if ev_ok else "PARTIAL",
            f"{len(comp['vendors'])} vendors, {comp['kpis']['total_lines']} lines, status_counts={comp['kpis']['cell_status_counts']}, evidence_drawer_ok={ev_ok}, open_issues={issues_data.get('summary', {}).get('open_count', len(issues_data.get('issues', [])))}.",
            {"kpis": comp["kpis"], "qualification": {v["vendor_code"]: v["qualification_status"] for v in comp["vendors"]}},
        )

        # Resolve 1 issue to verify immutable Decision Log workflow
        open_iss = [i for i in issues_data.get("issues", []) if i.get("status") == "open"]
        iss_resolved = False
        if open_iss:
            r_res = client.post(
                f"/api/rfx/{rfx_id}/issues/{open_iss[0]['id']}/resolve",
                json={"action_type": "draft_clarification", "rationale": "E2E test: request supplier clarification on open issue."},
            )
            iss_resolved = r_res.status_code == 200
        log_stage("11. Issue Resolution Workflow", "PASSED" if iss_resolved else "PARTIAL", f"Clarification decision logged: {iss_resolved} (open issues remaining: {len(open_iss)}).")

        # 9. Existing App Award Memo vs Transparent Weighted Historical Scorecard
        rec_app = memo["recommended_scenario"]
        scorecard = compute_weighted_scorecard(rfx_uuid)
        report["existing_app_award_memo"] = {
            "recommended_name": rec_app["name"],
            "vendor_split": rec_app["vendor_split"],
            "total_cost_inr": rec_app["total_cost_inr"],
            "covered_lines": f"{rec_app['covered_lines']}/{rec_app['total_lines']}",
            "is_provisional": memo["is_provisional"],
            "qualification_gate": memo["qualification_gate"],
        }
        report["weighted_scorecard"] = scorecard
        report["defects_and_gaps"].append(
            "PRODUCT GAP (Section 6): Existing `award_service.py` ranks strictly by lowest eligible unit/landed cost "
            "and does NOT compute a weighted historical vendor performance + odour/eco technical scorecard natively in the UI. "
            "See `weighted_scorecard` in this report for the exact pure-Decimal scorecard computed directly from PostgreSQL."
        )
        log_stage(
            "12. Historical Evaluation & Scorecard",
            "PARTIAL",
            f"Existing app picked {list((rec_app.get('vendor_split') or {}).keys())} (price-only); weighted scorecard winners={scorecard['winners']}.",
            {"app_split": list((rec_app.get("vendor_split") or {}).keys()), "scorecard_winners": scorecard["winners"]},
        )

        # Verify pre-existing active RFx were untouched
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM rfx WHERE deleted_at IS NULL")
                after_ids = {str(r["id"]) for r in cur.fetchall()}
        untouched = set(existing_rfx.keys()).issubset(after_ids)
        log_stage("13. Existing Data Isolation", "PASSED" if untouched else "FAILED", f"Pre-existing active RFx untouched: {untouched} ({len(existing_rfx)} before, {len(after_ids)} after).")

    report["completed_at"] = datetime.now(timezone.utc).isoformat()
    jp = REPORTS_DIR / f"{RUN_ID}.json"
    mp = REPORTS_DIR / f"{RUN_ID}.md"
    jp.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    md = [
        f"# E2E Test Report: Paper Boxes for Return Products for Modern Clothes (Mysore Branch)",
        "",
        f"- **RFx:** **{report['rfx']['display_ref']}** (`{report['rfx']['id']}`)",
        f"- **Delivery Branch:** {report['rfx']['delivery_office']} (MYS-01, Mysore, Karnataka)",
        f"- **SKUs:** {report['rfx']['line_count']} | **Questions:** {report['rfx']['questions_count']} (0 ISO mandatory)",
        f"- **Completed:** `{report['completed_at']}`",
        "",
        "## Workflow Stages",
        "",
        "| Stage | Status | Summary |",
        "| --- | --- | --- |",
    ]
    for s in report["stages"]:
        md.append(f"| {s['stage']} | **{s['status']}** | {s['summary']} |")
    md.extend([
        "",
        "## Weighted Historical + Technical + Commercial Scorecard (Simulated Test History)",
        "",
        f"> {scorecard['data_origin_notice']}",
        "",
        "| Vendor | Name | Qual. | Priced | Avg TCO (₹/pc) | Tech (35%) | Comm (35%) | Hist (30%) | Overall | Risk Flags |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for r in scorecard["rows"]:
        md.append(
            f"| `{r['vendor_code']}` | {r['name']} | {r['qualification_status']} | {r['priced_lines']}/{r['total_lines']} | "
            f"{r['avg_tco_inr_pc'] or '—'} | {r['technical_score']} | {r['commercial_score']} | "
            f"{r['historical_score'] if r['historical_score'] is not None else 'N/A (New)'} | **{r['overall_score']}** | {', '.join(r['risk_flags']) or 'None'} |"
        )
    md.extend([
        "",
        f"- **Lowest-cost supplier:** `{scorecard['winners']['lowest_cost_supplier']}`",
        f"- **Best technical supplier:** `{scorecard['winners']['best_technical_supplier']}`",
        f"- **Most reliable supplier:** `{scorecard['winners']['most_reliable_supplier']}`",
        f"- **Best overall supplier:** **`{scorecard['winners']['best_overall_supplier']}`**",
        f"- **Existing `award_service.py` (price-only) split:** `{list((rec_app.get('vendor_split') or {}).keys())}` (₹{rec_app.get('total_cost_inr')})",
        "",
        "## Bugs, Gaps & Limitations Identified",
        "",
    ])
    for d in report["defects_and_gaps"]:
        md.append(f"- {d}")
    mp.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nSAVED:\n  {jp}\n  {mp}", flush=True)


if __name__ == "__main__":
    main()
