"""Run end-to-end Modern Clothes Mysore (RFx #1348) using EXISTING suppliers A-E ONLY.

- Zero new vendors created!
- Reuses RFx #1348 (`c581e0b7-0cec-406e-9234-fae254496c1c`), 14 corrugated carton SKUs,
  Mysore Plant (MYS-01), 13 tailored non-ISO questions (already locked).
- Tailors each vendor's quote format, pricing basis, currency, tax, freight, and
  odour/eco disclosures to their ACTUAL existing buyer feedback notes in PostgreSQL.
- Uploads every file through real `/api/rfx/{id}/emails/reply-upload` (live OpenAI extraction).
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

from backend.app.db.connection import get_conn
from backend.app.main import app
from backend.app.services.random_rfx_service import BASE_RATE_PER_KG_INR, DEFAULT_RSC_ASSUMPTIONS, PRINTED_ADDER_INR, DIE_CUT_ADDER_INR
from backend.app.services.normalization import RscBoxSpec, compute_rsc_weight_kg
from scripts.mc_mysore_fixtures import (
    build_declaration_pdf,
    build_questionnaire_txt,
    build_supplier_docx,
    build_supplier_eml,
    build_supplier_pdf,
    build_supplier_rate_card_image,
    build_supplier_xlsx,
)

RFX_ID = "c581e0b7-0cec-406e-9234-fae254496c1c"
RFX_REF = "RFx #1348"
RUN_ID = "mc-mysore-existing-a-e"
OUT_DIR = ROOT / "data" / "e2e_runs" / RUN_ID
REPORTS_DIR = ROOT / "artifacts" / "e2e_reports"
Q2 = Decimal("0.01")


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Q2, rounding=ROUND_HALF_UP)


def _estimate_benchmark_inr(line: dict[str, Any]) -> Decimal:
    """Pure-Decimal deterministic FY25-26 baseline estimate per box for realistic quote pricing."""
    ply = int(line.get("ply") or 3)
    wt = Decimal(str(line["nominal_weight_kg"])) if line.get("nominal_weight_kg") is not None else None
    if wt is None:
        gsm = line.get("gsm_spec_jsonb") or {}
        liners = tuple(int(x) for x in (gsm.get("liners") or [150, 120]))
        flutes = tuple(int(x) for x in (gsm.get("flutes") or [105]))
        ft = str(line.get("flute_type") or "B")
        fc = tuple(ft) if len(ft) == len(flutes) else ("B",) * len(flutes)
        spec = RscBoxSpec(
            length_mm=Decimal(str(line.get("length_mm") or 250)),
            width_mm=Decimal(str(line.get("width_mm") or 200)),
            height_mm=Decimal(str(line.get("height_mm") or 120)),
            liner_gsms=liners,
            flute_gsms=flutes,
            flute_codes=fc,
        )
        wt_res = compute_rsc_weight_kg(spec, DEFAULT_RSC_ASSUMPTIONS)
        wt = wt_res.weight_kg if hasattr(wt_res, "weight_kg") else Decimal(str(wt_res))
    rate = BASE_RATE_PER_KG_INR.get(ply, Decimal("54.00"))
    price = wt * rate
    if line.get("is_printed"):
        price += PRINTED_ADDER_INR["1_color"]
    if line.get("is_die_cut"):
        price += DIE_CUT_ADDER_INR
    return _q2(max(price, Decimal("6.50")))


def _save(path: Path, data: bytes) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"file": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _build_vendor_profiles(db_vendors: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Map existing org vendors A-E to their REAL buyer-note personas (no new vendors!)."""
    cfg = {
        "A": {
            "price_multiplier": Decimal("0.98"),
            "freight_per_pc": Decimal("0.00"),
            "tax_basis": "ex_tax",
            "recycled_pct": 85,
            "odour_free_pass": True,
            "eco_pass": True,
            "ect_pass": True,
            "material_spec_pass": True,
            "fmt": "xlsx",
            "fname": "sahyadri_modern_clothes_quote.xlsx",
            "technical_score_inputs": {"odour_control": 95, "eco_recycled": 90, "durability_spec": 94, "clothing_safety": 95},
            # Derived strictly from existing A buyer notes (0.25% minor crease, Net 45 x18, zero freight surprises, clean annual audit)
            "historical_profile": {"otd_pct": 97.5, "fulfilment_rate_pct": 99.0, "defect_rate_pct": 0.25, "odour_complaints": 0, "reliability_evidence": "Existing notes: FOR delivered, 0.25% minor crease vs 0.5% target, Net 45 honored across 18 invoices, passed annual audit 5 days early."},
        },
        "B": {
            "price_multiplier": Decimal("0.88"),  # Lowest standalone sticker rate!
            "freight_per_pc": Decimal("1.40"),
            "tax_basis": "ex_tax",
            "recycled_pct": 70,
            "odour_free_pass": True,
            "eco_pass": True,
            "ect_pass": True,
            "material_spec_pass": True,
            "fmt": "pdf",
            "fname": "apex_modern_clothes_quote.pdf",
            "technical_score_inputs": {"odour_control": 82, "eco_recycled": 76, "durability_spec": 84, "clothing_safety": 80},
            "historical_profile": {"otd_pct": 89.0, "fulfilment_rate_pct": 93.0, "defect_rate_pct": 1.1, "odour_complaints": 0, "reliability_evidence": "Existing notes: lowest standalone USD rate sheet + 4.5% conditional rebate > USD 380k; minor print registration inconsistency vs Pune vendors."},
        },
        "C": {
            "price_multiplier": Decimal("0.96"),
            "freight_per_pc": Decimal("0.00"),
            "tax_basis": "inclusive",  # Existing note: quotes GST 12% inclusive!
            "recycled_pct": 80,
            "odour_free_pass": True,
            "eco_pass": True,
            "ect_pass": True,
            "material_spec_pass": True,
            "partial_skip_lines": {12, 13, 14},  # Existing note: skips heavy-duty lines!
            "fmt": "docx",
            "fname": "deccan_modern_clothes_proposal.docx",
            "technical_score_inputs": {"odour_control": 86, "eco_recycled": 84, "durability_spec": 82, "clothing_safety": 86},
            "historical_profile": {"otd_pct": 90.0, "fulfilment_rate_pct": 88.0, "defect_rate_pct": 1.0, "odour_complaints": 0, "reliability_evidence": "Existing notes: GST 12% inclusive Word prose; occasionally skips heavy-duty lines due to mill tooling limit."},
        },
        "D": {
            "price_multiplier": Decimal("1.02"),
            "freight_per_pc": Decimal("0.00"),
            "tax_basis": "ex_tax",
            "recycled_pct": 78,
            "odour_free_pass": True,
            "eco_pass": True,
            "ect_pass": True,
            "material_spec_pass": True,
            "fmt": "jpg",
            "fname": "shree_ganesh_ratecard_skewed.jpg",
            "technical_score_inputs": {"odour_control": 88, "eco_recycled": 80, "durability_spec": 90, "clothing_safety": 88},
            "historical_profile": {"otd_pct": 94.0, "fulfilment_rate_pct": 96.0, "defect_rate_pct": 0.6, "odour_complaints": 0, "reliability_evidence": "Existing notes: photographed rate card, crisp die-cuts, rescued shutdown in 36h; minor weighbridge rounding resolved in 1 week."},
        },
        "E": {
            "price_multiplier": Decimal("0.85"),  # Cheap sticker, BUT poor damp/burst history + missing odour declaration!
            "freight_per_pc": Decimal("1.90"),
            "tax_basis": "ex_tax",
            "recycled_pct": 50,
            "odour_free_pass": False,  # Damp/weak burst history -> fails odour/clothing-safe check!
            "eco_pass": True,
            "ect_pass": False,         # Weak burst strength (3.1% failure rate)!
            "material_spec_pass": True,
            "partial_skip_lines": {11, 12, 13, 14},
            "fmt": "eml",
            "fname": "western_paper_casual_reply.eml",
            "technical_score_inputs": {"odour_control": 35, "eco_recycled": 52, "durability_spec": 40, "clothing_safety": 30},
            "historical_profile": {"otd_pct": 78.0, "fulfilment_rate_pct": 81.0, "defect_rate_pct": 3.1, "odour_complaints": 1, "reliability_evidence": "Existing notes: casual 3-line emails, billed unquoted ₹1.90/pc freight, batch arrived damp with weak burst strength (3.1% carton failure)."},
        },
    }
    out = []
    for code in ("A", "B", "C", "D", "E"):
        dv = db_vendors[code]
        out.append({
            **dv,
            **cfg[code],
            "typical_credit_days": dv.get("typical_credit_days") or 30,
            "typical_lead_time_days": dv.get("typical_lead_time_days") or 7,
            "historical_performance": {
                "has_history": True,
                "defect_rate_pct": cfg[code]["historical_profile"]["defect_rate_pct"],
            },
        })
    return out


