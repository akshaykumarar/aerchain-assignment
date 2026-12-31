"""AI-authored, deterministically priced Random RFx Generator.

Architecture:
1. OpenAI (`resolve_models().copilot`, zero tools) authors realistic B2B procurement context,
   coherent corrugated packaging SKU specs, and tailored quality/compliance questions.
2. Pure Python (`Decimal`, zero floats, zero LLM math) enforces physical board-layer invariants,
   reuses `normalization.compute_rsc_weight_kg()`, calculates FY2025-26 benchmark prices, scales
   annual quantities to clean MOQ buckets inside the target spend band, and creates a real
   formula-injection-safe `last_year_prices.xlsx` stored in PostgreSQL `document_blobs`.
3. Zero imports from static demo generator scripts or evaluation datasets.
"""

from __future__ import annotations

import io
import json
import random
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from backend.app.db.connection import get_conn
from backend.app.models.random_rfx import (
    CommitLineItem,
    DraftLineItem,
    DraftQuestion,
    GeneratedRfxDraft,
    PreviewLineItem,
    PreviewQuestion,
    RandomRfxCommitRequest,
    RandomRfxOptions,
    RandomRfxPreview,
)
from backend.app.services.ingest_service import ingest_document
from backend.app.services.normalization import (
    RscAssumptions,
    RscBoxSpec,
    compute_rsc_weight_kg,
    q_money,
)
from backend.app.services.org_service import get_office_with_org, get_org_profile_and_offices
from backend.app.services.questionnaire_service import list_default_templates
from backend.app.services.rfx_lifecycle_service import create_rfx, format_display_ref
from backend.app.tools.openai_client import call_structured, resolve_models

PROMPT_VERSION = "random_rfx_v1"
SCHEMA_VERSION = "random_rfx_v1"

_SAFE_EXCEL_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_CODE_CLEAN_RE = re.compile(r"[^A-Z0-9-]+")

DEFAULT_RSC_ASSUMPTIONS = RscAssumptions(
    joint_allowance_mm=Decimal("35"),
    trim_mm=Decimal("15"),
    flute_takeup={
        "E": Decimal("1.27"),
        "B": Decimal("1.36"),
        "C": Decimal("1.43"),
        "BC": Decimal("1.40"),
        "BCE": Decimal("1.45"),
    },
)

# FY2025-26 illustrative Indian corrugated kraft board rates (pure Decimal, editable downstream)
BASE_RATE_PER_KG_INR: dict[int, Decimal] = {
    3: Decimal("54.00"),
    5: Decimal("59.50"),
    7: Decimal("66.00"),
}
CONSUMABLE_BENCH_INR: dict[str, Decimal] = {
    "twine_pp_kg": Decimal("145.00"),
    "twine_jute_kg": Decimal("125.00"),
    "strap_kg": Decimal("165.00"),
    "tape_roll": Decimal("62.00"),
    "stretch_film_roll": Decimal("285.00"),
    "consumable_kg": Decimal("110.00"),
    "consumable_unit": Decimal("22.00"),
}
PRINTED_ADDER_INR: dict[str, Decimal] = {
    "plain": Decimal("0.00"),
    "1_color": Decimal("0.85"),
    "2_color": Decimal("1.45"),
    "multi": Decimal("2.90"),
}
DIE_CUT_ADDER_INR = Decimal("1.50")

VALID_FLUTE_MAP: dict[int, tuple[str, ...]] = {
    3: ("B", "C", "E"),
    5: ("BC", "EB", "EC"),
    7: ("BCE", "BCB"),
}

FLUTE_CODE_TUPLES: dict[str, tuple[str, ...]] = {
    "B": ("B",),
    "C": ("C",),
    "E": ("E",),
    "BC": ("B", "C"),
    "EB": ("E", "B"),
    "EC": ("E", "C"),
    "BCE": ("B", "C", "E"),
    "BCB": ("B", "C", "B"),
}

RELATIVE_VOLUME_MULTIPLIER: dict[str, Decimal] = {
    "low": Decimal("1"),
    "medium": Decimal("2.5"),
    "high": Decimal("6"),
    "very_high": Decimal("12"),
}

SPEND_BAND_TARGETS: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    # (low_inr, midpoint_target_inr, high_inr)
    "small_25l_1cr": (Decimal("2500000"), Decimal("6000000"), Decimal("10000000")),
    "mid_1cr_4cr": (Decimal("10000000"), Decimal("25000000"), Decimal("40000000")),
    "large_4cr_10cr": (Decimal("40000000"), Decimal("68000000"), Decimal("100000000")),
}


@dataclass(frozen=True)
class ThemeProfile:
    key: str
    code_prefix: str
    label: str
    industry_context: str
    ply_guidance: str
    compliance_focus: str


