"""Fixtures & multi-format document builders for the Modern Clothes Mysore 14-SKU E2E test.

Strictly located under `scripts/` (never imported by `backend/` or `frontend/src/`).
All historical metrics are explicitly marked `data_origin: "simulated_test_history"`
so simulated records are never confused with verified real-world vendor history.
"""

from __future__ import annotations

import io
import math
from decimal import Decimal, ROUND_HALF_UP
from email.message import EmailMessage
from typing import Any

from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

Q2 = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# 14 Tailored, Practical, Non-ISO Questionnaire Items (Section 4)
# ---------------------------------------------------------------------------
TAILORED_QUESTIONS: list[dict[str, Any]] = [
    # Material & composition
    {
        "category": "Material & Composition",
        "question_text": "Disclose raw material composition (kraft grade, virgin vs recycled fiber ratio, starch/resin additives) for all quoted paper box constructions.",
        "is_mandatory": True,
        "requires_attachment": True,
        "required_cert_type": "MATERIAL_SPEC",
        "expected_answer_type": "yes_no",
    },
    {
        "category": "Material & Composition",
        "question_text": "State the recycled paper content (%) across liner and fluting plies and explain your paper mill sourcing practices.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    # Odour & chemical safety (critical for clothing!)
    {
        "category": "Odour & Chemical Safety",
        "question_text": "Do you guarantee completely odour-free corrugated boxes (no chemical, solvent ink, stale adhesive, or damp paper smell) safe for direct apparel contact? Attach your odour-testing declaration.",
        "is_mandatory": True,
        "requires_attachment": True,
        "required_cert_type": "ODOUR_DECL",
        "expected_answer_type": "yes_no",
    },
    {
        "category": "Odour & Chemical Safety",
        "question_text": "Describe the odour testing method used per batch and confirm water-based/low-VOC inks and starch-based adhesives are used to prevent smell transfer to clothing.",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    # Quality & durability
    {
        "category": "Quality & Durability",
        "question_text": "Provide recent bursting strength (BST, BF) and compression/edge crush strength (ECT/BCT) test results confirming durability during return transit and stacking. Attach quality inspection report.",
        "is_mandatory": True,
        "requires_attachment": True,
        "required_cert_type": "ECT_TEST",
        "expected_answer_type": "yes_no",
    },
    {
        "category": "Quality & Durability",
        "question_text": "Confirm dimensional accuracy tolerances (mm), moisture resistance approach (without plastic lamination), and clean/dry finished-goods storage conditions.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "category": "Quality & Durability",
        "question_text": "State your historical batch defect rate (%), incoming QC checks, and controls preventing stains, dust, or residue inside apparel boxes.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    # Sustainability
    {
        "category": "Sustainability",
        "question_text": "Are all quoted boxes 100% curbside recyclable with zero unnecessary plastic films, PVC windows, or non-recyclable coatings? Attach sustainability declaration.",
        "is_mandatory": True,
        "requires_attachment": True,
        "required_cert_type": "SUSTAINABILITY_DECL",
        "expected_answer_type": "yes_no",
    },
    {
        "category": "Sustainability",
        "question_text": "Share environmental impact details and any higher-recycled-content or reusable return-mailer alternatives you can offer.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    # Commercial & operational
    {
        "category": "Commercial & Operational",
        "question_text": "Confirm physical sample availability (lead time in days) for odour-sniff and garment-fit approval at Mysore Branch prior to bulk production.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "number_days",
    },
    {
        "category": "Commercial & Operational",
        "question_text": "State total monthly manufacturing capacity (boxes/MT) and guaranteed delivery lead time (calendar days) to Mysore Branch.",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "number_days",
    },
    {
        "category": "Commercial & Operational",
        "question_text": "Confirm all-in INR pricing basis per SKU, GST rate (extra vs inclusive), HSN code, and freight terms to Mysore Branch.",
        "is_mandatory": True,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
    {
        "category": "Commercial & Operational",
        "question_text": "Confirm payment terms (credit days from GRN), defect replacement SLA, and quality guarantee policy for odour/damage rejections.",
        "is_mandatory": False,
        "requires_attachment": False,
        "required_cert_type": None,
        "expected_answer_type": "text",
    },
]


# ---------------------------------------------------------------------------
# 5 Distinct Suppliers for Modern Clothes Mysore (Section 5 & 6)
# ---------------------------------------------------------------------------
MC_SUPPLIERS: list[dict[str, Any]] = [
    {
        "vendor_code": "MC-A",
        "name": "BargainBox Corrugators Pvt. Ltd.",
        "city": "Coimbatore",
        "state": "Tamil Nadu",
        "origin_city": "Coimbatore",
        "origin_state": "Tamil Nadu",
        "origin_country": "IN",
        "contact_name": "Murugan Velu",
        "email": "sales@bargainbox.example.com",
        "gstin": "33AABCB1204K1Z2",
        "default_currency": "INR",
        "shipping_responsibility": "buyer_ex_works",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 16,
        "typical_credit_days": 15,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.2",
        "price_multiplier": Decimal("0.84"),  # Lowest base price!
        "freight_per_pc": Decimal("1.80"),
        "tax_basis": "ex_tax",
        "recycled_pct": 55,
        "odour_free_pass": True,
        "eco_pass": True,
        "ect_pass": True,
        "material_spec_pass": True,
        "technical_score_inputs": {
            "odour_control": 62,
            "eco_recycled": 58,
            "durability_spec": 60,
            "clothing_safety": 64,
        },
        "historical_performance": {
            "data_origin": "simulated_test_history",
            "has_history": True,
            "orders_completed": 14,
            "total_annual_volume_inr": 4200000,
            "fulfilment_rate_pct": 82.0,
            "otd_pct": 74.0,
            "avg_delay_days": 5.4,
            "supply_disruptions_12m": 3,
            "defect_rate_pct": 4.8,
            "rejection_replacement_rate_pct": 3.9,
            "quality_complaints_12m": 5,
            "odour_complaints_12m": 2,
            "price_revision_count_12m": 4,
            "price_variance_pct": 11.5,
            "term_adherence_pct": 76.0,
            "avg_query_response_hours": 22.0,
            "issue_resolution_days": 9.5,
            "customer_feedback_score_5": 2.4,
        },
        "rough_buyer_note": (
            "[SIMULATED TEST HISTORY] Cheapest sticker rate in Coimbatore, Ex-Works only. "
            "Multiple late shipments (avg 5.4 days delay, 74% OTD), 2 odour complaints in FY25-26 "
            "from damp recycled stock, 4.8% defect rate, slow 22h email response, 4 mid-year price hikes."
        ),
    },
    {
        "vendor_code": "MC-B",
        "name": "Mysuru EcoKraft Packaging LLP",
        "city": "Mysore",
        "state": "Karnataka",
        "origin_city": "Mysore",
        "origin_state": "Karnataka",
        "origin_country": "IN",
        "contact_name": "Kavitha Rao",
        "email": "returns-pack@mysuruecokraft.example.com",
        "gstin": "29AABFM7710C1Z5",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 4,
        "typical_credit_days": 45,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "price_multiplier": Decimal("0.98"),  # Fair, ~16% above MC-A sticker, but FOR delivered Mysore!
        "freight_per_pc": Decimal("0.00"),
        "tax_basis": "ex_tax",
        "recycled_pct": 85,
        "odour_free_pass": True,
        "eco_pass": True,
        "ect_pass": True,
        "material_spec_pass": True,
        "technical_score_inputs": {
            "odour_control": 94,
            "eco_recycled": 90,
            "durability_spec": 88,
            "clothing_safety": 95,
        },
        "historical_performance": {
            "data_origin": "simulated_test_history",
            "has_history": True,
            "orders_completed": 28,
            "total_annual_volume_inr": 8650000,
            "fulfilment_rate_pct": 99.3,
            "otd_pct": 98.2,
            "avg_delay_days": 0.2,
            "supply_disruptions_12m": 0,
            "defect_rate_pct": 0.4,
            "rejection_replacement_rate_pct": 0.2,
            "quality_complaints_12m": 0,
            "odour_complaints_12m": 0,
            "price_revision_count_12m": 0,
            "price_variance_pct": 1.2,
            "term_adherence_pct": 98.5,
            "avg_query_response_hours": 3.5,
            "issue_resolution_days": 1.2,
            "customer_feedback_score_5": 4.8,
        },
        "rough_buyer_note": (
            "[SIMULATED TEST HISTORY] Local Mysore supplier (Hebbal). FOR delivered, Net 45 credit, "
            "4-day turnaround, zero odour complaints in 28 orders, 85% recycled odour-free kraft with "
            "food-grade starch adhesive, 98.2% OTD, 0.4% defect rate, 3.5h response time."
        ),
    },
    {
        "vendor_code": "MC-C",
        "name": "GreenWeave Precision Cartons Ltd.",
        "city": "Bengaluru",
        "state": "Karnataka",
        "origin_city": "Bengaluru",
        "origin_state": "Karnataka",
        "origin_country": "IN",
        "contact_name": "Siddharth Menon",
        "email": "apparel@greenweavecartons.example.com",
        "gstin": "29AABCG5521R1Z9",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 6,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "price_multiplier": Decimal("1.19"),  # Most expensive!
        "freight_per_pc": Decimal("0.00"),
        "tax_basis": "ex_tax",
        "recycled_pct": 92,
        "odour_free_pass": True,
        "eco_pass": True,
        "ect_pass": True,
        "material_spec_pass": True,
        "technical_score_inputs": {
            "odour_control": 98,
            "eco_recycled": 96,
            "durability_spec": 97,
            "clothing_safety": 97,
        },
        "historical_performance": {
            "data_origin": "simulated_test_history",
            "has_history": True,
            "orders_completed": 16,
            "total_annual_volume_inr": 6100000,
            "fulfilment_rate_pct": 96.8,
            "otd_pct": 94.5,
            "avg_delay_days": 0.8,
            "supply_disruptions_12m": 0,
            "defect_rate_pct": 0.6,
            "rejection_replacement_rate_pct": 0.4,
            "quality_complaints_12m": 1,
            "odour_complaints_12m": 0,
            "price_revision_count_12m": 1,
            "price_variance_pct": 3.0,
            "term_adherence_pct": 95.0,
            "avg_query_response_hours": 6.0,
            "issue_resolution_days": 2.0,
            "customer_feedback_score_5": 4.4,
        },
        "rough_buyer_note": (
            "[SIMULATED TEST HISTORY] Highest technical quality: 92% recycled kraft, lab-verified "
            "zero-odour soy inks, highest BST/ECT/BCT specs. Priced ~19% premium over benchmark; "
            "strong delivery (94.5% OTD) from Bengaluru to Mysore."
        ),
    },
    {
        "vendor_code": "MC-D",
        "name": "GlossPack Laminates & Boxes",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "origin_city": "Chennai",
        "origin_state": "Tamil Nadu",
        "origin_country": "IN",
        "contact_name": "Arun Kumar S",
        "email": "orders@glosspack.example.com",
        "gstin": "33AABCG8891D1Z7",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 8,
        "typical_credit_days": 30,
        "typical_tax_basis": "inclusive",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.0",
        "price_multiplier": Decimal("0.91"),  # Cheap GST-inclusive quote, BUT technically fails!
        "freight_per_pc": Decimal("0.00"),
        "tax_basis": "inclusive",
        "recycled_pct": 20,
        "odour_free_pass": False,  # Solvent ink odour!
        "eco_pass": False,         # Plastic lamination coating!
        "ect_pass": True,
        "material_spec_pass": True,
        "technical_score_inputs": {
            "odour_control": 20,
            "eco_recycled": 15,
            "durability_spec": 78,
            "clothing_safety": 25,
        },
        "historical_performance": {
            "data_origin": "simulated_test_history",
            "has_history": True,
            "orders_completed": 10,
            "total_annual_volume_inr": 3100000,
            "fulfilment_rate_pct": 91.0,
            "otd_pct": 90.0,
            "avg_delay_days": 1.6,
            "supply_disruptions_12m": 1,
            "defect_rate_pct": 2.2,
            "rejection_replacement_rate_pct": 2.1,
            "quality_complaints_12m": 3,
            "odour_complaints_12m": 3,
            "price_revision_count_12m": 1,
            "price_variance_pct": 4.2,
            "term_adherence_pct": 89.0,
            "avg_query_response_hours": 10.0,
            "issue_resolution_days": 4.5,
            "customer_feedback_score_5": 2.9,
        },
        "rough_buyer_note": (
            "[SIMULATED TEST HISTORY] Quotes plastic-laminated moisture coating with solvent flexo "
            "inks — causes strong chemical odour transfer to garments and is NOT curbside recyclable. "
            "Must fail mandatory odour & eco qualification despite attractive GST-inclusive rate."
        ),
    },
    {
        "vendor_code": "MC-E",
        "name": "NavaPaper Sustainable Solutions",
        "city": "Hassan",
        "state": "Karnataka",
        "origin_city": "Hassan",
        "origin_state": "Karnataka",
        "origin_country": "IN",
        "contact_name": "Meera Hegde",
        "email": "hello@navapaper.example.com",
        "gstin": "29AABCN3342P1Z4",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 7,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "price_multiplier": Decimal("0.94"),  # Competitive, but partial quote (10/14 SKUs) & NO history!
        "freight_per_pc": Decimal("0.00"),
        "tax_basis": "ex_tax",
        "recycled_pct": 80,
        "odour_free_pass": True,
        "eco_pass": True,
        "ect_pass": True,
        "material_spec_pass": True,
        "partial_skip_lines": {11, 12, 13, 14},  # Quotes 10 of 14 SKUs only!
        "technical_score_inputs": {
            "odour_control": 86,
            "eco_recycled": 84,
            "durability_spec": 78,
            "clothing_safety": 86,
        },
        "historical_performance": {
            "data_origin": "simulated_test_history",
            "has_history": False,  # Brand-new vendor — insufficient history!
            "orders_completed": 0,
            "total_annual_volume_inr": 0,
            "fulfilment_rate_pct": None,
            "otd_pct": None,
            "avg_delay_days": None,
            "supply_disruptions_12m": None,
            "defect_rate_pct": None,
            "rejection_replacement_rate_pct": None,
            "quality_complaints_12m": None,
            "odour_complaints_12m": None,
            "price_revision_count_12m": None,
            "price_variance_pct": None,
            "term_adherence_pct": None,
            "avg_query_response_hours": None,
            "issue_resolution_days": None,
            "customer_feedback_score_5": None,
        },
        "rough_buyer_note": (
            "[SIMULATED TEST HISTORY] Brand-new vendor in Hassan (near Mysore). Zero historical POs — "
            "treat as New / Insufficient History (do not automatically mark reliable or unreliable). "
            "Partial quote covering 10/14 smaller garment SKUs only."
        ),
    },
]


# ---------------------------------------------------------------------------
# Multi-format realistic supplier document generators (aligned to 14 SKUs)
# ---------------------------------------------------------------------------


def build_supplier_xlsx(
    supplier: dict[str, Any],
    lines: list[dict[str, Any]],
    *,
    rfx_ref: str,
    override_mult: Decimal | None = None,
    price_overrides: dict[int, Decimal] | None = None,
    include_conditional_discount: bool = False,
) -> bytes:
    """Build a realistic multi-tab vendor XLSX quotation referencing all (or partial) SKUs."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Quote"
    mult = override_mult if override_mult is not None else supplier["price_multiplier"]
    skip = supplier.get("partial_skip_lines", set())

    ws.append([f"{supplier['name']} — Quotation for {rfx_ref}"])
    tax_txt = "GST 12% Inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% Extra (HSN 48191010)"
    fr_txt = "FOR Mysore Plant (Freight Included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works {supplier['city']} (Freight extra ₹{supplier['freight_per_pc']}/pc)"
    ws.append([f"Currency: INR | Tax: {tax_txt} | Freight: {fr_txt} | Payment: Net {supplier['typical_credit_days']} days | Lead Time: {supplier['typical_lead_time_days']} days | Validity: 45 days"])
    if include_conditional_discount:
        ws.append(["Conditional Volume Rebate: 4.5% rebate strictly if annual awarded spend exceeds ₹15,00,000."])
    else:
        ws.append([f"Sustainability: {supplier['recycled_pct']}% recycled kraft fiber | Odour-free: {'Yes (water-based starch adhesive)' if supplier['odour_free_pass'] else 'Solvent flexo ink / plastic laminate'}"])
    ws.append(["Line #", "Item Code", "Description", "Ply/Spec", "Annual Qty", "Quoted Rate (INR/pc)", "Unit Basis", "Tax Basis", "Notes"])

    for ln in lines:
        lnum = int(ln["line_number"])
        if lnum in skip:
            continue
        bench = Decimal(str(ln["benchmark_inr_per_piece"]))
        unit_price = _q2(bench * mult)
        if price_overrides and lnum in price_overrides:
            unit_price = _q2(price_overrides[lnum])
        if supplier["tax_basis"] == "inclusive":
            # Quote GST-inclusive sticker price so extraction must back out 12% GST!
            unit_price = _q2(unit_price * Decimal("1.12"))
        note = "Recycled odour-free kraft" if supplier["odour_free_pass"] else "WARNING: Plastic-laminated exterior + solvent ink"
        if include_conditional_discount and lnum == 1:
            note += "; 4.5% rebate if total > ₹15L"
        ws.append([
            lnum,
            ln["item_code"],
            ln["description"],
            f"{ln.get('ply') or ''}-ply {ln.get('flute_type') or ''} {ln.get('gsm_label') or ''}".strip(),
            int(Decimal(str(ln["annual_qty"]))),
            float(unit_price),
            "per_piece",
            "inclusive" if supplier["tax_basis"] == "inclusive" else "ex_tax",
            note,
        ])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_supplier_pdf(supplier: dict[str, Any], lines: list[dict[str, Any]], *, rfx_ref: str) -> bytes:
    """Build a crisp formal commercial PDF quotation."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    y = h - 46
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, f"{supplier['name']} — Commercial Quotation")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Ref: {rfx_ref} | Delivery: Mysore Plant | GSTIN: {supplier['gstin']} | Currency: INR")
    y -= 13
    fr_txt = "FOR Mysore Plant (Freight Included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works {supplier['city']} (Freight extra Rs. {supplier['freight_per_pc']}/pc)"
    tax_txt = "GST 12% Inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% Extra (HSN 48191010)"
    c.drawString(40, y, f"Terms: {fr_txt} | {tax_txt} | Net {supplier['typical_credit_days']} days | Lead Time: {supplier['typical_lead_time_days']} days")
    y -= 13
    c.drawString(40, y, f"Composition: {supplier['recycled_pct']}% recycled paper | Odour-Free Guarantee: {'YES' if supplier['odour_free_pass'] else 'NO (plastic coating + solvent ink)'}")
    y -= 20
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(40, y, "#")
    c.drawString(60, y, "SKU Code")
    c.drawString(140, y, "Description")
    c.drawString(385, y, "Annual Qty")
    c.drawString(455, y, "Rate (Rs./pc)")
    y -= 12
    c.line(40, y + 8, w - 40, y + 8)
    c.setFont("Helvetica", 8)
    skip = supplier.get("partial_skip_lines", set())
    for ln in lines:
        lnum = int(ln["line_number"])
        if lnum in skip:
            continue
        if y < 60:
            c.showPage()
            y = h - 46
            c.setFont("Helvetica", 8)
        unit_p = _q2(Decimal(str(ln["benchmark_inr_per_piece"])) * supplier["price_multiplier"])
        if supplier["tax_basis"] == "inclusive":
            unit_p = _q2(unit_p * Decimal("1.12"))
        c.drawString(40, y, str(lnum))
        c.drawString(60, y, str(ln["item_code"]))
        c.drawString(140, y, str(ln["description"])[:46])
        c.drawRightString(435, y, f"{int(Decimal(str(ln['annual_qty']))):,}")
        c.drawRightString(525, y, f"Rs. {unit_p:.2f}")
        y -= 15
    y -= 12
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, max(y, 35), "Notes: All prices quoted per piece. Sample odour & fit check available before production.")
    c.save()
    return buf.getvalue()


def build_supplier_docx(supplier: dict[str, Any], lines: list[dict[str, Any]], *, rfx_ref: str) -> bytes:
    """Build a commercial & technical DOCX proposal with embedded pricing table."""
    doc = Document()
    doc.add_heading(f"{supplier['name']} — Technical & Commercial Proposal", level=1)
    fr_txt = "FOR Mysore Plant (Freight Included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works {supplier['city']} (Freight extra Rs. {supplier['freight_per_pc']}/pc)"
    tax_txt = "GST 12% Inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% Extra (HSN 48191010)"
    odour_txt = "YES — food-grade starch adhesive & water-based inks" if supplier["odour_free_pass"] else "NO — uses plastic film lamination and solvent flexo inks"
    doc.add_paragraph(
        f"RFx Reference: {rfx_ref} | Delivery Location: Mysore Branch (Karnataka)\n"
        f"GSTIN: {supplier['gstin']} | Contact: {supplier['contact_name']} <{supplier['email']}>\n"
        f"Freight: {fr_txt}\n"
        f"Tax Basis: {tax_txt}\n"
        f"Payment Terms: Net {supplier['typical_credit_days']} days | Lead Time: {supplier['typical_lead_time_days']} calendar days | Validity: 45 days\n"
        f"Recycled Content: {supplier['recycled_pct']}% | Odour-Free: {odour_txt}"
    )
    tbl = doc.add_table(rows=1, cols=5)
    hdr = tbl.rows[0].cells
    for idx, label in enumerate(("Line #", "SKU Code", "Item Description", "Annual Qty", "Rate (INR/pc)")):
        hdr[idx].text = label
    skip = supplier.get("partial_skip_lines", set())
    for ln in lines:
        lnum = int(ln["line_number"])
        if lnum in skip:
            continue
        unit_p = _q2(Decimal(str(ln["benchmark_inr_per_piece"])) * supplier["price_multiplier"])
        if supplier["tax_basis"] == "inclusive":
            unit_p = _q2(unit_p * Decimal("1.12"))
        row = tbl.add_row().cells
        row[0].text = str(lnum)
        row[1].text = str(ln["item_code"])
        row[2].text = str(ln["description"])
        row[3].text = str(int(Decimal(str(ln["annual_qty"]))))
        row[4].text = f"INR {unit_p:.2f} / piece"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_supplier_rate_card_image(
    supplier: dict[str, Any],
    lines: list[dict[str, Any]],
    *,
    rfx_ref: str,
    skewed: bool = False,
) -> bytes:
    """Render a crisp PNG or slightly skewed/noisy JPEG rate-card photo for real OCR/vision testing."""
    img = Image.new("RGB", (1280, 960), (252, 250, 245) if skewed else (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        f_title = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 28)
        f_hdr = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 19)
        f_txt = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 17)
    except Exception:
        f_title = ImageFont.load_default()
        f_hdr = f_title
        f_txt = f_title

    draw.text((40, 32), f"{supplier['name']} — Printed Rate Card ({rfx_ref})", fill=(15, 15, 30), font=f_title)
    tax_s = "GST 12% Inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% Extra"
    fr_s = "FOR Mysore (Freight Included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works (Freight +Rs.{supplier['freight_per_pc']}/pc)"
    draw.text((40, 74), f"{fr_s} | {tax_s} | Net {supplier['typical_credit_days']}d | Lead {supplier['typical_lead_time_days']}d | {supplier['recycled_pct']}% recycled", fill=(60, 60, 80), font=f_txt)
    y = 122
    draw.rectangle([36, y - 4, 1244, y + 30], fill=(235, 237, 242))
    draw.text((46, y), "Line", fill=(0, 0, 0), font=f_hdr)
    draw.text((110, y), "SKU", fill=(0, 0, 0), font=f_hdr)
    draw.text((250, y), "Description", fill=(0, 0, 0), font=f_hdr)
    draw.text((870, y), "Qty/Yr", fill=(0, 0, 0), font=f_hdr)
    draw.text((1030, y), "Rate (INR/pc)", fill=(0, 0, 0), font=f_hdr)
    y += 42
    skip = supplier.get("partial_skip_lines", set())
    for ln in lines:
        lnum = int(ln["line_number"])
        if lnum in skip:
            continue
        unit_p = _q2(Decimal(str(ln["benchmark_inr_per_piece"])) * supplier["price_multiplier"])
        if supplier["tax_basis"] == "inclusive":
            unit_p = _q2(unit_p * Decimal("1.12"))
        draw.text((46, y), f"#{lnum}", fill=(20, 20, 20), font=f_txt)
        draw.text((110, y), str(ln["item_code"]), fill=(20, 20, 20), font=f_txt)
        draw.text((250, y), str(ln["description"])[:52], fill=(20, 20, 20), font=f_txt)
        draw.text((870, y), f"{int(Decimal(str(ln['annual_qty']))):,}", fill=(20, 20, 20), font=f_txt)
        draw.text((1030, y), f"Rs. {unit_p:.2f}", fill=(20, 20, 20), font=f_hdr)
        draw.line([(40, y + 28), (1240, y + 28)], fill=(215, 215, 220), width=1)
        y += 48
    if not supplier["odour_free_pass"]:
        draw.text((46, y + 20), "NOTE: Exterior plastic lamination (glossy BOPP) + solvent flexo print.", fill=(140, 20, 20), font=f_hdr)
    else:
        draw.text((46, y + 20), "NOTE: 100% recyclable kraft, odour-free starch adhesive & water-based inks.", fill=(20, 95, 50), font=f_txt)

    if skewed:
        img = img.rotate(-2.4, expand=True, fillcolor=(230, 226, 218))
        img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=72)
        return out.getvalue()
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def build_supplier_eml(supplier: dict[str, Any], lines: list[dict[str, Any]], *, rfx_ref: str) -> bytes:
    """Build an RFC822 .eml quote email (partial quote for MC-E, full summary for others)."""
    msg = EmailMessage()
    msg["From"] = f"{supplier['contact_name']} <{supplier['email']}>"
    msg["To"] = "sourcing@samplecompany.example.com"
    msg["Subject"] = f"Quotation for {rfx_ref} — {supplier['name']}"
    skip = supplier.get("partial_skip_lines", set())
    fr_txt = "FOR Mysore Plant (Included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works {supplier['city']} (extra Rs. {supplier['freight_per_pc']}/pc)"
    tax_txt = "GST 12% Inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% Extra (HSN 48191010)"
    odour_txt = "Yes" if supplier["odour_free_pass"] else "No (uses plastic film coating & solvent ink)"
    body_lines = [
        "Dear Modern Clothes Mysore Sourcing Team,",
        "",
        f"Please find our INR quotation for {rfx_ref} (Delivery: Mysore Plant):",
        f"- Freight: {fr_txt}",
        f"- Tax: {tax_txt}",
        f"- Payment Terms: Net {supplier['typical_credit_days']} days | Lead Time: {supplier['typical_lead_time_days']} calendar days",
        f"- Recycled Content: {supplier['recycled_pct']}% | Odour-Free: {odour_txt}",
        "",
    ]
    for ln in lines:
        lnum = int(ln["line_number"])
        if lnum in skip:
            body_lines.append(f"Line {lnum} ({ln['item_code']}): NOT QUOTED (outside our current machine die-size)")
            continue
        unit_p = _q2(Decimal(str(ln["benchmark_inr_per_piece"])) * supplier["price_multiplier"])
        if supplier["tax_basis"] == "inclusive":
            unit_p = _q2(unit_p * Decimal("1.12"))
        body_lines.append(f"Line {lnum} ({ln['item_code']}) {ln['description']} — INR {unit_p:.2f} per piece (Qty {int(Decimal(str(ln['annual_qty'])))})")
    body_lines.extend(["", f"Regards,\n{supplier['contact_name']}\n{supplier['name']}"])
    msg.set_content("\n".join(body_lines))
    return msg.as_bytes()


def build_declaration_pdf(supplier: dict[str, Any], *, cert_type: str, title: str, body_lines: list[str], valid_until: str = "2027-12-31") -> bytes:
    """Generate supporting technical/odour/sustainability/quality declaration PDF."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 15)
    c.drawString(48, y, title)
    y -= 24
    c.setFont("Helvetica-Bold", 10)
    c.drawString(48, y, f"Supplier: {supplier['name']} ({supplier['city']}, {supplier['state']})")
    y -= 16
    c.setFont("Helvetica", 10)
    c.drawString(48, y, f"Document Type: {cert_type} | GSTIN: {supplier['gstin']} | Issued: 2026-12-01 | Valid Until: {valid_until}")
    y -= 26
    for line in body_lines:
        c.drawString(48, y, line[:95])
        y -= 17
    y -= 24
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(48, y, f"Authorized Signatory: {supplier['contact_name']} (Simulated E2E Test Document — Not Real Certification)")
    c.save()
    return buf.getvalue()


def build_questionnaire_txt(supplier: dict[str, Any], questions: list[dict[str, Any]]) -> bytes:
    """Build vendor questionnaire response TXT aligned 1-to-1 with all tailored non-ISO questions."""
    out = [f"QUESTIONNAIRE RESPONSE — {supplier['name']} ({supplier['vendor_code']})", ""]
    for q in questions:
        qn = q["q_num"]
        txt = q["question_text"]
        cert = q.get("required_cert_type")
        if cert == "ODOUR_DECL":
            ans = (
                "YES — 100% odour-free kraft using food-grade corn-starch adhesive and water-based inks. Declaration attached."
                if supplier["odour_free_pass"]
                else "NO — Standard solvent flexo ink and glossy BOPP plastic lamination used; faint chemical odour possible."
            )
        elif cert == "SUSTAINABILITY_DECL":
            ans = (
                f"YES — 100% recyclable corrugated paper ({supplier['recycled_pct']}% recycled fiber), zero plastic coating. Declaration attached."
                if supplier["eco_pass"]
                else f"NO — Contains non-recyclable plastic lamination film; only {supplier['recycled_pct']}% recycled fiber."
            )
        elif cert == "ECT_TEST":
            ans = f"YES — Recent BST/ECT lab quality inspection report attached (historical defect rate {supplier['historical_performance']['defect_rate_pct'] if supplier['historical_performance']['has_history'] else 'N/A'}%)."
        elif cert == "MATERIAL_SPEC":
            ans = f"YES — Material composition declaration attached ({supplier['recycled_pct']}% recycled kraft liner & fluting)."
        elif "lead time" in txt.lower() and "capacity" in txt.lower():
            ans = f"{supplier['typical_lead_time_days']} days delivery to Mysore Plant; capacity 600 MT/month."
        elif "sample" in txt.lower():
            ans = "3 days for physical odour & garment-fit sample dispatch to Mysore Branch."
        elif "odour testing method" in txt.lower():
            ans = (
                "Closed-container 24h sensory sniff test at 40°C per batch + water-based inks + zero-VOC starch adhesive."
                if supplier["odour_free_pass"]
                else "No formal batch odour test performed; solvent-based printing used."
            )
        elif "gst" in txt.lower() or "pricing" in txt.lower():
            t = "GST 12% inclusive" if supplier["tax_basis"] == "inclusive" else "GST 12% extra (HSN 48191010)"
            f = "FOR Mysore Plant (freight included)" if supplier["freight_per_pc"] == 0 else f"Ex-Works {supplier['city']} (freight extra Rs. {supplier['freight_per_pc']}/pc)"
            ans = f"Currency: INR. {t}. {f}."
        elif "payment terms" in txt.lower():
            ans = f"Net {supplier['typical_credit_days']} days from GRN. Damaged/odour-affected batches replaced within 7 days."
        else:
            ans = f"Confirmed per attached specification ({supplier['recycled_pct']}% recycled paper, clean dry warehouse storage)."
        out.append(f"Q{qn}: {txt}")
        out.append(f"Answer: {ans}")
        out.append("")
    return "\n".join(out).encode("utf-8")