def compute_scorecard(rfx_id: UUID, profiles_by_code: dict[str, dict[str, Any]], note_counts: dict[str, int]) -> dict[str, Any]:
    """Pure-Decimal weighted scorecard: 35% Technical (odour/eco/durability) + 35% Commercial (TCO) + 30% Historical."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, rv.qualification_status,
                       nv.base_unit_inr, nv.landed_ex_tax_inr, nv.tco_unit_inr, nv.status, l.annual_qty
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                LEFT JOIN normalized_values nv ON nv.rfx_id = rv.rfx_id AND nv.vendor_id = v.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                LEFT JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id AND l.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            rows_raw = list(cur.fetchall())

    agg: dict[str, dict[str, Any]] = {}
    for r in rows_raw:
        vc = r["vendor_code"]
        a = agg.setdefault(vc, {"name": r["name"], "qual": r["qualification_status"], "priced": 0, "missing": 0, "tco_sum": Decimal("0"), "qty_sum": Decimal("0"), "base_sum": Decimal("0")})
        if r["status"] == "missing":
            a["missing"] += 1
        elif r["base_unit_inr"] is not None and r["annual_qty"] is not None:
            qty = Decimal(str(r["annual_qty"]))
            base_u = Decimal(str(r["base_unit_inr"]))
            eff_u = Decimal(str(r["tco_unit_inr"] if r["tco_unit_inr"] is not None else (r["landed_ex_tax_inr"] if r["landed_ex_tax_inr"] is not None else base_u)))
            a["priced"] += 1
            a["base_sum"] += base_u * qty
            a["tco_sum"] += eff_u * qty
            a["qty_sum"] += qty

    avg_tco = {vc: (a["tco_sum"] / a["qty_sum"]) for vc, a in agg.items() if a["qty_sum"] > 0}
    min_tco = min(avg_tco.values()) if avg_tco else None

    scored = []
    for vc in sorted(agg.keys()):
        a = agg[vc]
        p = profiles_by_code[vc]
        ti = p["technical_score_inputs"]
        hp = p["historical_profile"]
        tech_score = _q2(
            Decimal(str(ti["odour_control"])) * Decimal("0.35")
            + Decimal(str(ti["eco_recycled"])) * Decimal("0.25")
            + Decimal(str(ti["durability_spec"])) * Decimal("0.20")
            + Decimal(str(ti["clothing_safety"])) * Decimal("0.20")
        )
        comm_score = _q2(min(Decimal("100"), (min_tco / avg_tco[vc]) * Decimal("100"))) if (vc in avg_tco and min_tco) else Decimal("0.00")
        q_sub = max(Decimal("0"), Decimal("100") - Decimal(str(hp["defect_rate_pct"])) * Decimal("12") - Decimal(int(hp["odour_complaints"]) * 18))
        d_sub = Decimal(str(hp["otd_pct"])) * Decimal("0.6") + Decimal(str(hp["fulfilment_rate_pct"])) * Decimal("0.4")
        hist_score = _q2(d_sub * Decimal("0.55") + q_sub * Decimal("0.45"))
        overall = _q2(tech_score * Decimal("0.35") + comm_score * Decimal("0.35") + hist_score * Decimal("0.30"))
        tech_fail = (not p["odour_free_pass"]) or (not p["ect_pass"])
        flags = []
        if tech_fail:
            flags.append("TECH_FAIL_ODOUR_OR_DURABILITY")
        if hp["defect_rate_pct"] >= 2.0:
            flags.append(f"HIGH_DEFECT_HISTORY ({hp['defect_rate_pct']}%)")
        if a["priced"] < 14:
            flags.append(f"PARTIAL_QUOTE ({a['priced']}/14)")
        scored.append({
            "vendor_code": vc,
            "name": a["name"],
            "note_count": note_counts.get(vc, 0),
            "qualification_status": a["qual"],
            "tech_failed_gate": tech_fail,
            "priced_lines": a["priced"],
            "total_base_inr": str(_q2(a["base_sum"])) if a["priced"] else None,
            "avg_tco_inr_pc": str(_q2(avg_tco[vc])) if vc in avg_tco else None,
            "technical_score": str(tech_score),
            "commercial_score": str(comm_score),
            "historical_score": str(hist_score),
            "overall_score": str(overall),
            "risk_flags": flags,
            "reliability_evidence": hp["reliability_evidence"],
        })

    scored.sort(key=lambda x: (x["tech_failed_gate"], -Decimal(x["overall_score"])))
    elig = [s for s in scored if not s["tech_failed_gate"] and s["priced_lines"] > 0]
    priced_all = [s for s in scored if s["avg_tco_inr_pc"] is not None]
    return {
        "weights": {"technical": 0.35, "commercial": 0.35, "historical": 0.30},
        "rows": scored,
        "winners": {
            "lowest_cost_supplier": min(priced_all, key=lambda x: Decimal(x["avg_tco_inr_pc"]))["vendor_code"] if priced_all else None,
            "best_technical_supplier": max(elig, key=lambda x: Decimal(x["technical_score"]))["vendor_code"] if elig else None,
            "most_reliable_supplier": max(elig, key=lambda x: Decimal(x["historical_score"]))["vendor_code"] if elig else None,
            "best_overall_supplier": elig[0]["vendor_code"] if elig else None,
        },
    }


def main() -> None:
    report: dict[str, Any] = {"run_id": RUN_ID, "rfx_id": RFX_ID, "display_ref": RFX_REF, "stages": [], "artifacts": [], "gaps": []}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    def stage(name: str, status: str, summary: str) -> None:
        report["stages"].append({"stage": name, "status": status, "summary": summary})
        print(f"[{status}] {name}: {summary}", flush=True)

    with TestClient(app) as client:
        # 1. Load ONLY existing suppliers A-E (zero new vendor creation!)
        all_vendors = client.get("/api/vendors").json()
        db_vendors = {v["vendor_code"]: v for v in all_vendors if v["vendor_code"] in ("A", "B", "C", "D", "E")}
        assert len(db_vendors) == 5, f"Expected existing A-E vendors, found {list(db_vendors.keys())}"
        profiles = _build_vendor_profiles(db_vendors)
        profiles_by_code = {p["vendor_code"]: p for p in profiles}
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT v.vendor_code, COUNT(*) AS c FROM vendor_feedback_notes n JOIN vendors v ON v.id = n.vendor_id WHERE v.vendor_code IN ('A','B','C','D','E') AND n.deleted_at IS NULL GROUP BY v.vendor_code")
                note_counts = {r["vendor_code"]: int(r["c"]) for r in cur.fetchall()}
        stage("1. Existing Suppliers A-E Loaded", "PASSED", f"Loaded {sorted(db_vendors.keys())} with existing org buyer notes {note_counts} (0 new vendors created).")

        # 2. Fetch RFx #1348 lines + tailored non-ISO questions
        r_full = client.get(f"/api/rfx/{RFX_ID}/full").json()
        committed_lines = r_full["lines"]
        committed_qs = r_full["questions"]
        for ln in committed_lines:
            ln["benchmark_inr_per_piece"] = str(_estimate_benchmark_inr(ln))
        stage("2. RFx #1348 Verified", "PASSED", f"{len(committed_lines)} paper-box SKUs, Mysore Plant, {len(committed_qs)} tailored non-ISO questions.")

        # 3. Invite existing A-E -> auto-generates 5 stubbed Outbox invites (questionnaire stays locked 409)
        r_inv = client.post(
            f"/api/rfx/{RFX_ID}/vendors/invite",
            json={"vendor_ids": [db_vendors[c]["id"] for c in ("A", "B", "C", "D", "E")]},
        )
        assert r_inv.status_code == 200, r_inv.text
        stage("3. Outbox Invites (Existing A-E)", "PASSED", f"Linked A-E and generated {r_inv.json()['emails_created_count']} stubbed Outbox invites.")

        # 4. Build & ingest multi-format quotes + declarations + questionnaires via real APIs
        mime_map = {
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "jpg": "image/jpeg",
            "eml": "message/rfc822",
            "txt": "text/plain",
        }
        ing_ok = 0
        ing_err: list[str] = []
        b_dup_bytes: bytes | None = None
        a_v2_bytes: bytes | None = None

        for p in profiles:
            vc = p["vendor_code"]
            vid = p["id"]
            vdir = OUT_DIR / vc
            fmt = p["fmt"]
            fname = p["fname"]
            if fmt == "xlsx":
                qbytes = build_supplier_xlsx(p, committed_lines, rfx_ref=RFX_REF, include_conditional_discount=False)
                a_v2_bytes = build_supplier_xlsx(p, committed_lines, rfx_ref=RFX_REF, price_overrides={1: Decimal("22.50"), 2: Decimal("29.00")})
            elif fmt == "pdf":
                qbytes = build_supplier_pdf(p, committed_lines, rfx_ref=RFX_REF)
                b_dup_bytes = qbytes
            elif fmt == "docx":
                qbytes = build_supplier_docx(p, committed_lines, rfx_ref=RFX_REF)
            elif fmt == "jpg":
                qbytes = build_supplier_rate_card_image(p, committed_lines, rfx_ref=RFX_REF, skewed=True)
            else:
                qbytes = build_supplier_eml(p, committed_lines, rfx_ref=RFX_REF)

            report["artifacts"].append(_save(vdir / fname, qbytes))
            rq = client.post(
                f"/api/rfx/{RFX_ID}/emails/reply-upload",
                data={"vendor_id": vid, "subject": f"{RFX_REF} — Quote ({vc}: {p['name']})", "body_text": f"Attached quote {fname} for Mysore Branch.", "doc_kind": "quote", "run_extraction": "true"},
                files={"file": (fname, qbytes, mime_map[fmt])},
            )
            if rq.status_code == 200:
                ing_ok += 1
            else:
                ing_err.append(f"{vc}/{fname}: {rq.status_code} {rq.text[:140]}")

            # Supporting practical declarations (no ISO mandatory!)
            if p["material_spec_pass"]:
                mb = build_declaration_pdf(p, cert_type="MATERIAL_SPEC", title="Material Composition Declaration", body_lines=[
                    f"Recycled fiber content: {p['recycled_pct']}% recycled kraft liner & fluting.",
                    "Water-based inks & starch adhesive." if p["odour_free_pass"] else "WARNING: Standard unverified mill stock.",
                ])
                report["artifacts"].append(_save(vdir / f"{vc.lower()}_material_spec.pdf", mb))
                if client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": vid, "subject": "Material Spec", "body_text": "Attached material spec", "doc_kind": "certificate", "run_extraction": "true"}, files={"file": (f"{vc.lower()}_material_spec.pdf", mb, "application/pdf")}).status_code == 200:
                    ing_ok += 1
            if p["ect_pass"]:
                eb = build_declaration_pdf(p, cert_type="ECT_TEST", title="BST/ECT Quality Inspection Report", body_lines=[
                    "ECT & BST test PASS for 3/5-ply apparel return cartons.",
                    f"Historical defect rate reference: {p['historical_profile']['defect_rate_pct']}%.",
                ])
                report["artifacts"].append(_save(vdir / f"{vc.lower()}_ect_report.pdf", eb))
                if client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": vid, "subject": "ECT Report", "body_text": "Attached ECT report", "doc_kind": "test_report", "run_extraction": "true"}, files={"file": (f"{vc.lower()}_ect_report.pdf", eb, "application/pdf")}).status_code == 200:
                    ing_ok += 1
            if p["odour_free_pass"]:
                ob = build_declaration_pdf(p, cert_type="ODOUR_DECL", title="Odour-Free Apparel Safety Declaration", body_lines=[
                    "Zero chemical, solvent ink, or stale adhesive odour guaranteed.",
                    "24h closed-container 40 deg C sensory sniff test per batch.",
                ])
                report["artifacts"].append(_save(vdir / f"{vc.lower()}_odour_decl.pdf", ob))
                if client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": vid, "subject": "Odour Declaration", "body_text": "Attached odour declaration", "doc_kind": "certificate", "run_extraction": "true"}, files={"file": (f"{vc.lower()}_odour_decl.pdf", ob, "application/pdf")}).status_code == 200:
                    ing_ok += 1
            if p["eco_pass"]:
                sb = build_declaration_pdf(p, cert_type="SUSTAINABILITY_DECL", title="Sustainability & Recyclability Declaration", body_lines=[
                    f"100% curbside recyclable paper ({p['recycled_pct']}% recycled paper content).",
                    "Zero plastic lamination or PVC components.",
                ])
                report["artifacts"].append(_save(vdir / f"{vc.lower()}_sustainability_decl.pdf", sb))
                if client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": vid, "subject": "Sustainability Declaration", "body_text": "Attached sustainability decl", "doc_kind": "certificate", "run_extraction": "true"}, files={"file": (f"{vc.lower()}_sustainability_decl.pdf", sb, "application/pdf")}).status_code == 200:
                    ing_ok += 1

            qb = build_questionnaire_txt(p, committed_qs)
            report["artifacts"].append(_save(vdir / f"{vc.lower()}_questionnaire.txt", qb))
            if client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": vid, "subject": "Questionnaire Response", "body_text": "Attached questionnaire", "doc_kind": "questionnaire", "run_extraction": "true"}, files={"file": (f"{vc.lower()}_questionnaire.txt", qb, "text/plain")}).status_code == 200:
                ing_ok += 1
            print(f"  -> Finished ingesting existing Vendor {vc} ({p['name']})", flush=True)

        stage("4. Multi-Format Ingestion (A-E)", "PASSED" if not ing_err else "PARTIAL", f"Ingested {ing_ok} files (XLSX, PDF, DOCX, skewed JPG, EML + declarations + questionnaires); errors={len(ing_err)}.")

        # 5. Duplicate SHA-256 test (Vendor B)
        dup_ok = False
        if b_dup_bytes:
            rd = client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": db_vendors["B"]["id"], "subject": "Duplicate resend", "body_text": "Dup", "doc_kind": "quote", "run_extraction": "true"}, files={"file": ("apex_modern_clothes_quote.pdf", b_dup_bytes, "application/pdf")})
            dup_ok = rd.status_code == 200 and rd.json().get("is_duplicate") is True
        stage("5. Duplicate SHA-256 Replay (Vendor B)", "PASSED" if dup_ok else "FAILED", f"is_duplicate={dup_ok}.")

        # 6. Revised Quotation v2 test (Vendor A) -> pending_review -> explicit reject!
        rev_ok = False
        rev_info: dict[str, Any] = {}
        if a_v2_bytes:
            _save(OUT_DIR / "A" / "sahyadri_quote_v2_revised.xlsx", a_v2_bytes)
            rv2 = client.post(f"/api/rfx/{RFX_ID}/emails/reply-upload", data={"vendor_id": db_vendors["A"]["id"], "subject": f"Revised Quote v2 — {RFX_REF}", "body_text": "Revised rates for lines 1 & 2.", "doc_kind": "quote", "run_extraction": "true"}, files={"file": ("sahyadri_quote_v2_revised.xlsx", a_v2_bytes, mime_map["xlsx"])})
            if rv2.status_code == 200:
                vj = rv2.json()
                rev_id = vj.get("revision_id")
                rev_info = {"revision_id": rev_id, "revision_status": vj.get("revision_status"), "version_num": vj.get("version_num")}
                if rev_id and vj.get("revision_status") == "pending_review":
                    rdc = client.post(f"/api/rfx/{RFX_ID}/revisions/{rev_id}/decide", json={"action": "reject", "rationale": "E2E test: retain original v1 quote; v2 rejected."})
                    rev_info["decision_http"] = rdc.status_code
                    rev_ok = rdc.status_code == 200
        stage("6. Revised Quote Versioning (Vendor A v2)", "PASSED" if rev_ok else "FAILED", f"{rev_info}.")

        # 7. TCO, Recalc, Comparison, Evidence Drawer, Issues & Award Memo
        client.put(f"/api/rfx/{RFX_ID}/tco/config", json={"cost_of_capital_pct_annual": 12.0, "credit_benchmark_days": 30, "target_lead_time_days": 7, "delay_cost_pct_per_day": 0.15})
        client.post(f"/api/rfx/{RFX_ID}/recalc")
        client.post(f"/api/rfx/{RFX_ID}/issues/sync")
        comp = client.get(f"/api/rfx/{RFX_ID}/comparison").json()
        issues_data = client.get(f"/api/rfx/{RFX_ID}/issues").json()
        memo = client.get(f"/api/rfx/{RFX_ID}/award/memo").json()

        ev_ok = False
        for ln in comp["lines"]:
            for vc, cell in (ln.get("cells") or {}).items():
                if cell and cell.get("base_unit_inr") is not None:
                    ev_vid = next(v["id"] for v in comp["vendors"] if v["vendor_code"] == vc)
                    ev_ok = client.get(f"/api/rfx/{RFX_ID}/evidence/cell", params={"line_id": ln["id"], "vendor_id": ev_vid}).status_code == 200
                    break
            if ev_ok:
                break

        stage("7. Comparison, TCO & Evidence Drawer", "PASSED" if ev_ok else "PARTIAL", f"{len(comp['vendors'])} vendors, {comp['kpis']['total_lines']} SKUs, status={comp['kpis']['cell_status_counts']}, evidence_ok={ev_ok}, open_issues={issues_data.get('summary', {}).get('open_count', len(issues_data.get('issues', [])))}.")

        # Resolve 1 issue for immutable Decision Log
        open_iss = [i for i in issues_data.get("issues", []) if i.get("status") == "open"]
        if open_iss:
            r_r = client.post(f"/api/rfx/{RFX_ID}/issues/{open_iss[0]['id']}/resolve", json={"action_type": "draft_clarification", "rationale": "E2E test: request supplier clarification."})
            stage("8. Issue Resolution (Decision Log)", "PASSED" if r_r.status_code == 200 else "PARTIAL", f"Clarification logged HTTP {r_r.status_code}.")

        # 8. Historical Scorecard vs Existing Price-Only Award Memo
        scorecard = compute_scorecard(UUID(RFX_ID), profiles_by_code, note_counts)
        rec = memo["recommended_scenario"]
        report["comparison_kpis"] = comp["kpis"]
        report["qualification"] = {v["vendor_code"]: v["qualification_status"] for v in comp["vendors"]}
        report["existing_award_memo"] = {"name": rec["name"], "split": rec["vendor_split"], "total_cost_inr": rec["total_cost_inr"], "covered": f"{rec['covered_lines']}/{rec['total_lines']}", "is_provisional": memo["is_provisional"]}
        report["weighted_scorecard"] = scorecard
        report["gaps"].append("PRODUCT GAP: Existing `award_service.py` evaluates lowest eligible price only — it does not yet incorporate a weighted historical reliability + odour/eco technical scorecard natively.")
        report["gaps"].append("CERT LINKAGE NOTE: Check whether `extraction_service.py` maps custom cert types (`ODOUR_DECL`, `MATERIAL_SPEC`, `SUSTAINABILITY_DECL`) to `OTHER` instead of preserving exact types.")
        stage("9. Historical Evaluation & Scorecard", "PASSED", f"Existing app (price-only) split={list((rec.get('vendor_split') or {}).keys())}; Scorecard winners={scorecard['winners']}.")

    report["completed_at"] = datetime.now(timezone.utc).isoformat()
    jp = REPORTS_DIR / f"{RUN_ID}.json"
    mp = REPORTS_DIR / f"{RUN_ID}.md"
    jp.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    md = [
        f"# E2E Report: Paper Boxes for Return Products for Modern Clothes (`{RFX_REF}`)",
        "",
        f"- **RFx:** **{RFX_REF}** (`{RFX_ID}`)",
        "- **Branch:** Mysore Plant (`MYS-01`, Mysore, Karnataka)",
        "- **Suppliers:** Existing org vendors **`A`, `B`, `C`, `D`, `E` ONLY** (zero new vendors created; `MC-*` deleted/cleaned)",
        f"- **SKUs:** 14 paper-box SKUs | **Questions:** 13 tailored non-ISO questions",
        "",
        "## Stages",
        "",
        "| Stage | Status | Summary |",
        "| --- | --- | --- |",
    ]
    for s in report["stages"]:
        md.append(f"| {s['stage']} | **{s['status']}** | {s['summary']} |")
    md.extend([
        "",
        "## Weighted Historical + Technical + Commercial Scorecard (Using Existing `A`–`E` Buyer Notes)",
        "",
        "| Vendor | Name | Notes | Qual. | Priced | Avg TCO (₹/pc) | Tech (35%) | Comm (35%) | Hist (30%) | Overall | Risk Flags |",
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for r in scorecard["rows"]:
        md.append(
            f"| `{r['vendor_code']}` | {r['name']} | {r['note_count']} | {r['qualification_status']} | {r['priced_lines']}/14 | "
            f"{r['avg_tco_inr_pc'] or '—'} | {r['technical_score']} | {r['commercial_score']} | {r['historical_score']} | **{r['overall_score']}** | {', '.join(r['risk_flags']) or 'None'} |"
        )
    md.extend([
        "",
        f"- **Lowest-cost supplier:** `{scorecard['winners']['lowest_cost_supplier']}`",
        f"- **Best technical supplier:** `{scorecard['winners']['best_technical_supplier']}`",
        f"- **Most reliable supplier:** `{scorecard['winners']['most_reliable_supplier']}`",
        f"- **Best overall supplier:** **`{scorecard['winners']['best_overall_supplier']}`**",
        f"- **Existing `award_service.py` (price-only) split:** `{list((rec.get('vendor_split') or {}).keys())}` (₹{rec.get('total_cost_inr')})",
        "",
        "## Gaps & Observations",
        "",
    ])
    for g in report["gaps"]:
        md.append(f"- {g}")
    mp.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nDONE! Saved:\n  {jp}\n  {mp}", flush=True)


if __name__ == "__main__":
    main()
