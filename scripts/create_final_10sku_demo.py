"""Stage the final 10-SKU mixed packing material demo RFx in PostgreSQL & invoke QGenerator MCP.

STRICTLY NO INGESTION:
- Leaves all existing RFx records untouched.
- Creates one new Bangalore (BLR-01) 10-SKU RFx with 6 locked questions (Q1-Q5 mandatory, Q6 optional).
- Links all 10 existing org vendors (A-E + E2E-A-E2E-E).
- Locks questionnaire and generates 10 stubbed (fake SMTP) Outbox invitation emails.
- Verifies 0 inbound replies, 0 uploaded vendor documents, and 0 extracted/normalized values.
- Attempts Streamlit QGenerator MCP generation using the live RFx JSON and stores raw MCP output
  under `data/demo_runs/final-10sku-packing-blr/mcp_raw/` (without ingesting anything).
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn
from backend.app.services.comms_service import generate_vendor_rfx_emails
from backend.app.services.qgenerator_mcp_service import QGenGenerateRequest, QGeneratorMcpService
from backend.app.services.questionnaire_service import lock_questionnaire
from backend.app.services.rfx_copilot_service import approve_rfx
from backend.app.services.rfx_lifecycle_service import create_rfx

RUN_ID = "final-10sku-packing-blr"
IDEMPOTENCY_KEY = "final-10sku-packing-blr-demo-v1"
DEMO_OUT_DIR = ROOT / "data" / "demo_runs" / RUN_ID
VENDOR_CODES = ["A", "B", "C", "D", "E", "E2E-A", "E2E-B", "E2E-C", "E2E-D", "E2E-E"]

LINE_ITEMS: list[dict[str, Any]] = [
    {
        "line_number": 1,
        "item_code": "PKM-BOX-01",
        "description": "5-Ply Master Dispatch Carton (BC-Flute, 1-color flexo print)",
        "item_kind": "corrugated_box",
        "ply": 5,
        "length_mm": Decimal("500"),
        "width_mm": Decimal("400"),
        "height_mm": Decimal("350"),
        "thickness_mm": None,
        "dimension_spec": "500 x 400 x 350 mm",
        "flute_type": "BC",
        "gsm_spec_jsonb": {"outer": 150, "flute1": 120, "mid": 120, "flute2": 120, "inner": 150},
        "gsm_label": "150/120/120/120/150 GSM",
        "print_spec": "1-color black flexo",
        "is_printed": True,
        "is_die_cut": False,
        "nominal_weight_kg": Decimal("0.85"),
        "annual_qty": Decimal("45000"),
        "uom": "piece",
        "category_tags": ["corrugated_boxes", "paper_products"],
        "notes": "Standard RSC carton for outbound palletized dispatches to BLR-01.",
    },
    {
        "line_number": 2,
        "item_code": "PKM-BOX-02",
        "description": "3-Ply E-Commerce Mailer Box (E-Flute, Die-Cut, 2-color print)",
        "item_kind": "corrugated_box",
        "ply": 3,
        "length_mm": Decimal("300"),
        "width_mm": Decimal("220"),
        "height_mm": Decimal("110"),
        "thickness_mm": None,
        "dimension_spec": "300 x 220 x 110 mm",
        "flute_type": "E",
        "gsm_spec_jsonb": {"outer": 140, "flute": 120, "inner": 140},
        "gsm_label": "140/120/140 GSM",
        "print_spec": "2-color brand logo print",
        "is_printed": True,
        "is_die_cut": True,
        "nominal_weight_kg": None,  # Intentionally omitted to showcase RSC ±7% derived weight
        "annual_qty": Decimal("90000"),
        "uom": "piece",
        "category_tags": ["corrugated_boxes", "paper_products"],
        "notes": "Nominal weight not specified; vendors should confirm actual weight per piece.",
    },
    {
        "line_number": 3,
        "item_code": "PKM-BOX-03",
        "description": "7-Ply Heavy Export Pallet Carton (EB-Flute, Plain Kraft)",
        "item_kind": "corrugated_box",
        "ply": 7,
        "length_mm": Decimal("600"),
        "width_mm": Decimal("450"),
        "height_mm": Decimal("450"),
        "thickness_mm": None,
        "dimension_spec": "600 x 450 x 450 mm",
        "flute_type": "EB",
        "gsm_spec_jsonb": {"l1": 180, "f1": 140, "l2": 150, "f2": 140, "l3": 150, "f3": 140, "l4": 180},
        "gsm_label": "180/140/150/140/150/140/180 GSM",
        "print_spec": "Plain unprinted kraft",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": Decimal("1.75"),
        "annual_qty": Decimal("12000"),
        "uom": "piece",
        "category_tags": ["corrugated_boxes", "paper_products"],
        "notes": "Heavy-duty triple-wall export shipper rated for stacking up to 6 high.",
    },
    {
        "line_number": 4,
        "item_code": "PKM-BOX-04",
        "description": "3-Ply Inner Retail Carton (B-Flute, Unprinted)",
        "item_kind": "corrugated_box",
        "ply": 3,
        "length_mm": Decimal("240"),
        "width_mm": Decimal("180"),
        "height_mm": Decimal("150"),
        "thickness_mm": None,
        "dimension_spec": "240 x 180 x 150 mm",
        "flute_type": "B",
        "gsm_spec_jsonb": {"outer": 120, "flute": 100, "inner": 120},
        "gsm_label": "120/100/120 GSM",
        "print_spec": "Unprinted natural kraft",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": None,  # Intentionally omitted to showcase RSC ±7% derived weight
        "annual_qty": Decimal("60000"),
        "uom": "piece",
        "category_tags": ["corrugated_boxes", "paper_products"],
        "notes": "Inner carton for retail multipacks; nominal weight omitted.",
    },
    {
        "line_number": 5,
        "item_code": "PKM-TAP-05",
        "description": "BOPP Clear Acrylic Packaging Tape (48 mm x 100 m, 45 micron)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": Decimal("0.045"),
        "dimension_spec": "48 mm x 100 m (45 micron)",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "45 micron BOPP",
        "print_spec": "Clear transparent",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": None,
        "annual_qty": Decimal("36000"),
        "uom": "roll",
        "category_tags": ["packing_tape", "consumables"],
        "notes": "High-tack acrylic adhesive; 72 rolls/carton standard packing reference.",
    },
    {
        "line_number": 6,
        "item_code": "PKM-TAP-06",
        "description": "BOPP Printed Tamper-Evident Security Tape (72 mm x 65 m, 50 micron)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": Decimal("0.050"),
        "dimension_spec": "72 mm x 65 m (50 micron)",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "50 micron BOPP",
        "print_spec": "2-color red/black 'Handle With Care' print",
        "is_printed": True,
        "is_die_cut": False,
        "nominal_weight_kg": None,
        "annual_qty": Decimal("18000"),
        "uom": "roll",
        "category_tags": ["packing_tape", "consumables"],
        "notes": "Printed brand/security tape; confirm cylinder/plate charge if any.",
    },
    {
        "line_number": 7,
        "item_code": "PKM-FLM-07",
        "description": "LLDPE Hand Stretch Wrap Film Transparent (500 mm x 300 m, 23 micron)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": Decimal("0.023"),
        "dimension_spec": "500 mm x 300 m (23 micron, ~3.0 kg gross)",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "23 micron LLDPE",
        "print_spec": "Transparent",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": Decimal("3.0"),
        "annual_qty": Decimal("6000"),
        "uom": "roll",
        "category_tags": ["plastics", "stretch_film"],
        "notes": "3-inch paper core max 300 g; specify net film weight per roll.",
    },
    {
        "line_number": 8,
        "item_code": "PKM-STR-08",
        "description": "Semi-Auto Virgin PP Box Strapping Coil (12 mm x 0.8 mm, white)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": Decimal("0.8"),
        "dimension_spec": "12 mm width x 0.8 mm thickness (~8 kg/coil)",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "Virgin PP",
        "print_spec": "Plain white",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": None,
        "annual_qty": Decimal("4500"),
        "uom": "kg",
        "category_tags": ["plastics", "strapping"],
        "notes": "Quoted by kg net material weight; compatible with standard semi-auto machines.",
    },
    {
        "line_number": 9,
        "item_code": "PKM-BBL-09",
        "description": "2-Layer Air Bubble Wrap Roll (1 m x 100 m, 40 GSM LDPE)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": None,
        "dimension_spec": "1 m x 100 m (10 mm bubble, 40 GSM)",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "40 GSM LDPE",
        "print_spec": "Transparent",
        "is_printed": False,
        "is_die_cut": False,
        "nominal_weight_kg": None,
        "annual_qty": Decimal("3200"),
        "uom": "roll",
        "category_tags": ["plastics", "protective_packaging"],
        "notes": "Small-bubble cushioning roll for fragile e-commerce SKUs.",
    },
    {
        "line_number": 10,
        "item_code": "PKM-LBL-10",
        "description": "Direct Thermal Shipping Labels (4 x 6 in, 1,000 labels/roll)",
        "item_kind": "consumable",
        "ply": None,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "thickness_mm": None,
        "dimension_spec": "100 x 150 mm (4 x 6 in), 1,000 labels/roll",
        "flute_type": "",
        "gsm_spec_jsonb": {},
        "gsm_label": "Direct Thermal Top-Coated",
        "print_spec": "Blank white perforated",
        "is_printed": False,
        "is_die_cut": True,
        "nominal_weight_kg": None,
        "annual_qty": Decimal("8500"),
        "uom": "roll",
        "category_tags": ["paper_products", "labels"],
        "notes": "Permanent acrylic adhesive, moisture-resistant top coat, 3-inch core.",
    },
]

QUESTIONS: list[dict[str, Any]] = [
    {
        "q_num": 1,
        "category": "Product & Brand",
        "question_text": "State the brand / manufacturer name for each quoted product (SKU-wise if different).",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "q_num": 2,
        "category": "Source of Origin",
        "question_text": "State the source of origin (country and manufacturing state/city) for each quoted product.",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "q_num": 3,
        "category": "Returns Policy",
        "question_text": "Will returns of unused, defective, or transit-damaged packing materials be accepted? (Answer Yes/No and state any conditions.)",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "yes_no",
    },
    {
        "q_num": 4,
        "category": "Commercial Terms",
        "question_text": "Specify your payment and commercial terms (credit days, advance if any, GST basis, and freight/delivery responsibility).",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "q_num": 5,
        "category": "Logistics & MOQ",
        "question_text": "State standard lead time (calendar days to Bangalore BLR-01) and minimum order quantity (MOQ) per product.",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "q_num": 6,
        "category": "Warranty & Shelf-Life",
        "question_text": "Describe product shelf-life / warranty period and replacement SLA for damaged-in-transit deliveries.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
]


def _get_blr_office_id() -> UUID:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM org_offices WHERE office_code = 'BLR-01' AND deleted_at IS NULL AND is_active = TRUE LIMIT 1"
            )
            row = cur.fetchone()
            if not row:
                raise RuntimeError("BLR-01 default Bangalore office not found.")
            return row["id"]


def _get_vendors() -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, vendor_code, name, contact_name, email, city, state, origin_city, origin_state, default_currency, gstin "
                "FROM vendors WHERE vendor_code = ANY(%s) AND deleted_at IS NULL ORDER BY vendor_code",
                (VENDOR_CODES,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    found_codes = {r["vendor_code"] for r in rows}
    missing = set(VENDOR_CODES) - found_codes
    if missing:
        raise RuntimeError(f"Missing expected org vendors: {sorted(missing)}")
    return rows


def main() -> None:
    DEMO_OUT_DIR.mkdir(parents=True, exist_ok=True)
    blr_office_id = _get_blr_office_id()
    vendors = _get_vendors()

    rfx_payload, is_replay = create_rfx(
        title="Annual Mixed Packing Materials Supply — Bengaluru (10 SKUs)",
        buyer_contact="Procurement Team",
        buyer_email="procurement@samplecompany.example.com",
        category="Mixed Packing Materials",
        description=(
            "Annual rate contract for 10 packing material SKUs covering 3/5/7-ply corrugated boxes, "
            "BOPP clear & printed security tapes, LLDPE stretch film, virgin PP strapping, "
            "bubble wrap rolls, and direct thermal shipping labels for Bangalore HQ & Plant (BLR-01)."
        ),
        delivery_office_id=blr_office_id,
        incoterm_freight_basis="FOR Bangalore BLR-01 (freight clearly itemized if extra)",
        tax_treatment="GST extra as applicable (12% boxes / 18% tapes, film, strapping, bubble, labels)",
        payment_terms="Net 30 days from GRN",
        validity_days=45,
        contract_duration_months=12,
        seed_default_questionnaire=False,
        idempotency_key=IDEMPOTENCY_KEY,
        actor="buyer_demo_setup",
    )
    rfx_id = UUID(rfx_payload["id"])
    rfx_number = int(rfx_payload["rfx_number"])
    print(f"{'REUSED' if is_replay else 'CREATED'} RFx #{rfx_number} ({rfx_id})")

    # Populate 10 line items & 6 questionnaire items idempotently
    with get_conn() as conn:
        with conn.cursor() as cur:
            for item in LINE_ITEMS:
                cur.execute(
                    """
                    INSERT INTO rfx_line_items (
                        rfx_id, line_number, item_code, description, item_kind,
                        ply, length_mm, width_mm, height_mm, thickness_mm, dimension_spec,
                        flute_type, gsm_spec_jsonb, gsm_label, print_spec, is_printed, is_die_cut,
                        nominal_weight_kg, annual_qty, uom, category_tags_jsonb, notes, active
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s::jsonb, %s, %s, %s, %s,
                        %s, %s, %s, %s::jsonb, %s, TRUE
                    )
                    ON CONFLICT (rfx_id, item_code) DO NOTHING
                    """,
                    (
                        rfx_id,
                        item["line_number"],
                        item["item_code"],
                        item["description"],
                        item["item_kind"],
                        item["ply"],
                        item["length_mm"],
                        item["width_mm"],
                        item["height_mm"],
                        item["thickness_mm"],
                        item["dimension_spec"],
                        item["flute_type"],
                        json.dumps(item["gsm_spec_jsonb"]),
                        item["gsm_label"],
                        item["print_spec"],
                        item["is_printed"],
                        item["is_die_cut"],
                        item["nominal_weight_kg"],
                        item["annual_qty"],
                        item["uom"],
                        json.dumps(item["category_tags"]),
                        item["notes"],
                    ),
                )

            for q in QUESTIONS:
                cur.execute(
                    """
                    INSERT INTO questionnaire_questions (
                        rfx_id, q_num, category, question_text, is_mandatory,
                        requires_attachment, required_cert_type, expected_answer_type
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (rfx_id, q_num) DO NOTHING
                    """,
                    (
                        rfx_id,
                        q["q_num"],
                        q["category"],
                        q["question_text"],
                        q["is_mandatory"],
                        q["requires_attachment"],
                        q["required_cert_type"],
                        q["expected_answer_type"],
                    ),
                )

            # Link all 10 existing org vendors
            for v in vendors:
                cur.execute(
                    """
                    INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status, qualification_status)
                    VALUES (%s, %s, 'pending', 'pending_review')
                    ON CONFLICT (rfx_id, vendor_id) DO UPDATE SET deleted_at = NULL, updated_at = NOW()
                    """,
                    (rfx_id, v["id"]),
                )

    # Approve RFx (version 1) if still draft
    if rfx_payload["status"] == "draft":
        app_res = approve_rfx(rfx_id, "Approved 10-SKU mixed packing material demo RFx with 6-question commercial/origin/returns questionnaire.")
        print("APPROVED:", app_res)

    # Lock questionnaire durably & trigger fake-SMTP stubbed Outbox emails to all 10 vendors
    lock_info = lock_questionnaire(rfx_id, actor="buyer_demo_setup")
    print("QUESTIONNAIRE LOCK:", lock_info)
    created_emails = generate_vendor_rfx_emails(rfx_id)
    print(f"OUTBOX EMAILS CREATED (STUBBED / FAKE SMTP): {len(created_emails)}")
    for e in created_emails:
        print(f"  - [{e['vendor_code']}] {e['subject']}")

    # Strict cleanliness audit: ensure ZERO vendor ingestion
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            counts: dict[str, int] = {}
            for label, sql in [
                ("line_items", "SELECT COUNT(*) AS c FROM rfx_line_items WHERE rfx_id=%s AND deleted_at IS NULL"),
                ("questions", "SELECT COUNT(*) AS c FROM questionnaire_questions WHERE rfx_id=%s AND deleted_at IS NULL"),
                ("linked_vendors", "SELECT COUNT(*) AS c FROM rfx_vendors WHERE rfx_id=%s AND deleted_at IS NULL"),
                ("outbound_emails", "SELECT COUNT(*) AS c FROM emails WHERE rfx_id=%s AND direction='outbound' AND deleted_at IS NULL"),
                ("inbound_emails", "SELECT COUNT(*) AS c FROM emails WHERE rfx_id=%s AND direction='inbound' AND deleted_at IS NULL"),
                ("documents", "SELECT COUNT(*) AS c FROM documents WHERE rfx_id=%s AND deleted_at IS NULL"),
                ("extracted_values", "SELECT COUNT(*) AS c FROM extracted_values WHERE rfx_id=%s AND deleted_at IS NULL"),
                ("normalized_values", "SELECT COUNT(*) AS c FROM normalized_values WHERE rfx_id=%s AND deleted_at IS NULL"),
            ]:
                cur.execute(sql, (rfx_id,))
                counts[label] = int(cur.fetchone()["c"])
    print("DB COUNTS AUDIT:", json.dumps(counts, indent=2))
    assert counts["inbound_emails"] == 0, "Expected 0 inbound emails!"
    assert counts["documents"] == 0, "Expected 0 ingested documents!"
    assert counts["extracted_values"] == 0, "Expected 0 extracted values!"
    assert counts["normalized_values"] == 0, "Expected 0 normalized values!"

    # Save metadata snapshot for packet builder + demo script
    meta = {
        "run_id": RUN_ID,
        "rfx_id": str(rfx_id),
        "rfx_number": rfx_number,
        "display_ref": f"RFx #{rfx_number}",
        "title": "Annual Mixed Packing Materials Supply — Bengaluru (10 SKUs)",
        "delivery_office": "Bangalore HQ & Plant (BLR-01, Karnataka, IN)",
        "fx_usd_inr": "95.00",
        "fx_eur_inr": "100.00",
        "counts": counts,
        "vendors": [{k: str(v) if isinstance(v, UUID) else v for k, v in row.items()} for row in vendors],
        "line_items": [
            {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in item.items()
            }
            for item in LINE_ITEMS
        ],
        "questions": QUESTIONS,
        "mcp_run": None,
    }

    # Attempt Streamlit QGenerator MCP generation (output saved separately to mcp_raw/, NEVER ingested)
    print("\nCalling Streamlit QGenerator MCP (separate raw output)...")
    try:
        mcp_req = QGenGenerateRequest(
            test_run_id=f"{RUN_ID}-mcp",
            rfx_id=rfx_id,
            category="Corrugated Packaging",
            office_label_contains="Bangalore",
            sku_count="10",
            feedback_prompt=(
                "10 mixed packing material SKUs (boxes, BOPP tape, stretch film, PP strapping, bubble wrap, thermal labels). "
                "Include 10 vendors with photo-only minimal responses, missing items, duplicate/repeated lines, USD/EUR FX, bundle ambiguity, "
                "GST-inclusive back-out, and prompt injection."
            ),
            num_vendors=10,
            vendor_source="Generate Brand-New Vendors",
            edge_profile="Balanced (Recommended)",
            packet_mix_mode="Specify Output Types",
            selected_packets=[
                "Standard 4-Tab Excel",
                "Messy Excel + Email",
                "Clean PDF + Certs",
                "Clean Inline Email",
                "Old-School Bad Email + Images",
                "Rate Card PDF + Photo",
                "Word Prose + Addendum",
                "Combo (Email+XLSX+PDF+DOCX+Img)",
            ],
            image_quality="Combo (Clean + Bad Pages)",
            include_adversarial=True,
            include_answer_key=True,
            usd_to_inr_rate=95.0,
            use_ai_if_available=True,
            download_answer_key_zip=True,
            download_complete_zip=True,
        )
        mcp_res = QGeneratorMcpService().generate_vendor_package(mcp_req)
        # Check whether MCP preserved PKM-* SKUs or fell back to fresh SKUs
        pkm_hits = 0
        sample_names: list[str] = []
        for art in mcp_res.artifacts[:40]:
            sample_names.append(art.relative_path)
            if art.extension in ("json", "txt", "eml", "csv", "md"):
                try:
                    txt = Path(art.local_path).read_text(encoding="utf-8", errors="ignore")
                    if "PKM-BOX-01" in txt:
                        pkm_hits += 1
                except OSError:
                    pass
        meta["mcp_run"] = {
            "status": "succeeded",
            "session_id": mcp_res.session_id,
            "ai_enabled": mcp_res.ai_enabled,
            "auth_mode": mcp_res.auth_mode,
            "output_dir": mcp_res.output_dir,
            "artifact_count": len(mcp_res.artifacts),
            "bundles_downloaded": list(mcp_res.bundles_downloaded.keys()),
            "warnings": mcp_res.warnings,
            "pkm_sku_hits_in_sample": pkm_hits,
            "sample_artifacts": sample_names[:15],
        }
        print(f"MCP DONE: {len(mcp_res.artifacts)} artifacts, pkm_sku_hits={pkm_hits}, ai_enabled={mcp_res.ai_enabled}")
    except Exception as exc:
        meta["mcp_run"] = {"status": "failed", "error": str(exc)}
        print(f"MCP FAILED (continuing with aligned local 10-SKU packet build): {exc}")

    meta_path = DEMO_OUT_DIR / "rfx_metadata.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"\nSaved metadata to {meta_path}")


if __name__ == "__main__":
    main()