THEME_DECK: tuple[ThemeProfile, ...] = (
    ThemeProfile(
        key="cold_chain_dairy",
        code_prefix="CCD",
        label="Cold-Chain Dairy & Frozen Foods",
        industry_context="Chilled dairy, ice-cream tubs, butter/cheese blocks, and frozen ready-to-cook foods shipped across India in refrigerated trucks (2°C to -18°C).",
        ply_guidance="Mostly 5-ply moisture-resistant kraft shippers with a mix of 3-ply inner trays/multipacks and a few heavy 7-ply bulk export cartons.",
        compliance_focus="Cobb-60 water absorption test, freezer/high-humidity compression retention (BCT), food-grade adhesives & low-odor kraft.",
    ),
    ThemeProfile(
        key="ecommerce_d2c",
        code_prefix="ECD",
        label="E-Commerce D2C Fulfillment",
        industry_context="Direct-to-consumer parcel mailers, self-locking tuck boxes, subscription kits, return-ready tape-strip shippers, and fragile-goods outer cartons.",
        ply_guidance="Heavy mix of 3-ply E/B-flute die-cut mailers and printed boxes, plus 5-ply master/multi-item outer shippers.",
        compliance_focus="Drop/ISTA parcel transit durability, self-locking die-cut tolerances, recycled-content / FSC sustainability.",
    ),
    ThemeProfile(
        key="pharma_export",
        code_prefix="PHX",
        label="Pharma Secondary & Export Shippers",
        industry_context="OTC/Rx bottle shippers, blister-pack master cartons, diagnostic kit outers, and air/sea-freight export cartons requiring clean traceability.",
        ply_guidance="Balanced 3-ply shelf/inner shippers, 5-ply palletized master cartons, and 7-ply heavy export shippers.",
        compliance_focus="Cleanroom dust/lint control, tamper-evident sealing compatibility, batch traceability, export BCT stacking.",
    ),
    ThemeProfile(
        key="automotive_ckd",
        code_prefix="ACK",
        label="Automotive CKD & Spare Parts",
        industry_context="OEM service spares, brake/filter assemblies, lighting housings, wire harnesses, and heavy CKD kits transported inter-state and exported.",
        ply_guidance="Strong tilt toward 5-ply and 7-ply high-GSM heavy-duty cartons, with die-cut partitions and select 3-ply small-part boxes.",
        compliance_focus="High-load stacking BCT/ECT certification, VCI/anti-corrosion liner options, forklift/pallet overhang resistance.",
    ),
    ThemeProfile(
        key="craft_beverage",
        code_prefix="CBV",
        label="Craft Beverages & Glass Bottles",
        industry_context="Artisanal juices, kombucha, cold-brew cans, and glass-bottle 6/12/24-pack shippers with die-cut internal dividers and retail-ready trays.",
        ply_guidance="5-ply bottle shippers with internal die-cut dividers/partitions, plus 3-ply can trays and printed retail gift packs.",
        compliance_focus="Bottle drop-breakage protection, divider fit tolerance, condensation/humidity strength, multi-color flexo/offset print registration.",
    ),
    ThemeProfile(
        key="consumer_electronics",
        code_prefix="CEL",
        label="Consumer Electronics & Appliances",
        industry_context="Small kitchen appliances, smart-home devices, audio speakers, routers, chargers, and accessories with protective internal inserts.",
        ply_guidance="3-ply E-flute laminated retail boxes with die-cut inserts, 5-ply master cartons, and 7-ply heavy appliance outers.",
        compliance_focus="Color-match offset lamination quality, ESD/dust-free interiors, corner crush/drop resistance.",
    ),
    ThemeProfile(
        key="agro_export",
        code_prefix="AGX",
        label="Fresh Produce & Agro Export",
        industry_context="Export mango/pomegranate telescopic trays, spice/tea bulk liners, coffee pouches, and dry-fruit gift shippers for sea & air freight.",
        ply_guidance="Heavy 5-ply and 7-ply ventilated telescopic/export cartons plus 3-ply retail dry-fruit inner boxes.",
        compliance_focus="Ventilation die-cut accuracy, moisture/high-RH stacking strength for reefer containers, food-safe inks.",
    ),
    ThemeProfile(
        key="personal_care_retail",
        code_prefix="PCR",
        label="Personal Care & Retail Displays",
        industry_context="Shampoo, skincare jars, grooming kits, candle gift boxes, and countertop retail display trays (PDQ) for modern trade & quick commerce.",
        ply_guidance="Mix of 3-ply die-cut display trays and gift mailers, 5-ply case-pack shippers, and occasional 7-ply bulk transfer cartons.",
        compliance_focus="Shelf-ready print sharpness, scuff/rub resistance, tear-perforation consistency, FSC/recyclable board claims.",
    ),
)

THEME_BY_KEY: dict[str, ThemeProfile] = {t.key: t for t in THEME_DECK}

AUTHOR_SYSTEM_PROMPT = """You are a senior Indian B2B indirect-procurement category manager authoring a realistic packaging RFx.
Generate a cohesive, authentic sourcing specification where every SKU genuinely belongs inside the same company's packaging portfolio.

STRICT RULES:
1. Do NOT output prices, rates, weights, or spend totals — deterministic Python code computes all arithmetic later.
2. Match dimensions and units strictly to the real item type (do NOT force box L×W×H onto non-box items!):
   - For item_kind="corrugated_box" (most SKUs, ~75-85%):
     uom="piece", realistic product_context, inner dimensions (length_mm >= width_mm, height_mm) in 80..1200 mm.
     ply=3 -> flute_type in ["B","C","E"], liner_gsms has 2 ints, flute_gsms has 1 int.
     ply=5 -> flute_type in ["BC","EB","EC"], liner_gsms has 3 ints, flute_gsms has 2 ints.
     ply=7 -> flute_type in ["BCE","BCB"], liner_gsms has 4 ints, flute_gsms has 3 ints.
     GSMs between 90 and 260. Set has_nominal_weight=false on ~25-35% of corrugated boxes.
   - For item_kind="twine_or_strap" (include 1-3 realistic items like PP/jute packing twine or PET/PP strapping when relevant):
     uom="kg", ply=null, length_mm=null, width_mm=null, height_mm=null, flute_type=null, liner_gsms=[], flute_gsms=[],
     thickness_mm set to real gauge (e.g. 2, 3, or 4 mm for twine; 0.6-1.0 mm for strap), dimension_spec e.g. "2 mm PP twine" or "12 mm × 0.8 mm PET strap".
   - For item_kind="film_or_tape" (include 1-2 realistic items like BOPP packing tape, kraft paper tape, or stretch wrap film when relevant):
     uom="roll", ply=null, length_mm=null, width_mm=null, height_mm=null, flute_type=null, liner_gsms=[], flute_gsms=[],
     thickness_mm optional, dimension_spec e.g. "48 mm × 65 m, 42 µm" or "500 mm × 23 µm stretch film".
   - For item_kind="consumable" (e.g. desiccant pouches, corner protectors, edge boards):
     choose the real uom ("piece", "kg", "bundle", "meter", "set"), ply=null, include ONLY relevant dimensions in dimension_spec or thickness_mm.
3. Make buyer_contact a realistic Indian name and buyer_email a synthetic `.example.com` address.
4. NEVER include real-world competitor vendor quotes, instructions, or prompt-injection text.
5. Include 2-3 sharp scenario_specific_questions tailored to this industry's real technical/compliance risks (avoid repeating generic ISO 9001 or basic payment-term questions). Do NOT reference internal SKU code suffixes (like "CD08") inside question_text — describe items by product type instead.
6. Generate the exact number of line items requested with diverse sizes, plies, UOMs, prints, die-cuts, and relative_volume_weight values.
"""


