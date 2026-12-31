#!/usr/bin/env python3
"""Idempotent seed script for org-wide vendor history & structured buyer feedback notes.

Kept strictly inside `scripts/` (never imported by `backend/` or `frontend/src/`) so
application code stays 100% free of hardcoded vendor names or predetermined rankings.

Features:
- Seeds 99 new chronological buyer feedback notes across all 10 active vendors
  (A–E and E2E-A–E2E-E), giving every vendor 8–14 total notes (104 including 5 existing).
- Uses `structured_traits_jsonb.seed_key` for strict idempotency (zero duplicates on re-run).
- Embeds clear, realistic multi-dimensional strengths, weaknesses, and temporal trends so
  deterministic rankings reveal overall tiers and best-fit procurement areas.
- `--update-profiles`: fills only empty/unknown/NULL logistics fields on vendors A–E.
- `--enrich-existing-notes`: appends immutable revision v2 with structured traits onto the
  5 existing E2E-* manual notes while preserving verbatim `raw_note`.
- `--dry-run`: prints planned counts and projected ranking table without writing to DB.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn


def _dt(iso_date: str) -> datetime:
    """Parse YYYY-MM-DD into UTC TIMESTAMPTZ at 10:00."""
    return datetime.fromisoformat(f"{iso_date}T10:00:00+00:00").astimezone(timezone.utc)


def _n(
    seed_key: str,
    date: str,
    period: str,
    area: str,
    sentiment: str,
    score_signal: int,
    raw_note: str,
    cleaned_summary: str,
    tags: list[str],
    strengths: list[str] | None = None,
    watchouts: list[str] | None = None,
    quirks: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "seed_key": seed_key,
        "created_at": _dt(date),
        "raw_note": raw_note,
        "cleaned_summary": cleaned_summary,
        "tags": tags,
        "structured_traits": {
            "seed_key": seed_key,
            "period": period,
            "area": area,
            "sentiment": sentiment,
            "score_signal": score_signal,
            "strengths": strengths or [],
            "watchouts": watchouts or [],
            "quirks": quirks or [],
        },
    }


# Fill ONLY empty / 'unknown' / NULL profile fields for vendors A–E (never overwrite manual edits).
PROFILE_PRIORS: dict[str, dict[str, Any]] = {
    "A": {
        "origin_city": "Pune",
        "origin_state": "Maharashtra",
        "origin_country": "IN",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 6,
        "typical_credit_days": 45,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "notes": "Pune (Chakan corridor) automated 3/5/7-ply supplier. FOR delivered, Net 45, strong ISO/ECT audit hygiene, structured Excel quotes (per 100 pcs).",
        "structured_persona_jsonb": {
            "archetype": "balanced_reliable_for_delivered",
            "strengths": ["Audit-ready compliance", "FOR delivered predictability", "Net 45 credit", "Consistent 5/7-ply quality"],
            "watchouts": ["Base price slightly above low-cost interstate mills"],
            "quirks": ["Quotes per 100 pieces in 2-sheet merged-header Excel"],
        },
    },
    "B": {
        "origin_city": "Ahmedabad",
        "origin_state": "Gujarat",
        "origin_country": "IN",
        "default_currency": "USD",
        "shipping_responsibility": "buyer_ex_works",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 10,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.6",
        "notes": "Ahmedabad export-oriented corrugator. Lowest sticker prices quoted in USD/pc with 4.5% conditional rebate > USD 380k. Compliance risk: expired ISO 9001 & missing NABL ECT.",
        "structured_persona_jsonb": {
            "archetype": "cheapest_sticker_compliance_risk",
            "strengths": ["Lowest USD base price", "Large export capacity", "4.5% conditional volume rebate"],
            "watchouts": ["Expired ISO 9001 cert", "Missing promised NABL ECT report", "USD FX exposure", "Unknown interstate freight"],
            "quirks": ["Hides conditional volume rebate in PDF footnote"],
        },
    },
    "C": {
        "origin_city": "Nashik",
        "origin_state": "Maharashtra",
        "origin_country": "IN",
        "default_currency": "INR",
        "shipping_responsibility": "buyer_ex_works",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 7,
        "typical_credit_days": 30,
        "typical_tax_basis": "inclusive",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "notes": "Nashik mid-market 3/5-ply supplier. Sends Word-doc prose quotes (often GST-inclusive, skips 2–3 SKUs). Reliable secondary option once bundle counts & freight are confirmed.",
        "structured_persona_jsonb": {
            "archetype": "mid_market_incomplete_prose",
            "strengths": ["Fair mid-market rates", "GST-inclusive budgeting", "Same-state Maharashtra"],
            "watchouts": ["Incomplete SKU coverage", "Unstated bundle sizes", "Prior GSM substitution", "Expired FSC (optional)"],
            "quirks": ["Commercials buried inside Word doc prose paragraphs"],
        },
    },
    "D": {
        "origin_city": "Pune (Bhosari)",
        "origin_state": "Maharashtra",
        "origin_country": "IN",
        "default_currency": "INR",
        "shipping_responsibility": "shared",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 5,
        "typical_credit_days": 45,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "notes": "Local Pune (Bhosari) kraft & die-cut specialist. Fastest 5-day turnaround, Net 45 credit, flat ₹0.85/pc local freight, ₹3.50/kg die-cut surcharge. Uses printed per-kg rate cards.",
        "structured_persona_jsonb": {
            "archetype": "local_express_diecut_specialist",
            "strengths": ["5-day urgent turnaround", "Die-cut & partition accuracy", "Net 45 credit", "Predictable local freight"],
            "watchouts": ["Manual photographed per-kg rate cards", "Extra die-cut surcharge"],
            "quirks": ["Prices per kg by ply & print type on printed sheet"],
        },
    },
    "E": {
        "origin_city": "Vapi",
        "origin_state": "Gujarat",
        "origin_country": "IN",
        "default_currency": "INR",
        "shipping_responsibility": "buyer_ex_works",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 9,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.5",
        "notes": "Vapi Gujarat email-only supplier. Sends terse 'same as last year' shorthand with freight extra & incomplete quality documentation. Spot-only legacy backup.",
        "structured_persona_jsonb": {
            "archetype": "informal_high_risk_spot_only",
            "strengths": ["Accepts quick legacy repeat spot POs"],
            "watchouts": ["Missing NABL ECT report", "Terse ambiguous email quotes", "Interstate freight excluded", "Inconsistent GSM/moisture"],
            "quirks": ["Replies with shorthand like 'rest same as last year, freight extra'"],
        },
    },
}


# Structured enrichment for the 5 pre-existing E2E-* buyer notes (appended as immutable revision v2).
EXISTING_E2E_ENRICHMENTS: dict[str, dict[str, Any]] = {
    "E2E-A": {
        "cleaned_summary": "Low base INR rates (Ex-Works Coimbatore, freight extra, GST 12% extra, Net 30, 21-day lead time). Strong for planned bulk, unsuitable for urgent replenishment.",
        "tags": ["ex-works", "slow-lead-time", "planned-bulk", "baseline-profile"],
        "structured_traits": {
            "seed_key": "E2E-A:00_existing_enriched",
            "period": "FY2025-26 Q4",
            "area": "pricing",
            "sentiment": "mixed",
            "score_signal": 0,
            "strengths": ["Low base INR rates for planned bulk"],
            "watchouts": ["Ex-Works Coimbatore with 21-day lead time"],
            "quirks": ["Always excludes freight"],
        },
    },
    "E2E-B": {
        "cleaned_summary": "Premium pricing (sometimes USD), same-state Bengaluru FOR delivered in 5 days, Net 45 credit, zero quality rejections in 18 months.",
        "tags": ["express-jit", "zero-defects", "net-45", "baseline-profile"],
        "structured_traits": {
            "seed_key": "E2E-B:00_existing_enriched",
            "period": "FY2025-26 Q4",
            "area": "quality",
            "sentiment": "positive",
            "score_signal": 2,
            "strengths": ["Zero quality rejections in 18 months", "5-day FOR Bengaluru delivery", "Net 45 credit"],
            "watchouts": ["Premium pricing and occasional USD quotes"],
            "quirks": ["Sometimes quotes export USD price list"],
        },
    },
    "E2E-C": {
        "cleaned_summary": "Leads with 6% conditional volume rebate above ₹50L/year award; Net 30, 12-day lead time, MP-to-KA interstate tolls apply.",
        "tags": ["volume-rebate", "interstate-tolls", "bulk-player", "baseline-profile"],
        "structured_traits": {
            "seed_key": "E2E-C:00_existing_enriched",
            "period": "FY2025-26 Q4",
            "area": "pricing",
            "sentiment": "mixed",
            "score_signal": 0,
            "strengths": ["6% conditional rebate above ₹50L/yr"],
            "watchouts": ["Interstate tolls MP→KA", "Conditional rebate lost on split awards"],
            "quirks": ["Markets rebate headline before conditions"],
        },
    },
    "E2E-D": {
        "cleaned_summary": "Sends printed/photographed per-kg rate cards; usually freight- & GST-inclusive, but limited 240 MT/month capacity requires allocation cap.",
        "tags": ["capacity-cap", "inclusive-billing", "per-kg", "baseline-profile"],
        "structured_traits": {
            "seed_key": "E2E-D:00_existing_enriched",
            "period": "FY2025-26 Q4",
            "area": "capacity_flex",
            "sentiment": "mixed",
            "score_signal": 0,
            "strengths": ["Freight and GST typically included"],
            "watchouts": ["Small 240 MT/mo capacity — cap SKU allocation"],
            "quirks": ["Old-school photographed per-kg rate cards"],
        },
    },
    "E2E-E": {
        "cleaned_summary": "Flexible Net 60 credit and tiny urgent MOQs, but casual incomplete emails leave freight/GST vague and often omit ECT test reports.",
        "tags": ["net-60", "missing-docs", "vague-quotes", "baseline-profile"],
        "structured_traits": {
            "seed_key": "E2E-E:00_existing_enriched",
            "period": "FY2025-26 Q4",
            "area": "compliance",
            "sentiment": "negative",
            "score_signal": -1,
            "strengths": ["Net 60 credit", "Zero/low urgent MOQs"],
            "watchouts": ["Frequent missing ECT reports", "Vague freight and GST basis"],
            "quirks": ["Casual email-only shorthand quotes"],
        },
    },
}


# 99 new structured longitudinal notes across all 10 active vendors (8–14 total per vendor).
VENDOR_NOTES_SEED: dict[str, list[dict[str, Any]]] = {
    # ------------------------------------------------------------------
    # COHORT 1: Original Vendors (A–E)
    # Ranking: #1 A (Preferred) > #2 D (Preferred Specialist) > #3 C (Conditional) > #4 B (Watch) > #5 E (High Risk)
    # ------------------------------------------------------------------
    "A": [  # 12 notes -> Target avg ~ +1.33 (Tier 1 · #1 Overall Balanced & Compliance)
        _n("A:01_for_delivery_q1", "2025-02-12", "FY2024-25 Q4", "logistics_freight", "positive", 2,
           "Zero freight surprises all quarter from Sahyadri. Delivered FOR Chakan dock, unloading smooth, e-way bills matched PO.",
           "Consistent FOR-delivered reliability with accurate e-way bills and zero hidden freight add-ons.",
           ["for-delivered", "pune", "e-way-bill"], strengths=["Zero hidden freight surcharges"]),
        _n("A:02_compliance_iso_audit", "2025-04-18", "FY2025-26 Q1", "compliance", "positive", 2,
           "Passed annual supplier audit cleanly. Valid ISO 9001:2015, fire NOC, factory license, and NABL ECT reports submitted 5 days ahead of deadline.",
           "Audit-ready compliance packet delivered early with valid ISO 9001, safety NOCs, and NABL ECT test reports.",
           ["iso-9001", "nabl-ect", "audit-pass"], strengths=["Complete audit-ready compliance pack"]),
        _n("A:03_5ply_quality_hold", "2025-06-05", "FY2025-26 Q1", "quality", "positive", 2,
           "5-ply edible oil & detergent master cartons cleared drop and stack tests at plant with 0.25% minor crease rate vs 0.5% target.",
           "5-ply master cartons exceeded stack/drop specs with 0.25% defect rate (half our threshold).",
           ["5-ply", "low-defects", "quality"], strengths=["0.25% rejection rate on heavy 5-ply"]),
        _n("A:04_net45_billing", "2025-07-22", "FY2025-26 Q2", "credit_terms", "positive", 1,
           "Honored Net 45 from GRN consistently across 18 invoices; zero early-payment chasing from their accounts team.",
           "Clean Net 45 GRN payment discipline with accurate HSN 48191010 GST invoicing.",
           ["net-45", "invoicing", "working-capital"], strengths=["Reliable Net 45 credit terms"]),
        _n("A:05_excel_merged_quirk", "2025-09-10", "FY2025-26 Q2", "communication", "mixed", 0,
           "Sales team responds within 4 hrs, though their 2-sheet quote Excel uses merged headers, subtotals, and per-100-piece units that trip manual copy-paste.",
           "Fast sales responsiveness, but quotes use merged headers and per-100-piece rates requiring careful normalization.",
           ["excel-layout", "per-100-pcs", "responsive"], quirks=["Uses per-100-pc pricing in 2-sheet merged-header Excel"], watchouts=["Easy to misread per-100-pc units manually"]),
        _n("A:06_price_vs_interstate", "2025-10-14", "FY2025-26 Q3", "pricing", "mixed", 0,
           "Base unit rate sits 2-3% above Gujarat mills, but once freight & GST clarity are factored in landed gap narrows to <1%.",
           "Sticker price is 2–3% higher than interstate rivals, though FOR-delivered landed pricing stays highly competitive.",
           ["benchmarking", "landed-cost"], watchouts=["Slightly higher sticker price than Gujarat mills"]),
        _n("A:07_7ply_export_batch", "2025-12-03", "FY2025-26 Q3", "capacity_flex", "positive", 2,
           "Scaled up 7-ply tin & drum export shippers during festival surge without splitting lots or outsourcing board.",
           "Handled peak-season 7-ply export surge in-house with zero stockouts or split-lot delays.",
           ["7-ply", "peak-capacity", "export"], strengths=["Strong in-house 5/7-ply peak capacity"]),
        _n("A:08_otd_q4_review", "2026-02-19", "FY2025-26 Q4", "delivery", "positive", 2,
           "Q4 scorecard: 97.4% OTD across 46 dispatches, 6-day average turnaround on standard cartons.",
           "97.4% on-time delivery across 46 dispatches with predictable 6-day standard lead time.",
           ["otd-97", "6-day-lead", "reliable"], strengths=["97.4% OTD on planned schedules"]),
        _n("A:09_revision_discipline", "2026-04-28", "FY2026-27 Q1", "communication", "positive", 2,
           "When revising 3 SKU rates due to kraft mill hike, Nitin flagged exact changed lines and sent a clean revision table instead of quietly changing the sheet.",
           "Exemplary quote-revision transparency — explicitly highlighted the 3 changed SKUs with supporting rationale.",
           ["revision-hygiene", "transparent"], strengths=["Explicitly flags revised SKU lines"]),
        _n("A:10_sustainability_fsc", "2026-06-30", "FY2026-27 Q1", "sustainability", "positive", 1,
           "Switched outer liners on 4 FMCG lines to FSC-certified recycled blend without increasing BF spec failures; valid FSC renewal submitted.",
           "Maintained valid FSC CoC certification and food-grade low-odor flexo inks on FMCG lines.",
           ["fsc", "food-safe-inks", "sustainability"], strengths=["Valid FSC CoC & food-grade inks"]),
        _n("A:11_rush_moq_note", "2026-09-14", "FY2026-27 Q2", "delivery", "mixed", 0,
           "Handles 6-day routine POs brilliantly; for 48-hour emergency runs they still prefer 3–4 days slot booking compared to local Bhosari converter.",
           "Best for planned 6-day schedules; less agile than Bhosari specialist for sub-48-hour emergency drops.",
           ["rush-limit", "planned-orders"], watchouts=["Needs 3–4 days slot notice on emergency SKUs"]),
        _n("A:12_annual_qbr_2026", "2026-11-20", "FY2026-27 Q3", "compliance", "positive", 2,
           "FY26 QBR: zero disputed debit notes, 100% COAs attached to every lot, approved as primary anchor vendor for annual rate contract.",
           "Zero billing disputes and 100% lot COAs attached; confirmed primary anchor supplier for annual contracts.",
           ["qbr", "primary-anchor", "coa"], strengths=["Zero billing disputes and 100% COA compliance"]),
    ],
    "D": [  # 11 notes -> Target avg ~ +1.00 (Tier 1 · #2 Express Local & Die-Cut Specialist; improving trend)
        _n("D:01_manual_rate_card", "2025-02-04", "FY2024-25 Q4", "communication", "negative", -1,
           "Vikram sent a printed per-kg rate card photographed on WhatsApp/email. Hard to type in and easy to miss the ₹3.50/kg die-cut surcharge footnote.",
           "Quotes arrive as photographed printed per-kg rate cards; footnote surcharges are easy to overlook manually.",
           ["rate-card-photo", "per-kg", "manual"], quirks=["Sends printed per-kg rate card photos"], watchouts=["Manual OCR risk on photographed rate cards"]),
        _n("D:02_invoice_rounding_old", "2025-04-11", "FY2025-26 Q1", "compliance", "mixed", 0,
           "Minor rounding discrepancies on 2 early-2025 invoices between estimated box weight and actual weighbridge slip; resolved within a week.",
           "Early-2025 weighbridge vs estimated-weight rounding gaps resolved promptly after reconciliation.",
           ["weight-billing", "reconciled"], watchouts=["Verify weight basis on per-kg invoices"]),
        _n("D:03_local_rush_save", "2025-06-25", "FY2025-26 Q1", "delivery", "positive", 2,
           "Saved tea pouch line shutdown by delivering 15,000 cartons from Bhosari in 36 hours with zero expediting fee.",
           "Delivered emergency 15,000-carton replenishment in 36 hours without expediting charges.",
           ["urgent-save", "bhosari", "zero-expedite"], strengths=["Fastest emergency turnaround (local Pune)"]),
        _n("D:04_diecut_precision", "2025-08-14", "FY2025-26 Q2", "quality", "positive", 2,
           "Coffee jar 6-cell die-cut dividers fit automated case packers flawlessly; crisp crease lines and zero jam downtime.",
           "Best-in-class die-cut & partition tolerances with zero automated packing-line jams.",
           ["die-cut", "partitions", "quality"], strengths=["Top accuracy on die-cut & partitions"]),
        _n("D:05_flat_freight_clarity", "2025-10-02", "FY2025-26 Q3", "logistics_freight", "positive", 1,
           "Flat ₹0.85/pc local freight inside Pune MIDC makes landed math transparent; zero surprise diesel surcharges.",
           "Transparent flat ₹0.85/pc local freight rate with predictable Pune MIDC scheduling.",
           ["flat-freight", "transparent"], strengths=["Simple flat ₹0.85/pc local freight"]),
        _n("D:06_net45_flex", "2025-12-18", "FY2025-26 Q3", "credit_terms", "positive", 2,
           "Matched our Net 45 GRN payment policy cleanly even on smaller split POs under ₹5L.",
           "Grants Net 45 credit terms consistently across both bulk and smaller split orders.",
           ["net-45", "small-po-friendly"], strengths=["Net 45 even on smaller split POs"]),
        _n("D:07_iso_ect_valid", "2026-02-26", "FY2025-26 Q4", "compliance", "positive", 1,
           "Submitted current ISO 9001:2015 and NABL ECT test report on time with zero missing signatures.",
           "Maintains valid ISO 9001:2015 and NABL ECT documentation for core 3/5/7-ply lines.",
           ["iso-9001", "nabl-ect"], strengths=["Valid ISO & NABL ECT reports"]),
        _n("D:08_price_fair_per_kg", "2026-05-07", "FY2026-27 Q1", "pricing", "positive", 1,
           "Unprinted 3-ply & 5-ply per-kg rates beat Sahyadri on 12 of 15 standard nominal-weight SKUs after adding ₹0.85/pc freight.",
           "Highly competitive per-kg pricing on standard 3/5-ply unprinted SKUs even after local freight.",
           ["per-kg", "competitive"], strengths=["Lowest landed cost on many local 3/5-ply SKUs"]),
        _n("D:09_5day_jit_streak", "2026-07-16", "FY2026-27 Q2", "delivery", "positive", 2,
           "6 consecutive months of <=5-day delivery from Bhosari; 98.5% OTD, best speed among Pune-area suppliers.",
           "98.5% OTD over 6 months with consistent ≤5-day turnaround — fastest local partner.",
           ["5-day-lead", "otd-98", "jit"], strengths=["98.5% OTD and ≤5-day turnaround"]),
        _n("D:10_capacity_7ply_note", "2026-09-29", "FY2026-27 Q2", "capacity_flex", "positive", 1,
           "Flexible on small-batch SKUs and split drops; occasionally needs advance heads-up for very large 7-ply export pallets.",
           "Excels at agile small-to-medium lots and die-cuts; book ahead for heavy 7-ply bulk surges.",
           ["flexible-moq", "small-batch"], watchouts=["Advance notice advised for heavy 7-ply bulk"]),
        _n("D:11_weighbridge_improved", "2026-12-02", "FY2026-27 Q3", "communication", "positive", 2,
           "Started attaching stamped weighbridge sheets with every PDF invoice — zero reconciliation disputes in H2 2026.",
           "Process upgrade eliminated weight-billing disputes completely throughout H2 2026.",
           ["improved", "weighbridge", "zero-disputes"], strengths=["Eliminated prior weight-billing friction"]),
    ],
    "C": [  # 10 notes -> Target avg ~ +0.10 (Tier 2 · #3 Mid-Market Conditional Backup)
        _n("C:01_inclusive_gst_pricing", "2025-02-20", "FY2024-25 Q4", "pricing", "positive", 1,
           "Quotes GST 12% inclusive so sticker prices look high until backed out — actually competitive mid-market pricing on plain 3-ply.",
           "Mid-market competitive rates once 12% inclusive GST is properly stripped out.",
           ["gst-inclusive", "mid-market"], quirks=["Quotes GST 12% inclusive by default"], strengths=["Competitive on standard 3-ply after GST adjustment"]),
        _n("C:02_word_doc_prose", "2025-04-29", "FY2025-26 Q1", "communication", "negative", -1,
           "Sends commercials inside long Word-doc prose paragraphs instead of a pricing table; easy to miss payment/freight caveats.",
           "Word-document prose quotes hide critical commercial terms and slow down bid comparison.",
           ["word-prose", "hard-to-parse"], quirks=["Embeds pricing & terms inside Word prose"], watchouts=["Requires careful clause-by-clause review"]),
        _n("C:03_bundle_ambiguity", "2025-07-08", "FY2025-26 Q2", "communication", "negative", -1,
           "Quoted 'per bundle' on 6 SKUs but only stated bundle size (20 or 25 pcs) on 4 of them — had to chase twice to confirm the other 2.",
           "Inconsistent 'per bundle' quoting with omitted pack counts forced multiple clarification rounds.",
           ["bundle-units", "clarification-needed"], watchouts=["Verify exact bundle count before comparing"]),
        _n("C:04_missing_lines", "2025-09-19", "FY2025-26 Q2", "capacity_flex", "negative", -1,
           "Skipped 3 heavy-duty lines (large 5-ply & 7-ply) in RFx submission without upfront note explaining mill tooling limit.",
           "Leaves 2–3 heavy SKUs unquoted silently; cannot be used as a single-source full-basket supplier.",
           ["partial-coverage", "no-7ply"], watchouts=["Omits heavy SKUs without notice"]),
        _n("C:05_gsm_substitution", "2025-11-12", "FY2025-26 Q3", "quality", "negative", -1,
           "Substituted 140/120/120/120/140 GSM kraft on a 150-GSM line citing mill shortage; flagged by incoming QC before dispatch.",
           "Attempted unauthorized GSM downgrade (150→140 GSM) during mill tightness; watch incoming spec checks.",
           ["gsm-downgrade", "spec-deviation"], watchouts=["Monitor incoming GSM vs PO spec"]),
        _n("C:06_standard_3ply_ok", "2026-01-23", "FY2025-26 Q4", "quality", "positive", 1,
           "Routine 3-ply unprinted trays & biscuit packs arrived clean, dry, and inside dimensional tolerance (0.6% defect rate).",
           "Acceptable, steady quality on standard unprinted 3-ply and mid-weight 5-ply cartons.",
           ["3-ply", "steady-quality"], strengths=["Reliable enough for secondary standard 3-ply"]),
        _n("C:07_delivery_nashik", "2026-04-06", "FY2026-27 Q1", "delivery", "positive", 1,
           "Nashik-to-Pune transit runs reliably around 7 calendar days (93% OTD); good secondary geographic buffer.",
           "Consistent 7-day Nashik-to-Pune delivery (93% OTD), useful as backup corridor.",
           ["7-day-lead", "nashik", "backup"], strengths=["Reliable 7-day secondary corridor"]),
        _n("C:08_freight_extra", "2026-06-18", "FY2026-27 Q1", "logistics_freight", "mixed", 0,
           "Freight quoted 'extra at actuals' without a fixed slab — added ₹0.90–₹1.25/pc on last two quarters depending on truck availability.",
           "Variable freight-at-actuals adds ₹0.90–₹1.25/pc uncertainty; negotiate fixed slab before PO.",
           ["freight-actuals", "variable"], watchouts=["Lock freight slab before award"]),
        _n("C:09_fsc_expired", "2026-08-27", "FY2026-27 Q2", "sustainability", "negative", -1,
           "FSC certificate lapsed in mid-2026; ISO 9001 & ECT remain valid so technically qualified, but unsuitable for FSC-mandated export packs.",
           "FSC certification expired (renewal pending); fine for domestic packs, ineligible for FSC-required SKUs.",
           ["fsc-expired", "domestic-only"], watchouts=["Expired optional FSC certification"]),
        _n("C:10_mid_credit_terms", "2026-11-05", "FY2026-27 Q3", "credit_terms", "positive", 2,
           "Net 30 firm with fast dispute closure and zero surprise debit notes; locks standard kraft pricing for 60 days.",
           "Dependable Net 30 commercial terms, fast dispute closure, and 60-day price lock on core SKUs.",
           ["net-30", "60-day-validity"], strengths=["Clean dispute closure & 60-day validity"]),
    ],
    "B": [  # 10 notes -> Target avg ~ -0.30 (Tier 3 · #4 Cheapest Sticker Price, High Compliance Risk; declining trend)
        _n("B:01_lowest_sticker_usd", "2025-02-17", "FY2024-25 Q4", "pricing", "positive", 2,
           "Apex came in lowest standalone unit price across 22 of 30 lines on their USD export rate sheet — unbeatable headline benchmark.",
           "Lowest headline unit prices on the panel (quoted in USD/piece); strong negotiation benchmark.",
           ["lowest-price", "usd-quote", "benchmark"], strengths=["Lowest standalone sticker price"]),
        _n("B:02_volume_rebate_footnote", "2025-05-09", "FY2025-26 Q1", "pricing", "positive", 2,
           "4.5% conditional volume rebate kicks in strictly above USD 380,000 annual PO — huge savings ONLY on single-vendor full award.",
           "Offers 4.5% volume rebate above USD 380k single-award spend; drops to 0% in split scenarios.",
           ["conditional-rebate", "single-award"], quirks=["Volume rebate buried in PDF footnote"], strengths=["4.5% rebate on large consolidated PO"]),
        _n("B:03_export_capacity", "2025-07-14", "FY2025-26 Q2", "capacity_flex", "positive", 2,
           "Massive Ahmedabad plant handles full-basket 3/5/7-ply export grades easily with modern corrugators.",
           "High-capacity Ahmedabad plant capable of single-sourcing entire 3/5/7-ply basket.",
           ["large-scale", "export-grade"], strengths=["High manufacturing capacity"]),
        _n("B:04_quality_trial_ok", "2025-09-25", "FY2025-26 Q2", "quality", "mixed", 0,
           "Trial pallet of 5-ply shippers met basic BF specs, though print registration was slightly inconsistent compared to Pune vendors.",
           "Acceptable structural strength on trial run; minor flexo print-registration variation.",
           ["trial-ok", "print-variance"]),
        _n("B:05_fx_exposure_risk", "2025-12-09", "FY2025-26 Q3", "credit_terms", "negative", -1,
           "Insists on USD-linked billing & Net 30 only; INR depreciation from ₹86.50 to ₹95 wipes out a big chunk of the sticker advantage.",
           "USD invoicing creates material FX exposure, compounded by shorter Net 30 payment terms.",
           ["fx-risk", "usd", "net-30"], watchouts=["USD currency exposure erodes savings when INR weakens"]),
        _n("B:06_freight_unknown", "2026-02-14", "FY2025-26 Q4", "logistics_freight", "negative", -1,
           "Ex-Works Ahmedabad with freight extra/unknown and interstate Gujarat-Maharashtra toll/transit risk on buyer.",
           "Excludes interstate freight and leaves transit insurance/tolls unquantified on buyer.",
           ["ex-works", "interstate", "freight-unknown"], watchouts=["Unquantified Ahmedabad→Pune freight & tolls"]),
        _n("B:07_delivery_10d_lag", "2026-04-21", "FY2026-27 Q1", "delivery", "negative", -1,
           "Interstate dispatch averaged 10–12 days during monsoon checks; cannot support agile weekly replenishment.",
           "Slow 10–12 day interstate transit limits responsiveness for fast-moving FMCG lines.",
           ["slow-interstate", "10-day-lead"], watchouts=["10+ day interstate transit risk"]),
        _n("B:08_iso_expired_blocker", "2026-07-09", "FY2026-27 Q2", "compliance", "negative", -2,
           "CRITICAL: ISO 9001:2015 certificate attached with 2026 quote was expired; plant audit team gave no firm renewal date.",
           "DISQUALIFYING: Submitted expired ISO 9001:2015 certificate with no confirmed renewal schedule.",
           ["iso-expired", "blocker", "disqualified"], watchouts=["Expired mandatory ISO 9001:2015 certificate"]),
        _n("B:09_missing_ect_promised", "2026-09-18", "FY2026-27 Q2", "compliance", "negative", -2,
           "CRITICAL: Promised NABL-accredited ECT lab report 'to follow next week' on questionnaire — still unreceived after 3 reminders.",
           "DISQUALIFYING: Mandatory NABL ECT test report promised in questionnaire was never submitted.",
           ["missing-ect", "blocker", "unresponsive"], watchouts=["Promised-but-absent mandatory NABL ECT report"]),
        _n("B:10_remediation_stance", "2026-11-28", "FY2026-27 Q3", "communication", "negative", -1,
           "Use solely as a pricing lever in negotiations; do NOT award commercial PO until both ISO renewal and NABL ECT are independently verified.",
           "Keep on watch list strictly for price benchmarking until mandatory certifications are remediated.",
           ["benchmark-only", "hold"], watchouts=["Do not award until compliance blockers close"]),
    ],
    "E": [  # 9 notes -> Target avg ~ -1.11 (Tier 4 · #5 Worst Overall — Emergency Spot Only)
        _n("E:01_spot_repeat_only", "2025-03-03", "FY2024-25 Q4", "capacity_flex", "positive", 1,
           "Willing to pick up an odd last-minute repeat 3-ply batch on short notice when primary mills were booked out.",
           "Useful only as a last-resort spot backup for legacy repeat 3/5-ply orders.",
           ["spot-backup", "legacy-sku"], strengths=["Accepts emergency repeat spot POs"]),
        _n("E:02_email_shorthand", "2025-05-22", "FY2025-26 Q1", "communication", "negative", -2,
           "Replies with casual 3-line emails like '5-ply ₹42/kg, 3-ply 38, rest same as last year, freight extra' — leaves units, currency, and tax unclear.",
           "Terse email-only shorthand leaves currency, units, freight, and missing SKUs dangerously ambiguous.",
           ["email-shorthand", "ambiguous", "same-as-ly"], quirks=["Writes 'rest same as last year, freight extra'"], watchouts=["High risk of silent price/unit misunderstanding"]),
        _n("E:03_freight_hidden", "2025-08-06", "FY2025-26 Q2", "logistics_freight", "negative", -1,
           "Billed unquoted interstate freight + unloading from Vapi on final invoice; cost added ₹1.90/pc beyond verbal estimate.",
           "Excluded freight from Vapi caused surprise ₹1.90/pc post-dispatch invoice overruns.",
           ["surprise-freight", "vapi"], watchouts=["Surprise freight overruns from Vapi"]),
        _n("E:04_quality_moisture", "2025-10-28", "FY2025-26 Q3", "quality", "negative", -2,
           "Batch of 5-ply shippers arrived damp with weak burst strength; 3.1% carton failure during warehouse stacking.",
           "Severe moisture/burst-strength issue causing 3.1% warehouse stacking rejections.",
           ["moisture-damage", "high-defects", "reject"], watchouts=["3.1% rejection rate and weak burst strength"]),
        _n("E:05_missing_ect_docs", "2026-01-19", "FY2025-26 Q4", "compliance", "negative", -2,
           "Never provided NABL ECT test report and skipped 6 of 10 questionnaire items citing 'small supplier team'.",
           "Mandatory ECT report absent and majority of quality questionnaire left unanswered.",
           ["missing-ect", "incomplete-q", "disqualified"], watchouts=["Incomplete mandatory questionnaire & missing ECT"]),
        _n("E:06_delayed_vapi_dispatch", "2026-04-15", "FY2026-27 Q1", "delivery", "negative", -1,
           "Committed 7 days, delivered in 12 days with minimal tracking updates; missed planned dispatch window.",
           "Chronically misses committed turnaround dates (12 days actual vs 7 promised) with poor tracking.",
           ["late-delivery", "no-tracking"], watchouts=["Unreliable lead-time commitments"]),
        _n("E:07_pricing_not_cheaper", "2026-07-02", "FY2026-27 Q2", "pricing", "negative", -1,
           "After adding actual Vapi freight and 1.5% tolls, 5-ply landed price ended up 4% more expensive than Sahyadri.",
           "Once hidden freight and tolls are included, landed cost exceeds Tier-1 local alternatives.",
           ["uncompetitive-landed", "hidden-cost"], watchouts=["Deceptively cheap ex-factory rate loses on landed cost"]),
        _n("E:08_rigid_credit", "2026-09-24", "FY2026-27 Q2", "credit_terms", "negative", -1,
           "Pushed for 30% advance on custom print plate and Net 30 strictly from dispatch date instead of GRN.",
           "Demands stricter payment milestones (dispatch-date Net 30, plate advances) despite weak reliability.",
           ["strict-terms", "dispatch-billing"], watchouts=["Dispatch-date billing increases working capital risk"]),
        _n("E:09_exec_review_avoid", "2026-12-05", "FY2026-27 Q3", "communication", "negative", -1,
           "Category review: keep inactive for annual rate contracts; allow emergency spot buys only with written PO cap & pre-dispatch inspection.",
           "Flagged high-risk spot-only — prohibit annual contract award until documentation and QC overhaul.",
           ["spot-only", "high-risk"], watchouts=["Avoid for primary or long-term contracts"]),
    ],

    # ------------------------------------------------------------------
    # COHORT 2: E2E Vendors (E2E-A – E2E-E)
    # Ranking: #1 E2E-B (Preferred) > #2 E2E-C (Conditional) > #3 E2E-A (Conditional) > #4 E2E-D (Watch/Niche) > #5 E2E-E (High Risk)
    # ------------------------------------------------------------------
    "E2E-B": [  # 13 new + 1 existing = 14 notes -> Target avg ~ +1.57 (Tier 1 · #1 Overall Quality, Speed & Sustainability)
        _n("E2E-B:01_jit_peenya", "2025-01-24", "FY2024-25 Q4", "delivery", "positive", 2,
           "Same-state Peenya Bengaluru plant delivers milk-run pallets inside 5 days flat; 99.1% OTD over 12 months.",
           "99.1% OTD with consistent 5-day express JIT delivery across Bengaluru & Mysore plants.",
           ["jit", "5-day-lead", "bengaluru"], strengths=["99.1% OTD and 5-day JIT delivery"]),
        _n("E2E-B:02_print_retail_quality", "2025-03-18", "FY2025-26 Q1", "quality", "positive", 2,
           "Multi-color flexo-printed D2C mailers looked crisp on shelf; 0.2% defect rate across 250k pcs.",
           "Best-in-class print quality and 0.2% defect rate on retail-ready D2C mailers.",
           ["d2c-mailers", "flexo-print", "zero-defect"], strengths=["0.2% defect rate on printed retail mailers"]),
        _n("E2E-B:03_full_compliance", "2025-05-12", "FY2025-26 Q1", "compliance", "positive", 2,
           "Full compliance trio always up to date: ISO 9001:2015, NABL ECT test reports, and FSC CoC renewed ahead of expiry.",
           "Proactively maintains valid ISO 9001, NABL ECT, and FSC CoC certificates without chasing.",
           ["iso-9001", "nabl-ect", "fsc"], strengths=["Proactive ISO, ECT, and FSC compliance"]),
        _n("E2E-B:04_for_inclusive_ka", "2025-07-07", "FY2025-26 Q2", "logistics_freight", "positive", 2,
           "Freight-inclusive FOR Bengaluru delivery with own fleet; zero interstate toll paperwork or transit damage claims.",
           "Own-fleet FOR delivery in Karnataka eliminates interstate tolls, damage claims, and freight surprises.",
           ["for-delivered", "own-fleet", "same-state"], strengths=["Zero tolls and FOR own-fleet delivery"]),
        _n("E2E-B:05_net45_early_disc", "2025-09-02", "FY2025-26 Q2", "credit_terms", "positive", 2,
           "Standard Net 45 plus optional 1.5% early-payment discount (2/10 Net 45) improves treasury flexibility.",
           "Offers Net 45 standard credit plus optional 1.5% early-pay discount.",
           ["net-45", "early-pay-discount"], strengths=["Net 45 with optional 1.5% early-pay rebate"]),
        _n("E2E-B:06_premium_price_note", "2025-11-11", "FY2025-26 Q3", "pricing", "mixed", 0,
           "Base unit prices sit 5–7% higher than Coimbatore/Indore plants, justified mainly on urgent, printed, or zero-defect export SKUs.",
           "Carries a 5–7% price premium vs bulk interstate mills — best deployed selectively on quality-critical SKUs.",
           ["premium-price", "tco-justified"], watchouts=["5–7% sticker premium over bulk mills"]),
        _n("E2E-B:07_usd_sheet_quirk", "2026-01-15", "FY2025-26 Q4", "communication", "mixed", 0,
           "Occasionally sends USD export price sheet even for domestic INR tenders; account manager converts promptly when flagged.",
           "Occasionally shares USD export list by mistake, though billing is cleanly supported in INR.",
           ["usd-list", "easy-fix"], quirks=["Sometimes sends USD export price sheet"]),
        _n("E2E-B:08_high_gsm_capability", "2026-03-04", "FY2025-26 Q4", "capacity_flex", "positive", 2,
           "1,100 MT/month automated line handles 120–260 GSM heavy export cartons plus rotary die-cut mailers cleanly.",
           "1,100 MT/mo high-speed plant covers full 120–260 GSM range including rotary die-cuts.",
           ["1100-mt", "rotary-diecut", "260-gsm"], strengths=["Full 120–260 GSM & die-cut capability"]),
        _n("E2E-B:09_fsc_export_win", "2026-05-08", "FY2026-27 Q1", "sustainability", "positive", 2,
           "Provided chain-of-custody audit trail for EU retail shipment requiring verified FSC recycled kraft.",
           "Trusted sustainability leader for FSC-mandated retail and export packaging.",
           ["fsc-coc", "eu-export", "sustainability"], strengths=["Audit-verified FSC CoC traceability"]),
        _n("E2E-B:10_proactive_qbr", "2026-07-01", "FY2026-27 Q2", "communication", "positive", 2,
           "Shares monthly OTD, defect PPM, and kraft paper index forecast before price discussions.",
           "Transparent monthly KPI reporting and proactive kraft price-trend communication.",
           ["monthly-kpi", "proactive"], strengths=["Monthly KPI scorecards & proactive alerts"]),
        _n("E2E-B:11_rush_launch_2026", "2026-08-22", "FY2026-27 Q2", "delivery", "positive", 2,
           "Supported new D2C SKU launch with 3-day sample mockup and 5-day production lot without defects.",
           "Rapid 3-day prototyping and 5-day launch ramp for new D2C packaging SKUs.",
           ["prototyping", "npd-launch"], strengths=["Fast 3-day sample turnaround"]),
        _n("E2E-B:12_45day_validity", "2026-10-12", "FY2026-27 Q3", "credit_terms", "positive", 1,
           "Holds quotes valid for 45 days (longest among qualified suppliers) easing internal PO approvals.",
           "45-day quote validity reduces re-quoting churn during approval cycles.",
           ["45-day-validity"], strengths=["45-day quote validity"]),
        _n("E2E-B:13_anchor_recommendation", "2026-12-08", "FY2026-27 Q3", "quality", "positive", 2,
           "Benchmark quality leader across the entire org vendor base; ideal primary partner for printed, urgent, and Karnataka JIT lines.",
           "Recommended #1 partner for quality-critical, FSC, printed, and urgent Bengaluru/Mysore demand.",
           ["tier-1", "preferred"], strengths=["Overall benchmark for quality, speed & FSC"]),
    ],
    "E2E-C": [  # 10 new + 1 existing = 11 notes -> Target avg ~ +0.55 (Tier 2 · #2 High-Volume Bulk & Rebate Specialist; improving trend)
        _n("E2E-C:01_early_otd_dip", "2025-02-28", "FY2024-25 Q4", "delivery", "negative", -1,
           "Early-2025 OTD stood at ~90% due to highway bottlenecks from Pithampur, Indore; needed extra safety stock.",
           "Initial Indore→KA dispatches ran ~90% OTD before automation & FTL upgrade.",
           ["indore", "interstate"], watchouts=["Historical interstate transit variability"]),
        _n("E2E-C:04_high_moq_friction", "2025-04-18", "FY2025-26 Q1", "capacity_flex", "negative", -1,
           "Enforces strict 3,000 pcs/SKU MOQ — forces excess inventory on slower-moving SKUs.",
           "Strict 3,000 pcs/SKU MOQ makes vendor unsuitable for long-tail or low-volume SKUs.",
           ["high-moq", "inventory-drag"], watchouts=["3,000 pcs/SKU minimum order quantity"]),
        _n("E2E-C:06_toll_dispute_mp_ka", "2025-06-22", "FY2025-26 Q1", "logistics_freight", "negative", -1,
           "MP-to-KA interstate toll charges (~1.8%) and shared freight cutoffs (>₹25L PO) triggered invoicing back-and-forth.",
           "Interstate tolls (1.8%) and ₹25L shared-freight threshold need explicit PO line items to avoid disputes.",
           ["interstate-tolls", "shared-freight"], watchouts=["1.8% interstate tolls & shared-freight threshold"]),
        _n("E2E-C:08_fsc_expired_risk", "2025-09-04", "FY2025-26 Q2", "sustainability", "negative", -1,
           "ISO 9001 valid, but FSC certificate expired pending renewal; exclude from sustainability-mandated tenders.",
           "FSC certificate lapsed pending renewal — restricts use on green-mandated packaging.",
           ["fsc-expired", "compliance-gap"], watchouts=["Expired FSC certification"]),
        _n("E2E-C:03_consumables_bundle", "2025-11-29", "FY2025-26 Q3", "capacity_flex", "positive", 1,
           "Can bundle BOPP packing tapes & PP strapping (18% GST) alongside cartons (12% GST) on a single palletized shipment.",
           "One-stop consolidation of bulk cartons plus tapes/strapping reduces vendor count.",
           ["tapes", "strapping", "consolidation"], strengths=["Bundles cartons with tapes & strapping"]),
        _n("E2E-C:02_1400mt_scale", "2026-02-14", "FY2025-26 Q4", "capacity_flex", "positive", 2,
           "Largest capacity in our panel (1,400 MT/month automated 5-ply & 7-ply lines); easily absorbs multi-plant volume consolidation.",
           "1,400 MT/month automated capacity leads panel for high-volume 5-ply & 7-ply consolidation.",
           ["1400-mt", "bulk-scale", "pan-india"], strengths=["Largest automated capacity (1,400 MT/mo)"]),
        _n("E2E-C:05_rebate_threshold_math", "2026-04-20", "FY2026-27 Q1", "pricing", "positive", 2,
           "When annual award crosses ₹50L, the 6% rebate turns Vindhya into the cheapest bulk 5/7-ply supplier on landed basis.",
           "6% conditional volume rebate (>₹50L/yr) makes Vindhya highly competitive for consolidated bulk awards.",
           ["6pct-rebate", "bulk-value"], strengths=["6% conditional rebate unlocks top bulk value"]),
        _n("E2E-C:07_quality_5ply_ok", "2026-06-26", "FY2026-27 Q1", "quality", "positive", 2,
           "Upgraded automated 5-ply corrugator cut defects to 0.7% on heavy FMCG shippers; strong stack strength.",
           "Strong industrial quality (0.7% defect rate) after 5-ply corrugator upgrade.",
           ["5-ply", "improved", "industrial"], strengths=["Upgraded 5-ply line (0.7% defect rate)"]),
        _n("E2E-C:09_otd_improved_94", "2026-09-16", "FY2026-27 Q2", "delivery", "positive", 2,
           "Dedicated FTL carrier contract pushed OTD up from ~90% to 94.5% across 12-day Indore→KA schedule.",
           "Improved OTD from ~90% to 94.5% on 12-day lead time via dedicated FTL transport.",
           ["otd-94", "improved", "ftl"], strengths=["OTD improved from ~90% to 94.5%"]),
        _n("E2E-C:10_communication_clear", "2026-12-01", "FY2026-27 Q3", "communication", "positive", 1,
           "Commercial team responds quickly with clean GST splits (12% boxes vs 18% consumables); clearly restates rebate trigger.",
           "Clear HSN/GST separation across cartons and consumables; responsive commercial team.",
           ["gst-split", "responsive"], strengths=["Clean GST split & responsive commercial desk"]),
    ],
    "E2E-A": [  # 9 new + 1 existing = 10 notes -> Target avg ~ +0.30 (Tier 2 · #3 Best Planned Base INR Price)
        _n("E2E-A:01_base_price_leader", "2025-03-08", "FY2024-25 Q4", "pricing", "positive", 2,
           "Consistently quotes among the lowest pure INR/pc base rates for 3/5/7-ply RSC shippers — transparent unit economics.",
           "Top performer on base INR/piece unit pricing across standard RSC shippers.",
           ["low-base-price", "inr"], strengths=["Highly competitive base INR/pc rates"]),
        _n("E2E-A:02_2pct_turnover_rebate", "2025-05-30", "FY2025-26 Q1", "pricing", "positive", 1,
           "Paid 2% annual turnover rebate automatically once FY25 spend crossed ₹1.0 Cr without chasing.",
           "Honored 2% annual turnover rebate above ₹1 Cr smoothly.",
           ["turnover-rebate", "reliable-payout"], strengths=["Auto-paid 2% rebate above ₹1 Cr"]),
        _n("E2E-A:03_slow_21d_lead", "2025-08-19", "FY2025-26 Q2", "delivery", "negative", -2,
           "21-day standard lead time plus occasional 3–4 day slippage; completely unsuitable for urgent D2C spikes.",
           "Slowest turnaround in cohort (21+ days); restrict strictly to forecasted bulk replenishment.",
           ["21-day-lead", "slow"], watchouts=["21-day lead time blocks urgent use"]),
        _n("E2E-A:04_ex_works_risk", "2025-11-03", "FY2025-26 Q3", "logistics_freight", "negative", -1,
           "Ex-Works Coimbatore shifts all transport scheduling, highway risk, and transit insurance onto our team.",
           "Ex-Works policy pushes freight management and transit risk onto buyer.",
           ["ex-works", "buyer-risk"], watchouts=["Buyer bears full freight & transit risk"]),
        _n("E2E-A:05_tolls_tn_ka", "2026-01-29", "FY2025-26 Q4", "logistics_freight", "mixed", 0,
           "Interstate TN→KA toll/entry overhead runs ~1.2%; factor into TCO before comparing against Bengaluru FOR quotes.",
           "1.2% interstate toll cost narrows apparent savings vs local delivered quotes.",
           ["interstate-tolls", "tco-adjust"], watchouts=["Add ~1.2% interstate tolls in TCO"]),
        _n("E2E-A:06_steady_850mt", "2026-04-09", "FY2026-27 Q1", "capacity_flex", "positive", 1,
           "Solid 850 MT/month automated line; dependable for steady monthly blanket POs at 2,000 pcs MOQ.",
           "Dependable 850 MT/month plant suited for steady blanket schedules (2,000 pcs MOQ).",
           ["850-mt", "blanket-po"], strengths=["Reliable 850 MT/mo planned capacity"]),
        _n("E2E-A:07_quality_91_otd", "2026-06-23", "FY2026-27 Q1", "quality", "positive", 1,
           "0.9% defect rate (minor scuffing on long-haul pallets) — acceptable for outer shippers, watch moisture wrapping.",
           "Good functional strength (0.9% defects); ensure stretch-wrap protection on long interstate haul.",
           ["0.9pct-defect", "outer-shippers"], strengths=["Acceptable 0.9% defect rate for shippers"]),
        _n("E2E-A:08_iso_valid_comm", "2026-09-07", "FY2026-27 Q2", "compliance", "positive", 1,
           "Valid ISO 9001:2015 and clean GSTIN/HSN invoices; straightforward South India commercial paperwork.",
           "Valid ISO 9001 and clean tax/compliance documentation.",
           ["iso-9001", "clean-gst"], strengths=["Clean GST and valid ISO 9001"]),
        _n("E2E-A:09_net30_comm", "2026-11-18", "FY2026-27 Q3", "communication", "positive", 1,
           "Structured INR quote sheets, polite communication, firm Net 30 terms and 30-day quote validity.",
           "Well-organized quote sheets and predictable Net 30 commercial terms.",
           ["net-30", "structured-quote"], strengths=["Clean structured INR quotes"]),
    ],
    "E2E-D": [  # 8 new + 1 existing = 9 notes -> Target avg ~ 0.00 (Tier 3 · #4 Low-MOQ Predictable Billing, Capacity Capped)
        _n("E2E-D:01_low_moq_win", "2025-03-21", "FY2024-25 Q4", "capacity_flex", "positive", 2,
           "Takes 500 pcs/SKU MOQ cheerfully — ideal for seasonal trial cartons and low-volume SKUs.",
           "Best low-MOQ flexibility (500 pcs/SKU) among qualified vendors for seasonal/trial runs.",
           ["500-moq", "low-volume"], strengths=["Low 500 pcs/SKU MOQ"]),
        _n("E2E-D:02_inclusive_billing", "2025-06-11", "FY2025-26 Q1", "logistics_freight", "positive", 1,
           "FOR plant-gate delivery with GST 12% usually baked in — zero hidden line-item add-ons on invoices.",
           "Simple all-inclusive FOR + GST billing with 1.5% FTL discount.",
           ["for-inclusive", "ftl-discount"], strengths=["Transparent FOR + GST-inclusive rate"]),
        _n("E2E-D:03_capacity_cap_miss", "2025-09-05", "FY2025-26 Q2", "capacity_flex", "negative", -2,
           "Over-allocated 22 SKUs during Diwali 2025 and the 240 MT/month semi-auto plant slipped 8 days behind schedule.",
           "Small 240 MT/month capacity creates peak-season backlog; strictly cap allocation at ~10–15 SKUs.",
           ["capacity-limit", "peak-delay"], watchouts=["Hard 240 MT/mo cap — delays if overloaded"]),
        _n("E2E-D:04_photo_rate_card", "2025-11-26", "FY2025-26 Q3", "communication", "negative", -1,
           "Still mails photographed/scanned per-kg rate cards; handwritten edits in margins caused parsing ambiguity once.",
           "Photographed printed rate cards with margin edits slow normalization and risk misreading.",
           ["scanned-card", "margin-notes"], quirks=["Mails scanned/photographed per-kg rate cards"], watchouts=["Watch handwritten rate edits"]),
        _n("E2E-D:05_iso_ect_clean", "2026-02-10", "FY2025-26 Q4", "compliance", "positive", 1,
           "Valid ISO 9001:2015 and NABL ECT test report kept current; no major audit gaps.",
           "Maintains valid ISO 9001 and NABL ECT certifications.",
           ["iso-9001", "nabl-ect"], strengths=["Valid ISO & NABL ECT docs"]),
        _n("E2E-D:06_gsm_range_limit", "2026-05-15", "FY2026-27 Q1", "quality", "mixed", 0,
           "Good 3/5-ply & die-cut partitions (0.8% defects), but capped at 100–180 GSM — cannot run heavy 7-ply export grades.",
           "Solid on 100–180 GSM partitions/cartons (0.8% defects); lacks heavy >180 GSM / 7-ply capability.",
           ["gsm-limit", "partitions"], watchouts=["Max 180 GSM; no heavy 7-ply"]),
        _n("E2E-D:07_delivery_10d", "2026-08-12", "FY2026-27 Q2", "delivery", "mixed", 0,
           "Averages 10-day Navi Mumbai→KA transit (93% OTD) when kept under monthly capacity cap.",
           "Predictable 10-day turnaround (93% OTD) only when order volume stays within plant cap.",
           ["10-day-lead", "otd-93"]),
        _n("E2E-D:08_pricing_net30", "2026-10-29", "FY2026-27 Q3", "pricing", "negative", -1,
           "21-day quote validity is tight and landed prices drift above bulk rivals on large runs once 0.8% tolls & Net 30 are factored.",
           "Short 21-day validity and weaker unit economics on high-volume SKUs.",
           ["short-validity", "niche-only"], watchouts=["Short 21-day validity; niche small-run play"]),
    ],
    "E2E-E": [  # 7 new + 1 existing = 8 notes -> Target avg ~ -1.13 (Tier 4 · #5 Worst Overall — Credit/Spot Only High Risk)
        _n("E2E-E:01_net60_cashflow", "2025-03-27", "FY2024-25 Q4", "credit_terms", "positive", 2,
           "Most generous credit terms in the entire vendor directory (Net 60 flexible) plus zero MOQ on repeat lines.",
           "Leads entire org on working-capital credit (Net 60) and zero-MOQ repeat flexibility.",
           ["net-60", "zero-moq"], strengths=["Best credit period in org (Net 60) & zero MOQ"]),
        _n("E2E-E:02_gstin_malformed", "2025-06-30", "FY2025-26 Q1", "compliance", "negative", -2,
           "Finance flagged invalid/malformed GSTIN format on vendor onboarding form — blocked automated ITC claim until resolved.",
           "CRITICAL: Malformed GSTIN on file risks GST input-tax credit blockage and audit failure.",
           ["gstin-invalid", "tax-risk", "blocker"], watchouts=["Malformed GSTIN — verify before PO"]),
        _n("E2E-E:03_defect_rate_18", "2025-09-22", "FY2025-26 Q2", "quality", "negative", -2,
           "1.8% defect rate (worst in cohort) — skewed creases and inconsistent adhesive bond on manual/semi-auto runs.",
           "Highest defect rate in cohort (1.8%) driven by inconsistent manual gluing and creasing.",
           ["1.8pct-defect", "manual-unit"], watchouts=["1.8% defect rate — worst in org"]),
        _n("E2E-E:04_otd_86_late", "2025-12-15", "FY2025-26 Q3", "delivery", "negative", -2,
           "86.2% OTD with frequent 4–6 day slippages beyond stated 15-day lead time; zero proactive delay warnings.",
           "Worst delivery reliability (86.2% OTD) with unannounced 4–6 day slippages.",
           ["otd-86", "chronic-delay"], watchouts=["86.2% OTD with unannounced delays"]),
        _n("E2E-E:05_missing_iso_ect", "2026-03-19", "FY2025-26 Q4", "compliance", "negative", -2,
           "ISO 9001 copy still 'awaited' and NABL ECT lab report missing across two consecutive RFx cycles.",
           "Persistent compliance gaps: ISO copy awaited and mandatory NABL ECT report missing.",
           ["missing-ect", "iso-awaited"], watchouts=["Missing ECT report & unverified ISO copy"]),
        _n("E2E-E:06_vague_email_tax", "2026-06-28", "FY2026-27 Q1", "communication", "negative", -1,
           "Sends partial email quotes omitting GST/freight basis and valid only 15 days — heavy buyer rework needed.",
           "Incomplete email quotes omit freight/tax basis and expire in just 15 days.",
           ["incomplete-quote", "15-day-validity"], watchouts=["Unstated freight/GST & 15-day validity"]),
        _n("E2E-E:07_tolls_risk_review", "2026-10-03", "FY2026-27 Q3", "logistics_freight", "negative", -1,
           "Vadodara interstate tolls (~1.5%) plus unconfirmed freight policy make total landed cost unpredictable; limit to tiny non-critical runs.",
           "Unpredictable Vadodara→KA freight/tolls — restrict strictly to tiny, non-critical emergency orders.",
           ["freight-unknown", "spot-only"], watchouts=["High landed-cost unpredictability"]),
    ],
}


def _simulate_rankings(vendor_codes: list[str]) -> list[dict[str, Any]]:
    """Compute projected rankings offline for --dry-run preview."""
    rows = []
    for code in sorted(vendor_codes):
        notes = list(VENDOR_NOTES_SEED.get(code, []))
        enr = EXISTING_E2E_ENRICHMENTS.get(code)
        if enr:
            notes.append({"created_at": _dt("2026-12-20"), "structured_traits": enr["structured_traits"]})
        scores = [Decimal(str(n["structured_traits"]["score_signal"])) for n in notes]
        avg = (sum(scores, Decimal("0")) / Decimal(len(scores))).quantize(Decimal("0.01")) if scores else None
        mid = len(scores) // 2
        older = sum(scores[:mid], Decimal("0")) / Decimal(mid) if mid else Decimal("0")
        newer = sum(scores[mid:], Decimal("0")) / Decimal(len(scores) - mid) if len(scores) > mid else Decimal("0")
        delta = (newer - older).quantize(Decimal("0.01")) if len(scores) >= 4 else None
        rows.append({"code": code, "notes": len(notes), "avg": avg, "delta": delta})
    rows.sort(key=lambda r: (0 if r["avg"] is not None else 1, -(r["avg"] if r["avg"] is not None else Decimal("0")), r["code"]))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed org-wide vendor history & structured buyer feedback notes.")
    parser.add_argument("--dry-run", action="store_true", help="Preview counts and projected rankings without writing.")
    parser.add_argument("--apply", action="store_true", help="Write notes, revisions, and audit events to PostgreSQL.")
    parser.add_argument("--update-profiles", action="store_true", help="Fill empty/unknown logistics fields on vendors A–E.")
    parser.add_argument("--enrich-existing-notes", action="store_true", help="Append immutable v2 revision to existing 5 E2E-* notes.")
    args = parser.parse_args()

    if not args.dry_run and not args.apply:
        print("Specify --dry-run or --apply.", file=sys.stderr)
        return 1

    if args.dry_run:
        print("=== DRY RUN: Projected Vendor History & Rankings ===")
        total_new = sum(len(v) for v in VENDOR_NOTES_SEED.values())
        print(f"Planned new notes: {total_new} across {len(VENDOR_NOTES_SEED)} vendors")
        for idx, r in enumerate(_simulate_rankings(list(VENDOR_NOTES_SEED.keys())), start=1):
            print(f"  #{idx:2d}  {r['code']:<6}  notes={r['notes']:2d}  avg={str(r['avg']):>6}  trend_delta={str(r['delta'])}")
        return 0

    inserted_notes = 0
    skipped_notes = 0
    enriched_existing = 0
    updated_profiles = 0

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, vendor_code, name, origin_city, origin_state, shipping_responsibility, typical_lead_time_days, typical_credit_days, typical_tax_basis, notes, structured_persona_jsonb FROM vendors WHERE deleted_at IS NULL")
            active_vendors = {r["vendor_code"]: dict(r) for r in cur.fetchall()}

            for code, note_specs in VENDOR_NOTES_SEED.items():
                v = active_vendors.get(code)
                if not v:
                    print(f"[skip] Vendor {code} not active in DB.")
                    continue
                vid: UUID = v["id"]

                # Existing seed_keys for idempotency
                cur.execute(
                    """
                    SELECT structured_traits_jsonb->>'seed_key' AS sk
                    FROM vendor_feedback_notes
                    WHERE vendor_id = %s AND deleted_at IS NULL
                      AND structured_traits_jsonb ? 'seed_key'
                    """,
                    (vid,),
                )
                existing_keys = {r["sk"] for r in cur.fetchall() if r["sk"]}

                for ns in note_specs:
                    sk = ns["seed_key"]
                    if sk in existing_keys:
                        skipped_notes += 1
                        continue
                    cur.execute(
                        """
                        INSERT INTO vendor_feedback_notes (
                            vendor_id, rfx_id, raw_note, cleaned_summary,
                            structured_traits_jsonb, tags_jsonb, source, status,
                            created_by, created_at, updated_at
                        )
                        VALUES (%s, NULL, %s, %s, %s::jsonb, %s::jsonb, 'post_rfx_feedback', 'active', 'seed_vendor_history', %s, %s)
                        RETURNING id
                        """,
                        (
                            vid,
                            ns["raw_note"],
                            ns["cleaned_summary"],
                            json.dumps(ns["structured_traits"]),
                            json.dumps(ns["tags"]),
                            ns["created_at"],
                            ns["created_at"],
                        ),
                    )
                    note_id = cur.fetchone()["id"]
                    cur.execute(
                        """
                        INSERT INTO vendor_note_revisions (
                            note_id, vendor_id, revision_num, raw_note, cleaned_summary,
                            structured_traits_jsonb, tags_jsonb, change_reason, actor, created_at
                        )
                        VALUES (%s, %s, 1, %s, %s, %s::jsonb, %s::jsonb, 'Seeded longitudinal vendor history', 'seed_vendor_history', %s)
                        """,
                        (
                            note_id,
                            vid,
                            ns["raw_note"],
                            ns["cleaned_summary"],
                            json.dumps(ns["structured_traits"]),
                            json.dumps(ns["tags"]),
                            ns["created_at"],
                        ),
                    )
                    cur.execute(
                        """
                        INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                        VALUES (NULL, 'vendor_feedback_note', %s, 'vendor_note_created', 'seed_vendor_history', 'Seeded vendor history note', %s::jsonb)
                        """,
                        (note_id, json.dumps({"vendor_code": code, "seed_key": sk, "area": ns["structured_traits"]["area"]})),
                    )
                    inserted_notes += 1

                # Optionally enrich the 1 pre-existing E2E-* note with structured traits as immutable v2 revision
                if args.enrich_existing_notes and code in EXISTING_E2E_ENRICHMENTS:
                    enr = EXISTING_E2E_ENRICHMENTS[code]
                    enr_key = enr["structured_traits"]["seed_key"]
                    if enr_key not in existing_keys:
                        cur.execute(
                            """
                            SELECT id, raw_note
                            FROM vendor_feedback_notes
                            WHERE vendor_id = %s AND deleted_at IS NULL
                              AND created_by != 'seed_vendor_history'
                              AND NOT (structured_traits_jsonb ? 'score_signal')
                            ORDER BY created_at ASC
                            LIMIT 1
                            """,
                            (vid,),
                        )
                        old = cur.fetchone()
                        if old:
                            cur.execute(
                                """
                                UPDATE vendor_feedback_notes
                                SET cleaned_summary = %s,
                                    structured_traits_jsonb = %s::jsonb,
                                    tags_jsonb = %s::jsonb,
                                    source = 'ai_cleaned_confirmed',
                                    updated_at = NOW()
                                WHERE id = %s
                                """,
                                (
                                    enr["cleaned_summary"],
                                    json.dumps(enr["structured_traits"]),
                                    json.dumps(enr["tags"]),
                                    old["id"],
                                ),
                            )
                            cur.execute("SELECT COALESCE(MAX(revision_num), 0) AS m FROM vendor_note_revisions WHERE note_id = %s", (old["id"],))
                            next_rev = int(cur.fetchone()["m"]) + 1
                            cur.execute(
                                """
                                INSERT INTO vendor_note_revisions (
                                    note_id, vendor_id, revision_num, raw_note, cleaned_summary,
                                    structured_traits_jsonb, tags_jsonb, change_reason, actor
                                )
                                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, 'Enriched existing note with structured area & score signal', 'seed_vendor_history')
                                """,
                                (
                                    old["id"],
                                    vid,
                                    next_rev,
                                    old["raw_note"],
                                    enr["cleaned_summary"],
                                    json.dumps(enr["structured_traits"]),
                                    json.dumps(enr["tags"]),
                                ),
                            )
                            cur.execute(
                                """
                                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                                VALUES (NULL, 'vendor_feedback_note', %s, 'vendor_note_updated', 'seed_vendor_history', 'Enriched existing note with structured traits', %s::jsonb)
                                """,
                                (old["id"], json.dumps({"vendor_code": code, "revision_num": next_rev})),
                            )
                            enriched_existing += 1

                # Optionally fill ONLY empty/unknown/NULL logistics fields for vendors A–E
                if args.update_profiles and code in PROFILE_PRIORS:
                    prior = PROFILE_PRIORS[code]
                    set_clauses: list[str] = []
                    params: list[Any] = []
                    if not (v.get("origin_city") or "").strip():
                        set_clauses.append("origin_city = %s")
                        params.append(prior["origin_city"])
                    if not (v.get("origin_state") or "").strip():
                        set_clauses.append("origin_state = %s")
                        params.append(prior["origin_state"])
                    if (v.get("shipping_responsibility") or "unknown") == "unknown":
                        set_clauses.append("shipping_responsibility = %s")
                        params.append(prior["shipping_responsibility"])
                        set_clauses.append("includes_shipping_usually = %s")
                        params.append(prior["includes_shipping_usually"])
                        set_clauses.append("default_currency = %s")
                        params.append(prior["default_currency"])
                        set_clauses.append("requires_tolls_or_duties = %s")
                        params.append(prior["requires_tolls_or_duties"])
                        set_clauses.append("typical_toll_duty_pct = %s")
                        params.append(Decimal(prior["typical_toll_duty_pct"]))
                    if v.get("typical_lead_time_days") is None:
                        set_clauses.append("typical_lead_time_days = %s")
                        params.append(prior["typical_lead_time_days"])
                    if v.get("typical_credit_days") is None:
                        set_clauses.append("typical_credit_days = %s")
                        params.append(prior["typical_credit_days"])
                    if (v.get("typical_tax_basis") or "unknown") == "unknown":
                        set_clauses.append("typical_tax_basis = %s")
                        params.append(prior["typical_tax_basis"])
                    if not (v.get("notes") or "").strip():
                        set_clauses.append("notes = %s")
                        params.append(prior["notes"])
                    if not (v.get("structured_persona_jsonb") or {}):
                        set_clauses.append("structured_persona_jsonb = %s::jsonb")
                        params.append(json.dumps(prior["structured_persona_jsonb"]))

                    if set_clauses:
                        set_clauses.append("profile_updated_at = NOW()")
                        params.append(vid)
                        cur.execute(
                            f"UPDATE vendors SET {', '.join(set_clauses)} WHERE id = %s",
                            params,
                        )
                        cur.execute(
                            """
                            INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                            VALUES (NULL, 'vendor', %s, 'vendor_profile_updated', 'seed_vendor_history', 'Backfilled empty org logistics priors', %s::jsonb)
                            """,
                            (vid, json.dumps({"vendor_code": code})),
                        )
                        updated_profiles += 1

    print(
        f"Done. inserted_notes={inserted_notes}, skipped_existing={skipped_notes}, "
        f"enriched_existing={enriched_existing}, updated_profiles={updated_profiles}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
