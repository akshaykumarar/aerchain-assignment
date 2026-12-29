"""Single-source-of-truth specification for the synthetic FMCG corrugated packaging dataset.

This module lives strictly under data/generators/ and is NEVER imported by application code.
All monetary, quantity, dimension, weight, FX, and tax values use Decimal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

# Locked demo reference assumptions (explicitly editable by buyer in the app)
REFERENCE_FX_USD_INR = Decimal("86.50")
REFERENCE_FX_SOURCE = "Reference rate (FY26 Q3 illustrative) — editable buyer assumption"
REFERENCE_FX_DATE = "2026-10-15"

RSC_JOINT_ALLOWANCE_MM = Decimal("35")
RSC_TRIM_MM = Decimal("15")
FLUTE_TAKEUP_FACTORS: dict[str, Decimal] = {
    "E": Decimal("1.27"),
    "B": Decimal("1.36"),
    "C": Decimal("1.43"),
    "BC": Decimal("1.40"),
    "BCE": Decimal("1.45"),
}
GST_RATE_PCT = Decimal("12")

RFX_META: dict[str, Any] = {
    "rfx_code": "RFX-2026-CORR-01",
    "title": "Annual Rate Contract — Corrugated Packaging (FY 2026–27)",
    "buyer_company": "Sahyadri Foods & Home Care Pvt. Ltd.",
    "buyer_contact": "Priya Kulkarni",
    "buyer_email": "priya.kulkarni@sahyadrifoods.example.com",
    "category": "Corrugated Packaging (3/5/7-Ply Cartons)",
    "delivery_location": "Chakan MIDC Plant, Pune, Maharashtra 410501",
    "incoterm_freight_basis": "FOR Destination — Chakan MIDC Plant, Pune",
    "tax_treatment": "Ex-GST (HSN 48191010, GST @ 12% extra as applicable)",
    "payment_terms": "Net 45 days from GRN",
    "validity_days": 90,
    "contract_duration_months": 12,
    "currency_base": "INR",
    "fx_rate_usd_inr": str(REFERENCE_FX_USD_INR),
    "fx_rate_source": REFERENCE_FX_SOURCE,
    "fx_rate_date": REFERENCE_FX_DATE,
    "rsc_joint_allowance_mm": str(RSC_JOINT_ALLOWANCE_MM),
    "rsc_trim_mm": str(RSC_TRIM_MM),
    "rsc_flute_takeup": {k: str(v) for k, v in FLUTE_TAKEUP_FACTORS.items()},
}


@dataclass(frozen=True)
class LineSpec:
    """One RFx corrugated packaging line item."""

    line_number: int
    item_code: str
    description: str
    ply: int
    length_mm: Decimal
    width_mm: Decimal
    height_mm: Decimal
    flute_type: str
    liner_gsms: tuple[int, ...]
    flute_gsms: tuple[int, ...]
    flute_codes: tuple[str, ...]
    print_spec: str
    is_printed: bool
    is_die_cut: bool
    annual_qty: int
    nominal_weight_kg: Decimal | None
    last_year_benchmark_inr: Decimal | None
    vendor_e_last_year_inr: Decimal | None = None
    notes: str = ""

    @property
    def gsm_label(self) -> str:
        """Human-readable interleaved liner/flute GSM string (e.g., 150/120/150)."""
        parts: list[str] = []
        for idx, liner in enumerate(self.liner_gsms):
            parts.append(str(liner))
            if idx < len(self.flute_gsms):
                parts.append(str(self.flute_gsms[idx]))
        return "/".join(parts)

    @property
    def size_label(self) -> str:
        """Dimensions formatted in mm."""
        return f"{int(self.length_mm)}×{int(self.width_mm)}×{int(self.height_mm)} mm"

    def compute_rsc_weight_kg(self) -> Decimal:
        """Compute RSC blank estimated weight in kg using reference engineering defaults."""
        blank_len = Decimal("2") * (self.length_mm + self.width_mm) + RSC_JOINT_ALLOWANCE_MM
        blank_wid = (self.width_mm + self.height_mm) + RSC_TRIM_MM
        area_m2 = (blank_len * blank_wid) / Decimal("1000000")
        liner_total = Decimal(sum(self.liner_gsms))
        flute_total = sum(
            Decimal(gsm) * FLUTE_TAKEUP_FACTORS[code]
            for gsm, code in zip(self.flute_gsms, self.flute_codes)
        )
        weight = (area_m2 * (liner_total + flute_total)) / Decimal("1000")
        return weight.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    @property
    def effective_weight_kg(self) -> tuple[Decimal, str]:
        """Return (weight_kg, source) where source is 'nominal' or 'rsc_derived'."""
        if self.nominal_weight_kg is not None:
            return self.nominal_weight_kg, "nominal"
        return self.compute_rsc_weight_kg(), "rsc_derived"


@dataclass(frozen=True)
class QuestionSpec:
    """One quality/compliance questionnaire item."""

    q_num: int
    question_text: str
    category: str
    is_mandatory: bool
    requires_attachment: bool
    required_cert_type: str | None = None
    expected_answer_type: str = "yes_no"


@dataclass(frozen=True)
class VendorSpec:
    """Vendor identity and commercial behavior profile for data generation."""

    code: str
    name: str
    city: str
    state: str
    contact_name: str
    email: str
    gstin: str
    format_type: str
    expected_qualified: bool
    payment_terms: str
    freight_basis: str
    tax_basis: str
    lead_time_days: int
    validity_days: int
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


QUESTIONS: list[QuestionSpec] = [
    QuestionSpec(1, "Do you hold a valid ISO 9001:2015 certification?", "Quality System", True, True, "ISO_9001", "yes_no"),
    QuestionSpec(2, "Do you guarantee Bursting Strength (BF) compliance per IS 2771 Part 1 for all quoted lines?", "Quality Spec", True, False, None, "yes_no"),
    QuestionSpec(3, "Can you provide NABL-accredited Edge Crush Test (ECT) lab reports issued within the last 12 months?", "Quality Test", True, True, "ECT_TEST", "yes_no"),
    QuestionSpec(4, "Do all printing inks comply with food-grade, RoHS, and low-odor FMCG packaging norms?", "Food Safety", True, False, None, "yes_no"),
    QuestionSpec(5, "Maximum manufacturing lead time for urgent replenishment orders (target <= 7 working days)?", "Delivery", False, False, None, "numeric"),
    QuestionSpec(6, "Monthly spare production capacity available for this contract (MT/month)?", "Capacity", False, False, None, "numeric"),
    QuestionSpec(7, "Do you hold valid FSC Chain-of-Custody certification for kraft paper sourcing?", "Sustainability", False, True, "FSC", "yes_no"),
    QuestionSpec(8, "Do you hold a valid Factory License and Fire Safety NOC at the supplying plant?", "Compliance", False, False, None, "yes_no"),
    QuestionSpec(9, "What was your customer rejection rate over the last 12 months (target < 0.5%)?", "Quality Track Record", False, False, None, "text"),
    QuestionSpec(10, "Do you agree to hold 30-day buffer stock within 60 km of Chakan MIDC, Pune?", "Supply Chain", False, False, None, "yes_no"),
]


def _l(
    num: int,
    code: str,
    desc: str,
    ply: int,
    L: int,
    W: int,
    H: int,
    flute: str,
    liners: tuple[int, ...],
    flutes: tuple[int, ...],
    fcodes: tuple[str, ...],
    print_spec: str,
    is_printed: bool,
    annual_qty: int,
    nom_wt: str | None,
    ly_bench: str | None,
    ve_ly: str | None = None,
    is_die_cut: bool = False,
    notes: str = "",
) -> LineSpec:
    return LineSpec(
        line_number=num,
        item_code=code,
        description=desc,
        ply=ply,
        length_mm=Decimal(L),
        width_mm=Decimal(W),
        height_mm=Decimal(H),
        flute_type=flute,
        liner_gsms=liners,
        flute_gsms=flutes,
        flute_codes=fcodes,
        print_spec=print_spec,
        is_printed=is_printed,
        is_die_cut=is_die_cut,
        annual_qty=annual_qty,
        nominal_weight_kg=Decimal(nom_wt) if nom_wt is not None else None,
        last_year_benchmark_inr=Decimal(ly_bench) if ly_bench is not None else None,
        vendor_e_last_year_inr=Decimal(ve_ly) if ve_ly is not None else None,
        notes=notes,
    )


# 30 realistic FMCG corrugated carton lines (~INR 4.05 crore total annual spend)
# 12 × 3-ply, 14 × 5-ply, 4 × 7-ply
# 18 lines WITH nominal_weight_kg; 12 lines WITHOUT (triggers RSC derived formula)
# 26 lines WITH last_year_benchmark_inr; 4 new SKUs WITHOUT (lines 11, 20, 26, 30)
LINES: list[LineSpec] = [
    # --- 3-ply (Lines 1–12) ---
    _l(1,  "COR-3P-001", "Bath Soap Inner Caddy 100g x 24",           3, 280, 190, 120, "E",  (120, 120), (100,), ("E",), "2-Color Flexo", True,  135000, "0.1200", "6.20"),
    _l(2,  "COR-3P-002", "Biscuit Family Pack Tray 200g x 12",       3, 310, 220, 110, "E",  (120, 120), (100,), ("E",), "Unprinted",     False, 115000, "0.1320", "6.35"),
    _l(3,  "COR-3P-003", "Toothpaste Inner Display Box 150g x 24",   3, 260, 180, 130, "B",  (120, 120), (100,), ("B",), "2-Color Flexo", True,  120000, None,     "5.95"),
    _l(4,  "COR-3P-004", "Tea Pouch Shelf Tray 250g x 16",           3, 340, 230, 140, "B",  (140, 120), (100,), ("B",), "1-Color Flexo", True,   90000, "0.1800", "9.10"),
    _l(5,  "COR-3P-005", "Face Wash Mono Shipper 100ml x 24",        3, 300, 210, 150, "B",  (120, 120), (120,), ("B",), "1-Color Flexo", True,   78000, None,     "7.85"),
    _l(6,  "COR-3P-006", "Masala Sachet Dispenser Box",              3, 240, 160, 145, "E",  (120, 120), (100,), ("E",), "2-Color Flexo", True,  150000, "0.1050", "5.55"),
    _l(7,  "COR-3P-007", "Instant Coffee Jar Inner Divider Box",     3, 290, 200, 160, "C",  (140, 120), (120,), ("C",), "Unprinted",     False,  72000, "0.1850", "9.45", is_die_cut=True, notes="Includes 6-cell partition"),
    _l(8,  "COR-3P-008", "Hair Oil Bottle 200ml Inner Tray x 12",    3, 320, 240, 130, "B",  (140, 140), (120,), ("B",), "1-Color Flexo", True,   86000, None,     "9.80"),
    _l(9,  "COR-3P-009", "Handwash Refill Pouch Outer 750ml x 8",    3, 350, 240, 175, "C",  (140, 140), (120,), ("C",), "2-Color Flexo", True,   82000, "0.2400", "12.25"),
    _l(10, "COR-3P-010", "Noodle Cup Retail Tray x 12",              3, 360, 250, 120, "B",  (120, 120), (100,), ("B",), "Unprinted",     False,  98000, "0.1820", "8.75"),
    _l(11, "COR-3P-011", "Muesli Standy Pouch Caddy 400g x 8",       3, 330, 215, 190, "C",  (150, 120), (120,), ("C",), "2-Color Flexo", True,   58000, None,     None, notes="New SKU FY26-27"),
    _l(12, "COR-3P-012", "Ayurvedic Balm Tin Inner Box x 48",        3, 250, 175, 110, "E",  (120, 120), (100,), ("E",), "1-Color Flexo", True,   90000, "0.1020", "5.35"),

    # --- 5-ply (Lines 13–26) ---
    _l(13, "COR-5P-013", "Edible Oil Bottle Master 1L x 12",         5, 410, 310, 285, "BC", (150, 120, 150), (120, 120), ("B", "C"), "1-Color Flexo", True,  72000, "0.6950", "35.40"),
    _l(14, "COR-5P-014", "Detergent Powder Master 1kg x 20",         5, 460, 340, 300, "BC", (180, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  58000, "0.8650", "43.80"),
    _l(15, "COR-5P-015", "Whole Wheat Atta Bag Shipper 5kg x 6",     5, 520, 380, 260, "BC", (180, 140, 180), (120, 120), ("B", "C"), "1-Color Flexo", True,  46000, None,     "49.50"),
    _l(16, "COR-5P-016", "Tomato Ketchup Bottle Shipper 500g x 24",  5, 430, 300, 255, "BC", (150, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  56000, "0.6650", "34.20"),
    _l(17, "COR-5P-017", "Mango Juice Tetra Master 1L x 12",         5, 400, 290, 240, "BC", (150, 120, 150), (120, 120), ("B", "C"), "1-Color Flexo", True,  66000, "0.5850", "29.90"),
    _l(18, "COR-5P-018", "Dishwash Gel Bottle Master 500ml x 24",    5, 420, 315, 250, "BC", (150, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  52000, None,     "33.75", notes="Standard 150/120/120/120/150 kraft"),
    _l(19, "COR-5P-019", "Instant Noodles Carton 70g x 96",          5, 480, 350, 270, "BC", (150, 120, 140), (120, 120), ("B", "C"), "1-Color Flexo", True,  64000, "0.7550", "38.10"),
    _l(20, "COR-5P-020", "Oats Jar Master Carton 1kg x 12",          5, 440, 320, 260, "BC", (180, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  36000, None,     None, notes="New SKU FY26-27"),
    _l(21, "COR-5P-021", "Ghee Pet Jar Shipper 500ml x 20",          5, 415, 305, 275, "BC", (180, 140, 150), (120, 120), ("B", "C"), "1-Color Flexo", True,  42000, "0.7150", "36.80"),
    _l(22, "COR-5P-022", "Shampoo Bottle Master 340ml x 24",         5, 405, 295, 265, "BC", (150, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  46000, None,     "33.10"),
    _l(23, "COR-5P-023", "Biscuit Master Carton (48 packs)",         5, 490, 330, 290, "BC", (150, 120, 150), (120, 120), ("B", "C"), "Unprinted",     False, 58000, "0.7900", "36.50"),
    _l(24, "COR-5P-024", "Pickle Glass Jar Master 400g x 12",        5, 385, 285, 215, "BC", (180, 120, 180), (140, 140), ("B", "C"), "1-Color Flexo", True,  38000, "0.6500", "34.50", is_die_cut=True, notes="Heavy glass insert compatible"),
    _l(25, "COR-5P-025", "Liquid Detergent Jerry Can 2L x 6",        5, 450, 325, 310, "BC", (180, 140, 180), (120, 120), ("B", "C"), "Unprinted",     False, 34000, None,     "43.20"),
    _l(26, "COR-5P-026", "Cold Coffee Can Master 240ml x 24",        5, 395, 275, 205, "BC", (150, 120, 150), (120, 120), ("B", "C"), "2-Color Flexo", True,  40000, None,     None, notes="New SKU FY26-27"),

    # --- 7-ply heavy duty (Lines 27–30) ---
    _l(27, "COR-7P-027", "Bulk Ghee Tin Export Shipper 15kg",        7, 510, 380, 360, "BCE", (180, 150, 150, 180), (140, 140, 120), ("B", "C", "E"), "1-Color Flexo", True,  16000, "1.5900", "88.00", ve_ly="91.50"),
    _l(28, "COR-7P-028", "Spice Drum Bulk Outer Carton 20kg",        7, 550, 410, 390, "BCE", (200, 150, 150, 180), (140, 140, 120), ("B", "C", "E"), "Unprinted",     False, 12000, "1.8700", "98.50", ve_ly="101.20"),
    _l(29, "COR-7P-029", "Detergent Bulk Sack Shipper 25kg",         7, 580, 420, 370, "BCE", (200, 150, 150, 200), (140, 140, 120), ("B", "C", "E"), "2-Color Flexo", True,  11000, None,     "109.00", ve_ly="112.80"),
    _l(30, "COR-7P-030", "Glass Honey Jar Export Pallet Box x 36",   7, 540, 400, 340, "BCE", (180, 150, 150, 180), (140, 140, 120), ("B", "C", "E"), "2-Color Flexo", True,   9000, None,     None,    ve_ly=None, notes="New export SKU FY26-27 — no history"),
]

VENDORS: dict[str, VendorSpec] = {
    "A": VendorSpec(
        code="A",
        name="Sahyadri Packwell Industries",
        city="Pune",
        state="Maharashtra",
        contact_name="Nitin Deshmukh",
        email="sales@sahyadripackwell.example.com",
        gstin="27AABCS4821M1Z5",
        format_type="xlsx",
        expected_qualified=True,
        payment_terms="Net 45 days",
        freight_basis="included",
        tax_basis="ex_tax",
        lead_time_days=6,
        validity_days=90,
        notes="Own-layout 2-sheet Excel with merged headers, subtotals, hidden note row; quoted per 100 pcs.",
    ),
    "B": VendorSpec(
        code="B",
        name="Apex Corrugators Export Pvt. Ltd.",
        city="Ahmedabad",
        state="Gujarat",
        contact_name="Meera Shah",
        email="exports@apexcorrugators.example.com",
        gstin="24AAACA9134K1Z9",
        format_type="pdf",
        expected_qualified=False,
        payment_terms="Net 30 days",
        freight_basis="extra_unknown",
        tax_basis="ex_tax",
        lead_time_days=10,
        validity_days=60,
        notes="Letterhead PDF in USD/piece; cheapest standalone; 4.5% conditional volume rebate in footnote if PO > USD 380,000; expired ISO_9001 and missing promised ECT_TEST.",
        extra={"discount_pct": "4.5", "discount_threshold_usd": "380000"},
    ),
    "C": VendorSpec(
        code="C",
        name="Deccan Boxcraft LLP",
        city="Nashik",
        state="Maharashtra",
        contact_name="Sandeep Joshi",
        email="quotes@deccanboxcraft.example.com",
        gstin="27AAFFD6720R1Z2",
        format_type="docx",
        expected_qualified=True,
        payment_terms="Net 30 days",
        freight_basis="extra_unknown",
        tax_basis="inclusive_12",
        lead_time_days=7,
        validity_days=60,
        notes="Word doc with commercials in prose; 27/30 lines (omits 14, 22, 29); GST 12% inclusive; per bundle stated on lines 1, 2, 13, 16; per bundle UNSTATED on lines 6, 17; GSM downgrade on line 18; expired optional FSC cert.",
        extra={
            "missing_lines": [14, 22, 29],
            "stated_bundles": {1: 25, 2: 25, 13: 20, 16: 20},
            "unstated_bundles": [6, 17],
            "spec_mismatch_line": 18,
            "spec_mismatch_note": "140/120/120/120/140 GSM kraft substituted for specified 150/120/120/120/150 GSM due to mill lead time",
        },
    ),
    "D": VendorSpec(
        code="D",
        name="Shree Ganesh Kraft & Cartons",
        city="Pune (Bhosari)",
        state="Maharashtra",
        contact_name="Vikram Patil",
        email="ganeshkraft@example.com",
        gstin="27ACJFS2390B1Z8",
        format_type="image_rate_card",
        expected_qualified=True,
        payment_terms="Net 45 days",
        freight_basis="extra_flat_per_piece",
        tax_basis="ex_tax",
        lead_time_days=5,
        validity_days=45,
        notes="Printed rate card priced per kg by ply & print type; flat freight INR 0.85/pc within Pune MIDC; die-cut surcharge INR 3.50/kg.",
        extra={
            "rates_inr_per_kg": {
                "3_unprinted": "39.50",
                "3_printed": "42.00",
                "5_unprinted": "45.00",
                "5_printed": "48.50",
                "7_unprinted": "51.50",
                "7_printed": "54.50",
            },
            "die_cut_surcharge_inr_per_kg": "3.50",
            "flat_freight_inr_per_piece": "0.85",
        },
    ),
    "E": VendorSpec(
        code="E",
        name="Western Paper Packaging Co.",
        city="Vapi",
        state="Gujarat",
        contact_name="Rajesh Mehta",
        email="rajesh@westernpaper.example.com",
        gstin="24AABFW8812N1Z1",
        format_type="eml",
        expected_qualified=False,
        payment_terms="Net 30 days",
        freight_basis="extra_unknown",
        tax_basis="ex_tax",
        lead_time_days=9,
        validity_days=30,
        notes="Short email: 42/kg for 5-ply, 38/kg for 3-ply, rest same as last year, freight extra. Line 30 has no history -> missing. Promised ECT_TEST not attached; Q6, Q9, Q10 unanswered.",
        extra={
            "rate_3ply_inr_per_kg": "38.00",
            "rate_5ply_inr_per_kg": "42.00",
            "unanswered_questions": [6, 9, 10],
        },
    ),
}


def compute_vendor_quotes() -> dict[str, dict[int, dict[str, Any]]]:
    """Deterministically generate realistic quoted values for all 5 vendors.

    Returns nested dict: vendor_code -> line_number -> quote metadata.
    """
    quotes: dict[str, dict[int, dict[str, Any]]] = {k: {} for k in VENDORS}

    # Base realistic INR/pc market benchmark for lines lacking last-year history
    def base_inr_pc(line: LineSpec) -> Decimal:
        if line.last_year_benchmark_inr is not None:
            return line.last_year_benchmark_inr
        wt, _ = line.effective_weight_kg
        rate = Decimal("52") if line.ply == 3 else Decimal("49") if line.ply == 5 else Decimal("57")
        if line.is_printed:
            rate += Decimal("3")
        return (wt * rate).quantize(Decimal("0.05"), rounding=ROUND_HALF_UP)

    # Slight realistic per-line variance deterministic by line number
    def jitter(seed_offset: int, line_num: int, span_bps: int = 350) -> Decimal:
        # pseudo-random deterministic factor in [1 - span, 1 + span]
        h = ((line_num * 37 + seed_offset * 19) % 100) - 50
        return Decimal("1") + (Decimal(h) / Decimal("50")) * (Decimal(span_bps) / Decimal("10000"))

    for line in LINES:
        base = base_inr_pc(line)
        wt, wt_src = line.effective_weight_kg

        # Vendor A: INR per 100 pieces, ex-GST, FOR Chakan (freight included)
        a_pc = (base * Decimal("1.025") * jitter(1, line.line_number, 280)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        a_per_100 = (a_pc * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        quotes["A"][line.line_number] = {
            "raw_price_str": f"{a_per_100:.2f}",
            "raw_currency": "INR",
            "raw_unit_basis": "per_100_pieces",
            "pack_size": 100,
            "tax_basis": "ex_tax",
            "freight_basis": "included",
            "expected_base_inr_pc": str(a_pc),
            "expected_status": "derived",
        }

        # Vendor B: USD per piece, ex-GST, ex-works Ahmedabad (cheapest standalone ~0.90x market)
        b_inr_pc = (base * Decimal("0.905") * jitter(2, line.line_number, 250)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        b_usd = (b_inr_pc / REFERENCE_FX_USD_INR).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        b_norm_inr = (b_usd * REFERENCE_FX_USD_INR).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        quotes["B"][line.line_number] = {
            "raw_price_str": f"${b_usd:.4f}",
            "raw_currency": "USD",
            "raw_unit_basis": "per_piece",
            "pack_size": 1,
            "tax_basis": "ex_tax",
            "freight_basis": "extra_unknown",
            "expected_base_inr_pc": str(b_norm_inr),
            "expected_status": "derived",
            "expected_discounted_inr_pc": str(
                (b_norm_inr * (Decimal("1") - Decimal("0.045"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ),
        }

        # Vendor C: Word doc, 27/30 lines, GST 12% inclusive, freight extra unknown
        c_cfg = VENDORS["C"].extra
        if line.line_number in c_cfg["missing_lines"]:
            quotes["C"][line.line_number] = {
                "missing": True,
                "expected_base_inr_pc": None,
                "expected_status": "missing",
                "expected_flags": ["missing_line"],
            }
        else:
            c_ex_gst = (base * Decimal("1.005") * jitter(3, line.line_number, 320)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            c_incl_gst = (c_ex_gst * Decimal("1.12")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if line.line_number in c_cfg["stated_bundles"]:
                bs = c_cfg["stated_bundles"][line.line_number]
                raw_bundle = (c_incl_gst * Decimal(bs)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                quotes["C"][line.line_number] = {
                    "raw_price_str": f"Rs. {raw_bundle:.2f}",
                    "raw_currency": "INR",
                    "raw_unit_basis": "per_bundle",
                    "pack_size": bs,
                    "tax_basis": "inclusive_12",
                    "freight_basis": "extra_unknown",
                    "expected_base_inr_pc": str(
                        (raw_bundle / Decimal(bs) / Decimal("1.12")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    ),
                    "expected_status": "derived",
                    "expected_flags": ["tax_inclusive_backed_out", "bundle_unit_stated", "freight_unknown"],
                }
            elif line.line_number in c_cfg["unstated_bundles"]:
                # Quoted per bundle WITHOUT stating pieces per bundle (ambiguous!)
                hidden_bs = 25
                raw_bundle = (c_incl_gst * Decimal(hidden_bs)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                quotes["C"][line.line_number] = {
                    "raw_price_str": f"Rs. {raw_bundle:.2f}",
                    "raw_currency": "INR",
                    "raw_unit_basis": "per_bundle",
                    "pack_size": None,
                    "tax_basis": "inclusive_12",
                    "freight_basis": "extra_unknown",
                    "expected_base_inr_pc": None,
                    "expected_status": "ambiguous",
                    "expected_flags": ["unit_ambiguity", "tax_inclusive_backed_out", "freight_unknown"],
                }
            else:
                flags = ["tax_inclusive_backed_out", "freight_unknown"]
                status = "derived"
                if line.line_number == c_cfg["spec_mismatch_line"]:
                    flags.append("ambiguous_spec")
                    status = "ambiguous"
                quotes["C"][line.line_number] = {
                    "raw_price_str": f"Rs. {c_incl_gst:.2f}",
                    "raw_currency": "INR",
                    "raw_unit_basis": "per_piece",
                    "pack_size": 1,
                    "tax_basis": "inclusive_12",
                    "freight_basis": "extra_unknown",
                    "expected_base_inr_pc": str(
                        (c_incl_gst / Decimal("1.12")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    ),
                    "expected_status": status,
                    "expected_flags": flags,
                    "spec_note": c_cfg["spec_mismatch_note"] if line.line_number == c_cfg["spec_mismatch_line"] else None,
                }

        # Vendor D: Printed rate card, INR per kg by ply & print + die-cut surcharge
        d_cfg = VENDORS["D"].extra
        rate_key = f"{line.ply}_{'printed' if line.is_printed else 'unprinted'}"
        d_rate = Decimal(d_cfg["rates_inr_per_kg"][rate_key])
        if line.is_die_cut:
            d_rate += Decimal(d_cfg["die_cut_surcharge_inr_per_kg"])
        d_norm_inr = (d_rate * wt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        d_flags = ["rate_per_kg_derived"]
        if wt_src == "rsc_derived":
            d_flags.append("weight_estimated_rsc")
        quotes["D"][line.line_number] = {
            "raw_price_str": f"₹{d_rate:.2f}/kg",
            "raw_currency": "INR",
            "raw_unit_basis": "per_kg",
            "pack_size": None,
            "tax_basis": "ex_tax",
            "freight_basis": "extra_flat_per_piece",
            "freight_per_piece_inr": d_cfg["flat_freight_inr_per_piece"],
            "weight_used_kg": str(wt),
            "weight_source": wt_src,
            "expected_base_inr_pc": str(d_norm_inr),
            "expected_landed_inr_pc": str(
                (d_norm_inr + Decimal(d_cfg["flat_freight_inr_per_piece"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ),
            "expected_status": "derived",
            "expected_flags": d_flags,
        }

        # Vendor E: Email — ₹38/kg for 3-ply, ₹42/kg for 5-ply, rest same as last year, freight extra
        if line.ply == 3:
            e_rate = Decimal("38.00")
            e_norm = (e_rate * wt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            flags = ["rate_per_kg_derived", "freight_unknown"]
            if wt_src == "rsc_derived":
                flags.append("weight_estimated_rsc")
            quotes["E"][line.line_number] = {
                "raw_price_str": "38/kg",
                "raw_currency": "INR",
                "raw_unit_basis": "per_kg",
                "tax_basis": "ex_tax",
                "freight_basis": "extra_unknown",
                "weight_used_kg": str(wt),
                "weight_source": wt_src,
                "expected_base_inr_pc": str(e_norm),
                "expected_status": "derived",
                "expected_flags": flags,
            }
        elif line.ply == 5:
            e_rate = Decimal("42.00")
            e_norm = (e_rate * wt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            flags = ["rate_per_kg_derived", "freight_unknown"]
            if wt_src == "rsc_derived":
                flags.append("weight_estimated_rsc")
            quotes["E"][line.line_number] = {
                "raw_price_str": "₹42/kg",
                "raw_currency": "INR",
                "raw_unit_basis": "per_kg",
                "tax_basis": "ex_tax",
                "freight_basis": "extra_unknown",
                "weight_used_kg": str(wt),
                "weight_source": wt_src,
                "expected_base_inr_pc": str(e_norm),
                "expected_status": "derived",
                "expected_flags": flags,
            }
        else:
            # 7-ply -> "rest same as last year"
            if line.vendor_e_last_year_inr is not None:
                quotes["E"][line.line_number] = {
                    "raw_price_str": "same as last year",
                    "raw_currency": "INR",
                    "raw_unit_basis": "per_piece",
                    "tax_basis": "ex_tax",
                    "freight_basis": "extra_unknown",
                    "expected_base_inr_pc": str(line.vendor_e_last_year_inr),
                    "expected_status": "assumed",
                    "expected_flags": ["last_year_reference", "freight_unknown"],
                }
            else:
                quotes["E"][line.line_number] = {
                    "raw_price_str": "same as last year",
                    "raw_currency": "INR",
                    "raw_unit_basis": "per_piece",
                    "tax_basis": "ex_tax",
                    "freight_basis": "extra_unknown",
                    "expected_base_inr_pc": None,
                    "expected_status": "missing",
                    "expected_flags": ["last_year_reference_missing", "missing_line", "freight_unknown"],
                }

    return quotes


def total_benchmark_spend_inr() -> Decimal:
    """Compute annual spend across lines that have last-year benchmark prices."""
    total = Decimal("0")
    for line in LINES:
        if line.last_year_benchmark_inr is not None:
            total += line.last_year_benchmark_inr * Decimal(line.annual_qty)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def total_estimated_spend_inr() -> Decimal:
    """Estimate total annual spend across all 30 lines (using Vendor A as proxy for new SKUs)."""
    quotes = compute_vendor_quotes()
    total = Decimal("0")
    for line in LINES:
        unit = line.last_year_benchmark_inr or Decimal(quotes["A"][line.line_number]["expected_base_inr_pc"])
        total += unit * Decimal(line.annual_qty)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