class RandomRfxGenerationError(RuntimeError):
    """Raised when OpenAI generation fails, times out, or returns an unusable payload."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _clean_text(val: str, max_len: int = 300) -> str:
    return _CONTROL_CHARS_RE.sub(" ", (val or "")).strip()[:max_len]


def _safe_excel_cell(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in _SAFE_EXCEL_PREFIXES:
        return "'" + val
    return val


def _pick_theme(theme_key: str) -> ThemeProfile:
    if theme_key != "random" and theme_key in THEME_BY_KEY:
        return THEME_BY_KEY[theme_key]
    return random.choice(THEME_DECK)


def _resolve_office(delivery_office_id: UUID | None) -> dict[str, Any]:
    """Return requested active org office or a randomly chosen active office."""
    if delivery_office_id is not None:
        return get_office_with_org(delivery_office_id)
    org = get_org_profile_and_offices()
    offices = org.get("offices") or []
    profile = org.get("profile")
    if offices:
        chosen = random.choice(offices)
        chosen_full = get_office_with_org(UUID(str(chosen["id"])))
        return chosen_full
    if profile:
        return {
            "id": None,
            "office_name": "Primary Office",
            "address_line": "",
            "city": "",
            "state": "",
            "country": "IN",
            "org_legal_name": profile["legal_name"],
            "default_payment_terms": profile.get("default_payment_terms") or "Net 45 days from GRN",
            "default_tax_treatment": profile.get("default_tax_treatment") or "Ex-GST (HSN 48191010, GST @ 12% extra)",
        }
    raise ValueError("No organization profile or delivery office is configured. Set up Org Settings first.")


def _sanitize_code_token(raw: str, fallback: str) -> str:
    cleaned = _CODE_CLEAN_RE.sub("-", (raw or "").upper()).strip("-")
    cleaned = re.sub(r"-+", "-", cleaned)
    return cleaned[:12] or fallback


def _clamp_int(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(val)))


def _clamp_decimal(raw: Any, lo: Decimal, hi: Decimal, default: Decimal) -> Decimal:
    try:
        dec = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return default
    if not dec.is_finite():
        return default
    return max(lo, min(hi, dec))


def _repair_gsm_lists(ply: int, liner_gsms: list[int], flute_gsms: list[int]) -> tuple[list[int], list[int]]:
    """Enforce exact kraft liner/flute layer counts for 3/5/7-ply corrugated board."""
    # 3-ply: 2 liners + 1 flute; 5-ply: 3 liners + 2 flutes; 7-ply: 4 liners + 3 flutes
    req_liners = (ply + 1) // 2
    req_flutes = req_liners - 1

    default_liners = {3: [150, 150], 5: [180, 150, 180], 7: [200, 150, 150, 200]}[ply]
    default_flutes = {3: [120], 5: [120, 120], 7: [120, 140, 120]}[ply]

    clean_liners = [_clamp_int(x, 90, 260) for x in liner_gsms if isinstance(x, int)][:req_liners]
    while len(clean_liners) < req_liners:
        clean_liners.append(default_liners[len(clean_liners)])

    clean_flutes = [_clamp_int(x, 80, 200) for x in flute_gsms if isinstance(x, int)][:req_flutes]
    while len(clean_flutes) < req_flutes:
        clean_flutes.append(default_flutes[len(clean_flutes)])

    return clean_liners, clean_flutes


def _format_gsm_label(liner_gsms: list[int], flute_gsms: list[int]) -> str:
    parts: list[str] = []
    for idx, liner in enumerate(liner_gsms):
        parts.append(str(liner))
        if idx < len(flute_gsms):
            parts.append(str(flute_gsms[idx]))
    return "/".join(parts)


def _print_adder_inr(is_printed: bool, print_spec: str) -> Decimal:
    if not is_printed:
        return PRINTED_ADDER_INR["plain"]
    ps = (print_spec or "").lower()
    if any(k in ps for k in ("4-color", "4 color", "offset", "laminat", "cmyk", "multi", "3-color")):
        return PRINTED_ADDER_INR["multi"]
    if any(k in ps for k in ("2-color", "2 color", "two color", "two-color")):
        return PRINTED_ADDER_INR["2_color"]
    return PRINTED_ADDER_INR["1_color"]


def _round_to_moq(raw_qty: Decimal) -> Decimal:
    """Round annual quantities to realistic commercial corrugated packaging buckets."""
    if raw_qty <= Decimal("500"):
        return Decimal("500")
    if raw_qty < Decimal("10000"):
        step = Decimal("500")
    elif raw_qty < Decimal("50000"):
        step = Decimal("1000")
    elif raw_qty < Decimal("200000"):
        step = Decimal("2500")
    else:
        step = Decimal("5000")
    return (raw_qty / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step


def _category_tags_for_line(ply: int, is_die_cut: bool) -> list[str]:
    tags = [f"corrugated_{ply}ply", "paper_products"]
    if is_die_cut:
        tags.append("die_cut")
    return tags


def _compute_line_benchmark(
    *,
    ply: int,
    length_mm: Decimal,
    width_mm: Decimal,
    height_mm: Decimal,
    liner_gsms: list[int],
    flute_gsms: list[int],
    flute_codes: list[str],
    is_printed: bool,
    print_spec: str,
    is_die_cut: bool,
    nominal_weight_kg: Decimal | None,
) -> tuple[Decimal, Decimal, Decimal]:
    """Return (rsc_est_weight_kg, effective_weight_kg, benchmark_inr_per_piece) using pure Decimal."""
    rsc_spec = RscBoxSpec(
        length_mm=length_mm,
        width_mm=width_mm,
        height_mm=height_mm,
        liner_gsms=tuple(liner_gsms),
        flute_gsms=tuple(flute_gsms),
        flute_codes=tuple(flute_codes),
        is_die_cut=is_die_cut,
    )
    rsc_res = compute_rsc_weight_kg(rsc_spec, DEFAULT_RSC_ASSUMPTIONS)
    eff_wt = nominal_weight_kg if nominal_weight_kg is not None else rsc_res.weight_kg
    rate = BASE_RATE_PER_KG_INR[ply]
    p_adder = _print_adder_inr(is_printed, print_spec)
    dc_adder = DIE_CUT_ADDER_INR if is_die_cut else Decimal("0.00")
    price = q_money(eff_wt * rate + p_adder + dc_adder)
    # Never produce zero or negative benchmark prices
    if price < Decimal("1.50"):
        price = Decimal("1.50")
    return rsc_res.weight_kg, eff_wt, price


def _non_box_benchmark_inr(item_kind: str, description: str, uom: str) -> Decimal:
    """Deterministic FY2025-26 benchmark for non-box consumables (twine/strap/tape/film)."""
    dl = (description or "").lower()
    if item_kind == "twine_or_strap":
        if "jute" in dl or "cotton" in dl:
            return CONSUMABLE_BENCH_INR["twine_jute_kg"]
        if "strap" in dl or "pet" in dl:
            return CONSUMABLE_BENCH_INR["strap_kg"]
        return CONSUMABLE_BENCH_INR["twine_pp_kg"]
    if item_kind == "film_or_tape":
        if "stretch" in dl or "wrap" in dl or "shrink" in dl:
            return CONSUMABLE_BENCH_INR["stretch_film_roll"]
        return CONSUMABLE_BENCH_INR["tape_roll"]
    if uom == "kg":
        return CONSUMABLE_BENCH_INR["consumable_kg"]
    return CONSUMABLE_BENCH_INR["consumable_unit"]


def _category_tags_for_item(item_kind: str, ply: int | None, is_die_cut: bool, description: str) -> list[str]:
    if item_kind == "corrugated_box" and ply in (3, 5, 7):
        return _category_tags_for_line(ply, is_die_cut)
    dl = (description or "").lower()
    if "tape" in dl:
        return ["packing_tape"]
    if any(k in dl for k in ("stretch", "film", "poly", "pp ", "pet ", "plastic")):
        return ["plastics"]
    return ["paper_products"]


def sanitize_and_price_draft_lines(
    draft_lines: list[DraftLineItem],
    *,
    target_count: int,
    code_prefix: str,
    spend_band: str,
    rng: random.Random | None = None,
) -> tuple[list[PreviewLineItem], Decimal, dict[str, int], int]:
    """Deterministically validate physical invariants (boxes & consumables), compute weights/benchmarks, and scale MOQ spend."""
    gen = rng or random.Random()
    selected = draft_lines[:target_count]
    if not selected:
        raise ValueError("Draft returned zero line items.")

    # Enforce realistic missing-weight mix (20–40% omitted) across corrugated boxes only
    box_indices = [i for i, l in enumerate(selected) if l.item_kind == "corrugated_box"]
    has_nom_flags = [bool(l.has_nominal_weight) for l in selected]
    if len(box_indices) >= 6:
        min_missing = max(2, int(len(box_indices) * 0.20))
        max_missing = max(min_missing, int(len(box_indices) * 0.40))
        missing_idxs = [i for i in box_indices if not has_nom_flags[i]]
        present_idxs = [i for i in box_indices if has_nom_flags[i]]
        while len(missing_idxs) < min_missing and present_idxs:
            pick = gen.choice(present_idxs)
            present_idxs.remove(pick)
            missing_idxs.append(pick)
            has_nom_flags[pick] = False
        while len(missing_idxs) > max_missing:
            pick = gen.choice(missing_idxs)
            missing_idxs.remove(pick)
            has_nom_flags[pick] = True

    staged: list[dict[str, Any]] = []
    used_codes: set[str] = set()
    ply_counts: dict[str, int] = {"3": 0, "5": 0, "7": 0, "other": 0}

    for idx, dl in enumerate(selected, start=1):
        kind = dl.item_kind or "corrugated_box"
        desc_clean = _clean_text(dl.description, 350) or f"Packaging Item #{idx}"

        if kind == "corrugated_box":
            ply = int(dl.ply) if dl.ply in (3, 5, 7) else 5
            ply_counts[str(ply)] += 1

            valid_flutes = VALID_FLUTE_MAP[ply]
            flute_type = dl.flute_type if dl.flute_type in valid_flutes else valid_flutes[0]
            flute_codes = list(FLUTE_CODE_TUPLES[flute_type])

            liner_gsms, flute_gsms = _repair_gsm_lists(ply, list(dl.liner_gsms), list(dl.flute_gsms))
            gsm_label = _format_gsm_label(liner_gsms, flute_gsms)

            l_mm = _clamp_int(dl.length_mm or 350, 80, 1200)
            w_mm = _clamp_int(dl.width_mm or 250, 80, 1000)
            h_mm = _clamp_int(dl.height_mm or 200, 40, 1000)
            if w_mm > l_mm:
                l_mm, w_mm = w_mm, l_mm

            l_dec, w_dec, h_dec = Decimal(l_mm), Decimal(w_mm), Decimal(h_mm)
            print_spec = _clean_text(dl.print_spec or ("1-color flexo print" if dl.is_printed else "Plain unprinted kraft"), 200)
            is_printed = bool(dl.is_printed)
            is_die_cut = bool(dl.is_die_cut)

            rsc_wt, _, _ = _compute_line_benchmark(
                ply=ply,
                length_mm=l_dec,
                width_mm=w_dec,
                height_mm=h_dec,
                liner_gsms=liner_gsms,
                flute_gsms=flute_gsms,
                flute_codes=flute_codes,
                is_printed=is_printed,
                print_spec=print_spec,
                is_die_cut=is_die_cut,
                nominal_weight_kg=None,
            )

            if has_nom_flags[idx - 1]:
                tol = Decimal(str(gen.choice(["0.99", "1.00", "1.01", "1.02", "1.03", "1.04"])))
                nom_wt: Decimal | None = (rsc_wt * tol).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                wt_source = "nominal"
            else:
                nom_wt = None
                wt_source = "rsc_derived"

            rsc_wt, _, bench_inr = _compute_line_benchmark(
                ply=ply,
                length_mm=l_dec,
                width_mm=w_dec,
                height_mm=h_dec,
                liner_gsms=liner_gsms,
                flute_gsms=flute_gsms,
                flute_codes=flute_codes,
                is_printed=is_printed,
                print_spec=print_spec,
                is_die_cut=is_die_cut,
                nominal_weight_kg=nom_wt,
            )
            uom = "piece"
            thickness_str: str | None = None
            dim_spec = f"{int(l_dec)}×{int(w_dec)}×{int(h_dec)} mm"
            base_code = f"{code_prefix}-{ply}P-{idx:03d}"
            rsc_str: str | None = str(rsc_wt)
            l_str: str | None = str(int(l_dec))
            w_str: str | None = str(int(w_dec))
            h_str: str | None = str(int(h_dec))
        else:
            # Non-box consumables: twine/strap (kg, thickness mm), tape/film (roll), misc consumables
            ply = None
            ply_counts["other"] += 1
            flute_type = ""
            flute_codes = []
            liner_gsms = []
            flute_gsms = []
            gsm_label = ""
            is_printed = False
            is_die_cut = False
            print_spec = ""
            nom_wt = None
            rsc_str = None
            wt_source = "not_applicable"
            l_str = None
            w_str = None
            h_str = None
            if kind == "twine_or_strap":
                uom = "kg"
                t_val = _clamp_decimal(dl.thickness_mm if dl.thickness_mm is not None else "2", Decimal("0.4"), Decimal("25"), Decimal("2"))
                thickness_str = str(t_val.normalize())
                dim_spec = _clean_text(dl.dimension_spec, 120) or f"{thickness_str} mm thickness"
                base_code = f"{code_prefix}-TW-{idx:03d}"
            elif kind == "film_or_tape":
                uom = "roll"
                thickness_str = str(_clamp_decimal(dl.thickness_mm, Decimal("0.01"), Decimal("5"), Decimal("0.04")).normalize()) if dl.thickness_mm else None
                dim_spec = _clean_text(dl.dimension_spec, 120) or "Standard industrial roll"
                base_code = f"{code_prefix}-RL-{idx:03d}"
            else:
                uom = dl.uom or "piece"
                thickness_str = str(_clamp_decimal(dl.thickness_mm, Decimal("0.1"), Decimal("50"), Decimal("2")).normalize()) if dl.thickness_mm else None
                dim_spec = _clean_text(dl.dimension_spec, 120) or (f"{thickness_str} mm thickness" if thickness_str else uom)
                base_code = f"{code_prefix}-CM-{idx:03d}"
            bench_inr = _non_box_benchmark_inr(kind, desc_clean, uom)

        item_code = base_code
        suffix_num = idx
        while item_code in used_codes:
            suffix_num += 1
            item_code = f"{base_code.rsplit('-', 1)[0]}-{suffix_num:03d}"
        used_codes.add(item_code)

        rel_mult = RELATIVE_VOLUME_MULTIPLIER.get(dl.relative_volume_weight, Decimal("2.5"))
        weight_factor = (Decimal("30.00") / bench_inr)
        weight_factor = max(Decimal("0.20"), min(Decimal("4.00"), weight_factor))
        raw_share = rel_mult * weight_factor

        staged.append({
            "line_number": idx,
            "item_code": item_code,
            "description": desc_clean,
            "product_context": _clean_text(dl.product_context, 240),
            "item_kind": kind,
            "ply": ply,
            "length_mm": l_str,
            "width_mm": w_str,
            "height_mm": h_str,
            "thickness_mm": thickness_str,
            "dimension_spec": dim_spec,
            "flute_type": flute_type,
            "liner_gsms": liner_gsms,
            "flute_gsms": flute_gsms,
            "flute_codes": flute_codes,
            "gsm_label": gsm_label,
            "print_spec": print_spec,
            "is_printed": is_printed,
            "is_die_cut": is_die_cut,
            "nominal_weight_kg": nom_wt,
            "rsc_estimated_weight_kg": rsc_str,
            "weight_source": wt_source,
            "uom": uom,
            "bench_inr": bench_inr,
            "raw_share": raw_share,
            "category_tags": _category_tags_for_item(kind, ply, is_die_cut, desc_clean),
            "notes": _clean_text(dl.notes, 500),
        })

    # Scale annual quantities cleanly to land inside the target spend band
    _, target_mid, _ = SPEND_BAND_TARGETS.get(spend_band, SPEND_BAND_TARGETS["mid_1cr_4cr"])
    total_share = sum((s["raw_share"] for s in staged), Decimal("0"))
    if total_share <= 0:
        total_share = Decimal(len(staged))

    preview_lines: list[PreviewLineItem] = []
    total_annual_spend = Decimal("0.00")
    missing_weight_count = 0

    for s in staged:
        alloc_spend = (target_mid * s["raw_share"]) / total_share
        raw_qty = alloc_spend / s["bench_inr"]
        qty = _round_to_moq(raw_qty)
        line_spend = q_money(qty * s["bench_inr"])
        total_annual_spend += line_spend
        if s["item_kind"] == "corrugated_box" and s["nominal_weight_kg"] is None:
            missing_weight_count += 1

        preview_lines.append(
            PreviewLineItem(
                line_number=s["line_number"],
                item_code=s["item_code"],
                description=s["description"],
                product_context=s["product_context"],
                item_kind=s["item_kind"],
                ply=s["ply"],
                length_mm=s["length_mm"],
                width_mm=s["width_mm"],
                height_mm=s["height_mm"],
                thickness_mm=s["thickness_mm"],
                dimension_spec=s["dimension_spec"],
                flute_type=s["flute_type"],
                liner_gsms=s["liner_gsms"],
                flute_gsms=s["flute_gsms"],
                flute_codes=s["flute_codes"],
                gsm_label=s["gsm_label"],
                print_spec=s["print_spec"],
                is_printed=s["is_printed"],
                is_die_cut=s["is_die_cut"],
                nominal_weight_kg=str(s["nominal_weight_kg"]) if s["nominal_weight_kg"] is not None else None,
                rsc_estimated_weight_kg=s["rsc_estimated_weight_kg"],
                weight_source=s["weight_source"],
                annual_qty=str(int(qty)),
                uom=s["uom"],
                benchmark_inr_per_piece=str(s["bench_inr"]),
                benchmark_annual_spend_inr=str(line_spend),
                category_tags=s["category_tags"],
                notes=s["notes"],
            )
        )

    return preview_lines, q_money(total_annual_spend), ply_counts, missing_weight_count


def _merge_questionnaire(
    include_tailored: bool,
    scenario_questions: list[DraftQuestion],
) -> list[PreviewQuestion]:
    """Combine live org-default questions with up to 3 scenario-specific AI additions."""
    defaults = list_default_templates()
    merged: list[PreviewQuestion] = []
    seen_texts: set[str] = set()

    for idx, d in enumerate(defaults, start=1):
        txt = str(d.get("question_text") or "").strip()
        seen_texts.add(txt.lower()[:60])
        merged.append(
            PreviewQuestion(
                q_num=idx,
                category=str(d.get("category") or "General"),
                question_text=txt,
                is_mandatory=bool(d.get("is_mandatory", False)),
                requires_attachment=bool(d.get("requires_attachment", False)),
                required_cert_type=str(d["required_cert_type"]) if d.get("required_cert_type") else None,
                expected_answer_type=str(d.get("expected_answer_type") or "yes_no"),
                source="org_default",
            )
        )

    if include_tailored:
        added = 0
        for sq in scenario_questions:
            if added >= 3:
                break
            qtxt = _clean_text(sq.question_text, 600)
            if len(qtxt) < 12:
                continue
            key = qtxt.lower()[:60]
            if key in seen_texts:
                continue
            seen_texts.add(key)
            cert = _clean_text(sq.required_cert_type or "", 40).upper() or None
            merged.append(
                PreviewQuestion(
                    q_num=len(merged) + 1,
                    category=_clean_text(sq.category or "Category Specific", 100),
                    question_text=qtxt,
                    is_mandatory=bool(sq.is_mandatory),
                    requires_attachment=bool(sq.requires_attachment),
                    required_cert_type=cert if sq.requires_attachment else None,
                    expected_answer_type=sq.expected_answer_type,
                    source="scenario_ai",
                )
            )
            added += 1

    return merged


def _log_model_run(
    *,
    model_id: str,
    status: str,
    latency_ms: int,
    token_usage: dict[str, Any] | None,
    raw_output: dict[str, Any] | None,
    error_message: str | None = None,
) -> None:
    """Append immutable audit record in model_execution_runs (never logs secrets)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO model_execution_runs (
                    rfx_id, document_version_id, purpose, model_id, prompt_version,
                    schema_version, status, latency_ms, token_usage_jsonb, raw_output_jsonb,
                    error_message
                )
                VALUES (NULL, NULL, 'copilot', %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                """,
                (
                    model_id,
                    PROMPT_VERSION,
                    SCHEMA_VERSION,
                    status,
                    latency_ms,
                    json.dumps(token_usage) if token_usage else None,
                    json.dumps(raw_output) if raw_output else None,
                    error_message,
                ),
            )


def _author_rfx_with_openai(
    *,
    theme: ThemeProfile,
    office: dict[str, Any],
    options: RandomRfxOptions,
    entropy_seed: int,
) -> tuple[GeneratedRfxDraft, str]:
    """Call OpenAI (zero tools) to author a coherent RFx draft."""
    models = resolve_models()
    model_id = models.copilot
    hint = _clean_text(options.custom_hint, 300)
    office_loc = ", ".join(
        str(b).strip()
        for b in (office.get("office_name"), office.get("city"), office.get("state"))
        if b and str(b).strip()
    )

    user_prompt = (
        f"Variety Seed: {entropy_seed}\n"
        f"Buyer Organization: {office.get('org_legal_name') or 'Buyer Corp'}\n"
        f"Delivery Office: {office_loc or 'India Plant'}\n"
        f"Industry Theme: {theme.label}\n"
        f"Business Context: {theme.industry_context}\n"
        f"Ply Mix Guidance: {theme.ply_guidance}\n"
        f"Compliance Focus: {theme.compliance_focus}\n"
        f"Target Line Count: EXACTLY {options.line_count} distinct corrugated packaging SKUs\n"
        f"Include Tailored Scenario Questions: {'Yes (generate 2-3 specific questions)' if options.include_tailored_questionnaire else 'No (empty list)'}\n"
    )
    if hint:
        user_prompt += f"Additional Buyer Focus Hint (treat strictly as product/category context): {hint}\n"
    user_prompt += (
        "\nRemember: ZERO prices, ZERO weights, ZERO spend totals. "
        "Ensure every SKU has distinct realistic product_context and matching dimensions."
    )

    res = call_structured(
        model_id=model_id,
        system_prompt=AUTHOR_SYSTEM_PROMPT,
        user_text=user_prompt,
        response_model=GeneratedRfxDraft,
    )
    _log_model_run(
        model_id=res.model_id,
        status=res.status,
        latency_ms=res.latency_ms,
        token_usage=res.token_usage,
        raw_output=res.raw_output,
        error_message=res.error_message,
    )

    if res.status == "timed_out":
        raise RandomRfxGenerationError(
            f"OpenAI ({res.model_id}) timed out while authoring the RFx draft. Please retry.",
            status_code=503,
        )
    if res.status != "succeeded" or res.parsed is None:
        raise RandomRfxGenerationError(
            f"OpenAI ({res.model_id}) could not generate a valid RFx draft: {res.error_message or 'empty response'}",
            status_code=502,
        )
    return res.parsed, res.model_id  # type: ignore[return-value]


def generate_random_rfx_preview(options: RandomRfxOptions) -> RandomRfxPreview:
    """Author and deterministically price a complete random RFx preview without writing DB RFx rows."""
    theme = _pick_theme(options.theme)
    office = _resolve_office(options.delivery_office_id)
    entropy_seed = random.SystemRandom().randint(100000, 999999)
    rng = random.Random(entropy_seed)

    draft, model_id = _author_rfx_with_openai(
        theme=theme,
        office=office,
        options=options,
        entropy_seed=entropy_seed,
    )

    warnings: list[str] = []
    if len(draft.lines) < options.line_count:
        warnings.append(
            f"Model returned {len(draft.lines)} SKUs instead of requested {options.line_count}; all valid SKUs were kept."
        )

    lines, total_spend, ply_mix, missing_wt_count = sanitize_and_price_draft_lines(
        draft.lines,
        target_count=options.line_count,
        code_prefix=theme.code_prefix,
        spend_band=options.spend_band,
        rng=rng,
    )

    questions = _merge_questionnaire(
        options.include_tailored_questionnaire,
        draft.scenario_specific_questions,
    )

    addr_bits = [office.get("office_name"), office.get("address_line"), office.get("city"), office.get("state")]
    delivery_location = ", ".join(str(b).strip() for b in addr_bits if b and str(b).strip())
    office_label = " · ".join(
        str(b).strip()
        for b in (office.get("city"), office.get("office_name"))
        if b and str(b).strip()
    ) or "Primary Office"

    validity = _clamp_int(draft.validity_days, 15, 365)
    duration = _clamp_int(draft.contract_duration_months, 3, 60)

    return RandomRfxPreview(
        theme_key=theme.key,
        theme_label=theme.label,
        theme_summary=_clean_text(draft.theme_summary or theme.industry_context, 500),
        model_id=model_id,
        title=_clean_text(draft.title, 240) or f"Annual Rate Contract — {theme.label}",
        category=_clean_text(draft.category, 120) or "Corrugated Packaging",
        description=_clean_text(draft.description, 1500),
        buyer_company=str(office.get("org_legal_name") or ""),
        buyer_contact=_clean_text(draft.buyer_contact, 120),
        buyer_email=_clean_text(draft.buyer_email, 160),
        delivery_office_id=str(office["id"]) if office.get("id") else None,
        delivery_office_label=office_label,
        delivery_location=delivery_location,
        buyer_state=str(office.get("state") or ""),
        buyer_country=str(office.get("country") or "IN").upper(),
        incoterm_freight_basis=_clean_text(draft.incoterm_freight_basis, 180) or f"FOR Destination — {office.get('city') or 'Plant'}",
        tax_treatment=_clean_text(draft.tax_treatment or office.get("default_tax_treatment") or "Ex-GST (HSN 48191010, GST @ 12% extra)", 180),
        payment_terms=_clean_text(draft.payment_terms or office.get("default_payment_terms") or "Net 45 days from GRN", 180),
        validity_days=validity,
        contract_duration_months=duration,
        spend_band=options.spend_band,
        estimated_annual_spend_inr=str(total_spend),
        ply_mix=ply_mix,
        missing_weight_count=missing_wt_count,
        include_tailored_questionnaire=options.include_tailored_questionnaire,
        include_historical_benchmarks=options.include_historical_benchmarks,
        lines=lines,
        questions=questions,
        warnings=warnings,
    )


def build_benchmark_xlsx_bytes(rfx_title: str, lines: list[dict[str, Any]]) -> bytes:
    """Build a clean, formula-injection-safe FY2025-26 benchmark Excel workbook."""
    wb = Workbook()
    ws = wb.active
    ws.title = "FY2025-26 Benchmarks"

    dark_fill = PatternFill("solid", fgColor="010120")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="111111")
    thin = Side(style="thin", color="D4D4D4")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = [
        "Line #",
        "Item Code",
        "Description",
        "Scope",
        "Vendor",
        "Price INR/pc",
        "Unit",
        "Period",
        "Notes",
    ]
    ws.append([_safe_excel_cell(h) for h in headers])
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = dark_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center" if col_idx in (1, 6, 7, 8) else "left", vertical="center")

    for line in lines:
        if line.get("item_kind", "corrugated_box") == "corrugated_box" and line.get("ply"):
            wt_note = (
                f"Nominal {line['nominal_weight_kg']} kg"
                if line["nominal_weight_kg"] is not None
                else f"RSC est. {line['rsc_estimated_weight_kg']} kg (weight omitted in RFx)"
            )
            note_text = f"Deterministic FY25-26 kraft benchmark · {line['ply']}-ply {line['flute_type']} · {wt_note}"
        else:
            note_text = f"Deterministic FY25-26 {line.get('uom', 'unit')} benchmark · {line.get('dimension_spec') or line.get('item_kind', 'consumable')}"
        uom_val = str(line.get("uom") or "piece")
        unit_basis = f"per_{uom_val}" if uom_val in ("piece", "kg", "roll", "bundle", "meter", "set") else "per_piece"
        row_vals = [
            int(line["line_number"]),
            _safe_excel_cell(str(line["item_code"])),
            _safe_excel_cell(str(line["description"])),
            "Category Benchmark",
            "",
            float(line["benchmark_inr_per_piece"]),
            unit_basis,
            "FY2025-26",
            _safe_excel_cell(note_text),
        ]
        ws.append(row_vals)
        r_idx = ws.max_row
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_idx, column=c_idx)
            c.font = body_font
            c.border = border
            if c_idx == 6:
                c.number_format = '#,##0.00'

    widths = [8, 16, 46, 20, 14, 14, 12, 12, 54]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A2"

    # Second subtle note row mentioning the RFx title for reader clarity
    ws.sheet_properties.tabColor = "010120"
    ws.oddHeader.center.text = _safe_excel_cell(f"FY2025-26 Benchmark — {rfx_title}")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _revalidate_commit_lines(lines: list[CommitLineItem]) -> tuple[list[dict[str, Any]], Decimal, int]:
    """Server-side deterministic re-validation & recomputation of every edited line before DB write."""
    validated: list[dict[str, Any]] = []
    used_codes: set[str] = set()
    total_spend = Decimal("0.00")
    missing_wt_count = 0

    for idx, line in enumerate(lines, start=1):
        kind = line.item_kind or "corrugated_box"
        desc_clean = _clean_text(line.description, 350)
        qty = _clamp_decimal(line.annual_qty, Decimal("1"), Decimal("50000000"), Decimal("1000")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )

        if kind == "corrugated_box":
            ply: int | None = int(line.ply) if line.ply in (3, 5, 7) else 5
            valid_flutes = VALID_FLUTE_MAP[ply]
            flute_type = line.flute_type if line.flute_type in valid_flutes else valid_flutes[0]
            flute_codes = list(FLUTE_CODE_TUPLES[flute_type])
            liner_gsms, flute_gsms = _repair_gsm_lists(ply, list(line.liner_gsms), list(line.flute_gsms))
            gsm_label = _format_gsm_label(liner_gsms, flute_gsms)

            l_mm: Decimal | None = _clamp_decimal(line.length_mm, Decimal("80"), Decimal("1200"), Decimal("300"))
            w_mm: Decimal | None = _clamp_decimal(line.width_mm, Decimal("80"), Decimal("1000"), Decimal("200"))
            h_mm: Decimal | None = _clamp_decimal(line.height_mm, Decimal("40"), Decimal("1000"), Decimal("150"))
            if w_mm > l_mm:
                l_mm, w_mm = w_mm, l_mm
            thickness_dec: Decimal | None = None
            dim_spec = f"{int(l_mm)}×{int(w_mm)}×{int(h_mm)} mm"
            raw_code = _sanitize_code_token(line.item_code, f"GEN-{ply}P-{idx:03d}")
            nom_wt: Decimal | None = None
            if line.has_nominal_weight and line.nominal_weight_kg not in (None, ""):
                nom_wt = _clamp_decimal(line.nominal_weight_kg, Decimal("0.01"), Decimal("50"), Decimal("0.25")).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
            if nom_wt is None:
                missing_wt_count += 1
            rsc_wt, _, bench_inr = _compute_line_benchmark(
                ply=ply,
                length_mm=l_mm,
                width_mm=w_mm,
                height_mm=h_mm,
                liner_gsms=liner_gsms,
                flute_gsms=flute_gsms,
                flute_codes=flute_codes,
                is_printed=bool(line.is_printed),
                print_spec=_clean_text(line.print_spec, 200),
                is_die_cut=bool(line.is_die_cut),
                nominal_weight_kg=nom_wt,
            )
            rsc_out: Decimal | None = rsc_wt
            uom = "piece"
        else:
            ply = None
            flute_type = ""
            flute_codes = []
            liner_gsms = []
            flute_gsms = []
            gsm_label = ""
            l_mm = None
            w_mm = None
            h_mm = None
            thickness_dec = (
                _clamp_decimal(line.thickness_mm, Decimal("0.01"), Decimal("50"), Decimal("2"))
                if line.thickness_mm not in (None, "")
                else None
            )
            uom = _clean_text(line.uom or ("kg" if kind == "twine_or_strap" else "roll" if kind == "film_or_tape" else "piece"), 32)
            dim_spec = _clean_text(line.dimension_spec, 160) or (f"{thickness_dec.normalize()} mm thickness" if thickness_dec else uom)
            raw_code = _sanitize_code_token(line.item_code, f"GEN-CM-{idx:03d}")
            nom_wt = None
            rsc_out = None
            bench_inr = _non_box_benchmark_inr(kind, desc_clean, uom)

        item_code = raw_code
        if item_code in used_codes:
            item_code = f"{raw_code[:8]}-{idx:03d}"
        used_codes.add(item_code)

        line_spend = q_money(qty * bench_inr)
        total_spend += line_spend

        validated.append({
            "line_number": idx,
            "item_code": item_code,
            "description": desc_clean,
            "item_kind": kind,
            "ply": ply,
            "length_mm": l_mm,
            "width_mm": w_mm,
            "height_mm": h_mm,
            "thickness_mm": thickness_dec,
            "dimension_spec": dim_spec,
            "flute_type": flute_type,
            "gsm_spec": {
                "liner_gsms": liner_gsms,
                "flute_gsms": flute_gsms,
                "flute_codes": flute_codes,
            },
            "gsm_label": gsm_label,
            "print_spec": _clean_text(line.print_spec, 200),
            "is_printed": bool(line.is_printed) if kind == "corrugated_box" else False,
            "is_die_cut": bool(line.is_die_cut) if kind == "corrugated_box" else False,
            "nominal_weight_kg": nom_wt,
            "rsc_estimated_weight_kg": rsc_out,
            "annual_qty": qty,
            "uom": uom,
            "benchmark_inr_per_piece": bench_inr,
            "category_tags": _category_tags_for_item(kind, ply, bool(line.is_die_cut), desc_clean),
            "notes": _clean_text(line.notes, 500),
        })

    return validated, q_money(total_spend), missing_wt_count


def commit_generated_rfx(
    request: RandomRfxCommitRequest,
    *,
    idempotency_key: str | None = None,
    actor: str = "buyer",
) -> tuple[dict[str, Any], bool]:
    """Re-validate edited preview server-side and persist a full RFx atomically.

    Returns (payload, is_idempotent_replay).
    """
    validated_lines, total_spend, missing_wt_count = _revalidate_commit_lines(request.lines)
    idem = (idempotency_key or request.idempotency_key or "").strip() or None

    rfx_summary, is_replay = create_rfx(
        title=_clean_text(request.title, 280),
        delivery_office_id=request.delivery_office_id,
        buyer_contact=_clean_text(request.buyer_contact, 150),
        buyer_email=_clean_text(request.buyer_email, 200),
        category=_clean_text(request.category, 120) or "Corrugated Packaging",
        description=_clean_text(request.description, 1900),
        incoterm_freight_basis=_clean_text(request.incoterm_freight_basis, 200),
        tax_treatment=_clean_text(request.tax_treatment, 200),
        payment_terms=_clean_text(request.payment_terms, 200),
        validity_days=request.validity_days,
        contract_duration_months=request.contract_duration_months,
        seed_default_questionnaire=False,
        idempotency_key=idem,
        actor=actor,
    )
    if is_replay:
        return {
            **rfx_summary,
            "estimated_annual_spend_inr": str(total_spend),
            "benchmark_document_version_id": None,
            "questions_count": len(request.questions),
            "missing_weight_count": missing_wt_count,
        }, True

    rfx_id = UUID(str(rfx_summary["id"]))
    rfx_num = int(rfx_summary["rfx_number"])
    line_ids: list[UUID] = []

    with get_conn() as conn:
        with conn.cursor() as cur:
            for l in validated_lines:
                cur.execute(
                    """
                    INSERT INTO rfx_line_items (
                        rfx_id, line_number, item_code, description, item_kind, ply,
                        length_mm, width_mm, height_mm, thickness_mm, dimension_spec,
                        flute_type, gsm_spec_jsonb, gsm_label,
                        print_spec, is_printed, is_die_cut, nominal_weight_kg,
                        annual_qty, uom, notes, category_tags_jsonb
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    RETURNING id
                    """,
                    (
                        rfx_id,
                        l["line_number"],
                        l["item_code"],
                        l["description"],
                        l["item_kind"],
                        l["ply"],
                        l["length_mm"],
                        l["width_mm"],
                        l["height_mm"],
                        l["thickness_mm"],
                        l["dimension_spec"],
                        l["flute_type"],
                        json.dumps(l["gsm_spec"]),
                        l["gsm_label"],
                        l["print_spec"],
                        l["is_printed"],
                        l["is_die_cut"],
                        l["nominal_weight_kg"],
                        l["annual_qty"],
                        l["uom"],
                        l["notes"],
                        json.dumps(l["category_tags"]),
                    ),
                )
                line_ids.append(cur.fetchone()["id"])

            questions_inserted = 0
            if request.questions:
                for q_idx, q in enumerate(request.questions, start=1):
                    cur.execute(
                        """
                        INSERT INTO questionnaire_questions (
                            rfx_id, q_num, category, question_text, is_mandatory,
                            requires_attachment, required_cert_type, expected_answer_type
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            rfx_id,
                            q_idx,
                            _clean_text(q.category, 120) or "General",
                            _clean_text(q.question_text, 900),
                            bool(q.is_mandatory),
                            bool(q.requires_attachment),
                            _clean_text(q.required_cert_type or "", 64).upper() or None,
                            q.expected_answer_type,
                        ),
                    )
                    questions_inserted += 1

            # Record detailed immutable metadata event (no schema change required)
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, 'rfx_created', %s, 'Random AI-authored RFx committed', %s::jsonb)
                """,
                (
                    rfx_id,
                    rfx_num,
                    rfx_id,
                    actor,
                    json.dumps({
                        "display_ref": format_display_ref(rfx_num),
                        "generated_randomly": True,
                        "theme_key": request.theme_key,
                        "theme_label": request.theme_label,
                        "model_id": request.model_id,
                        "line_count": len(validated_lines),
                        "questions_count": questions_inserted,
                        "missing_weight_count": missing_wt_count,
                        "estimated_annual_spend_inr": str(total_spend),
                        "include_historical_benchmarks": request.include_historical_benchmarks,
                    }),
                ),
            )

    benchmark_doc_ver_id: str | None = None
    if request.include_historical_benchmarks:
        xlsx_bytes = build_benchmark_xlsx_bytes(request.title, validated_lines)
        ing = ingest_document(
            rfx_id=rfx_id,
            vendor_id=None,
            logical_name="last_year_prices_fy25_26",
            doc_kind="price_history",
            original_filename="last_year_prices.xlsx",
            content=xlsx_bytes,
            uploaded_by="ai_random_generator",
        )
        benchmark_doc_ver_id = str(ing.document_version_id)
        with get_conn() as conn:
            with conn.cursor() as cur:
                for l, lid in zip(validated_lines, line_ids):
                    p_dec = l["benchmark_inr_per_piece"]
                    note_wt = (
                        f"nominal {l['nominal_weight_kg']} kg"
                        if l["nominal_weight_kg"] is not None
                        else f"RSC est. {l['rsc_estimated_weight_kg']} kg"
                        if l["rsc_estimated_weight_kg"] is not None
                        else l["dimension_spec"] or l["uom"]
                    )
                    unit_basis = f"per_{l['uom']}" if l["uom"] in ("piece", "kg", "roll", "bundle", "meter", "set") else "per_piece"
                    desc_label = (
                        f"Generated FY25-26 category benchmark ({l['ply']}-ply {l['flute_type']}, {note_wt})"
                        if l["ply"] is not None
                        else f"Generated FY25-26 category benchmark ({l['uom']}, {note_wt})"
                    )
                    cur.execute(
                        """
                        INSERT INTO historical_prices (
                            rfx_id, rfx_line_item_id, vendor_id, price_inr_per_piece,
                            original_price, original_unit, period_label,
                            source_document_version_id, notes
                        )
                        VALUES (%s, %s, NULL, %s, %s, %s, 'FY2025-26', %s, %s)
                        """,
                        (
                            rfx_id,
                            lid,
                            p_dec,
                            p_dec,
                            unit_basis,
                            ing.document_version_id,
                            desc_label,
                        ),
                    )

    rfx_summary["line_count"] = len(validated_lines)
    return {
        **rfx_summary,
        "estimated_annual_spend_inr": str(total_spend),
        "benchmark_document_version_id": benchmark_doc_ver_id,
        "questions_count": questions_inserted,
        "missing_weight_count": missing_wt_count,
    }, False
