"""Persistent Indian corrugated packaging vendor master profiles for E2E testing.

Kept strictly inside `scripts/` (never imported by `backend/` or `frontend/src/`) so
application code stays 100% free of hardcoded vendor names or test fixtures.

Each profile uses an `E2E-*` vendor code to stay completely isolated from the
existing org-wide vendors (A-E).
"""

from __future__ import annotations

from typing import Any

E2E_VENDOR_PROFILES: list[dict[str, Any]] = [
    {
        "vendor_code": "E2E-A",
        "name": "Kaveri Value Cartons Pvt. Ltd.",
        "city": "Coimbatore",
        "state": "Tamil Nadu",
        "origin_city": "Coimbatore",
        "origin_state": "Tamil Nadu",
        "origin_country": "IN",
        "contact_name": "Sundararajan Iyer",
        "email": "quotes@kaverivalue.example.com",
        "gstin": "33AABCK4521M1Z8",
        "default_currency": "INR",
        "shipping_responsibility": "buyer_ex_works",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 21,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.2",
        "typical_toll_duty_fixed_inr": None,
        "notes": (
            "CIN: U21029TZ2012PTC018412 | Founded 2012, SIDCO Industrial Estate, Coimbatore. "
            "Capacity: 850 MT/month (3/5/7-ply automatic corrugation line). "
            "Range: RSC shippers, master cartons, 100-220 GSM virgin & recycled kraft. "
            "Pricing: Competitive INR/pc base rates, Ex-Works Coimbatore. "
            "Commercials: MOQ 2,000 pcs/SKU, Net 30, 30-day validity. "
            "Logistics: 21-day lead time, serves South & West India. "
            "Tax: GST 12% extra (HSN 48191010). Discounts: 2% annual turnover rebate > ₹1 Cr. "
            "Compliance: ISO 9001:2015 valid. Historical: 91% OTD, 0.9% defect rate."
        ),
        "structured_persona_jsonb": {
            "archetype": "competitive_base_slow_delivery",
            "registration_cin": "U21029TZ2012PTC018412",
            "factory_capacity_mt_month": 850,
            "moq_pcs": 2000,
            "validity_days": 30,
            "product_range": ["3-ply RSC", "5-ply master cartons", "7-ply heavy export"],
            "gsm_range": "100-220 GSM",
            "unit_conventions": ["per_piece", "per_100_pcs"],
            "freight_policy": "Ex-Works Coimbatore; interstate buyer-arranged transport",
            "locations_served": ["Karnataka", "Tamil Nadu", "Kerala", "Maharashtra"],
            "gst_rate_pct": "12",
            "discount_structure": "2% rebate above ₹1.0 Cr annual spend",
            "certifications": ["ISO 9001:2015"],
            "historical_otd_pct": 91.0,
            "historical_defect_rate_pct": 0.9,
        },
        "rough_buyer_note": (
            "Kaveri quotes lowest base INR rates but always ex-works Coimbatore, freight extra, "
            "21 days turnaround, Net 30, GST 12% extra, good for planned bulk orders not urgent drops."
        ),
    },
    {
        "vendor_code": "E2E-B",
        "name": "Meridian Express Packaging Ltd.",
        "city": "Bengaluru",
        "state": "Karnataka",
        "origin_city": "Bengaluru",
        "origin_state": "Karnataka",
        "origin_country": "IN",
        "contact_name": "Ananya Deshmukh",
        "email": "enterprise@meridianpack.example.com",
        "gstin": "29AADCM8812K1Z3",
        "default_currency": "USD",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 5,
        "typical_credit_days": 45,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": False,
        "typical_toll_duty_pct": "0",
        "typical_toll_duty_fixed_inr": None,
        "notes": (
            "CIN: U21091KA2016PLC092341 | Peenya Industrial Area, Bengaluru. "
            "Capacity: 1,100 MT/month high-speed flexo-folder-gluer + rotary die-cutter. "
            "Range: Export-grade 3/5/7-ply, die-cut mailers, multi-color printed cartons, 120-260 GSM. "
            "Pricing: Premium USD/pc export price list (also bills INR equivalent); freight-inclusive in KA. "
            "Commercials: MOQ 1,000 pcs/SKU, Net 45, 45-day validity. "
            "Logistics: 5-day express JIT delivery across Bengaluru/Mysore. "
            "Tax: GST 12% extra (HSN 48191010). Discounts: 1.5% early-payment discount (2/10 Net 45). "
            "Compliance: ISO 9001:2015, NABL ECT Lab Report, FSC CoC. Historical: 99.1% OTD, 0.2% defect rate."
        ),
        "structured_persona_jsonb": {
            "archetype": "premium_express_high_quality",
            "registration_cin": "U21091KA2016PLC092341",
            "factory_capacity_mt_month": 1100,
            "moq_pcs": 1000,
            "validity_days": 45,
            "product_range": ["3-ply die-cut mailers", "5-ply export shippers", "7-ply heavy-duty", "printed retail"],
            "gsm_range": "120-260 GSM",
            "unit_conventions": ["USD/piece", "INR/piece"],
            "freight_policy": "FOR Delivered Karnataka; express JIT fleet",
            "locations_served": ["Karnataka", "Tamil Nadu", "Telangana"],
            "gst_rate_pct": "12",
            "discount_structure": "1.5% early-payment discount (2/10 Net 45)",
            "certifications": ["ISO 9001:2015", "NABL ECT Test Report", "FSC CoC"],
            "historical_otd_pct": 99.1,
            "historical_defect_rate_pct": 0.2,
        },
        "rough_buyer_note": (
            "Meridian is pricey and quotes in USD sometimes, but same-state Bengaluru delivery in 5 days, "
            "FOR delivered, Net 45 credit, zero quality rejections in 18 months."
        ),
    },
    {
        "vendor_code": "E2E-C",
        "name": "Vindhya Bulk Corrugators LLP",
        "city": "Indore",
        "state": "Madhya Pradesh",
        "origin_city": "Indore",
        "origin_state": "Madhya Pradesh",
        "origin_country": "IN",
        "contact_name": "Rajeshwar Joshi",
        "email": "commercial@vindhyacorr.example.com",
        "gstin": "23AABFV5509R1Z1",
        "default_currency": "INR",
        "shipping_responsibility": "shared",
        "includes_shipping_usually": False,
        "typical_lead_time_days": 12,
        "typical_credit_days": 30,
        "typical_tax_basis": "ex_tax",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.8",
        "typical_toll_duty_fixed_inr": None,
        "notes": (
            "LLPIN: AAI-9412 | Pithampur Industrial Area, Indore. "
            "Capacity: 1,400 MT/month automated 5-ply & 7-ply corrugator. "
            "Range: High-volume FMCG shippers, heavy industrial cartons, kraft/BOPP consumables, 120-230 GSM. "
            "Pricing: Moderate base rate with aggressive conditional volume rebates. "
            "Commercials: MOQ 3,000 pcs/SKU, Net 30, 30-day validity. "
            "Logistics: 12-day lead time, freight extra at ₹1.40/pc interstate or shared above ₹25L lot. "
            "Tax: GST 12% extra (boxes) / 18% extra (tapes/films). "
            "Discounts: Conditional 6% volume rebate if single award exceeds ₹50,00,000 annual value. "
            "Compliance: ISO 9001:2015, expired FSC. Historical: 94.5% OTD, 0.7% defect rate."
        ),
        "structured_persona_jsonb": {
            "archetype": "aggressive_volume_discounts",
            "registration_cin": "LLP-AAI-9412",
            "factory_capacity_mt_month": 1400,
            "moq_pcs": 3000,
            "validity_days": 30,
            "product_range": ["5-ply bulk FMCG", "7-ply palletized", "packing tapes", "strapping"],
            "gsm_range": "120-230 GSM",
            "unit_conventions": ["per_piece", "per_kg"],
            "freight_policy": "Freight extra interstate; 50% shared freight on single PO > ₹25L",
            "locations_served": ["Pan-India"],
            "gst_rate_pct": "12",
            "discount_structure": "6% conditional rebate strictly if total awarded value > ₹50L/year",
            "certifications": ["ISO 9001:2015", "FSC (expired - renewal pending)"],
            "historical_otd_pct": 94.5,
            "historical_defect_rate_pct": 0.7,
        },
        "rough_buyer_note": (
            "Vindhya always leads with a big 6% volume discount conditional on giving them over 50L/year. "
            "Net 30, 12 days lead time, interstate tolls apply from MP to KA."
        ),
    },
    {
        "vendor_code": "E2E-D",
        "name": "Konkan Integrated Kraft Co.",
        "city": "Navi Mumbai",
        "state": "Maharashtra",
        "origin_city": "Navi Mumbai",
        "origin_state": "Maharashtra",
        "origin_country": "IN",
        "contact_name": "Prakash Kulkarni",
        "email": "rates@konkankraft.example.com",
        "gstin": "27AABCK9102D1Z9",
        "default_currency": "INR",
        "shipping_responsibility": "vendor_delivered",
        "includes_shipping_usually": True,
        "typical_lead_time_days": 10,
        "typical_credit_days": 30,
        "typical_tax_basis": "inclusive",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "0.8",
        "typical_toll_duty_fixed_inr": None,
        "notes": (
            "CIN: U21010MH2008PTC183022 | Taloja MIDC, Navi Mumbai. "
            "Capacity: 240 MT/month semi-automatic plant (limited max allocation ~15-20 SKUs). "
            "Range: Per-kg rate-card pricing for 3/5-ply cartons + die-cut partitions, 100-180 GSM. "
            "Pricing: Competitive freight-inclusive & GST-inclusive rate card (often sent as printed/scanned photo). "
            "Commercials: MOQ 500 pcs/SKU, Net 30, 21-day validity. "
            "Logistics: 10-day delivery, FOR plant gate included. "
            "Tax: Often quotes GST-inclusive 12%. Discounts: Flat 1.5% on full truckload orders. "
            "Compliance: ISO 9001:2015, NABL ECT report. Historical: 93% OTD, 0.8% defect rate."
        ),
        "structured_persona_jsonb": {
            "archetype": "freight_inclusive_capacity_limited",
            "registration_cin": "U21010MH2008PTC183022",
            "factory_capacity_mt_month": 240,
            "moq_pcs": 500,
            "validity_days": 21,
            "product_range": ["3-ply plain/printed", "5-ply shippers", "die-cut partitions"],
            "gsm_range": "100-180 GSM",
            "unit_conventions": ["per_kg", "per_piece"],
            "freight_policy": "FOR Delivered (freight included in quoted rate)",
            "locations_served": ["Maharashtra", "Gujarat", "Karnataka"],
            "gst_rate_pct": "12",
            "discount_structure": "1.5% full truckload (FTL) discount",
            "certifications": ["ISO 9001:2015", "NABL ECT Test Report"],
            "historical_otd_pct": 93.0,
            "historical_defect_rate_pct": 0.8,
        },
        "rough_buyer_note": (
            "Konkan sends old-school printed/photographed per-kg rate cards. Usually includes freight & GST, "
            "but small factory capacity (240 MT/mo) — cap allocation."
        ),
    },
    {
        "vendor_code": "E2E-E",
        "name": "Narmada FlexiPack Enterprises",
        "city": "Vadodara",
        "state": "Gujarat",
        "origin_city": "Vadodara",
        "origin_state": "Gujarat",
        "origin_country": "IN",
        "contact_name": "Ketan Patel",
        "email": "ketan@narmadaflexi.example.com",
        "gstin": "24INVALIDGST000",  # Intentionally malformed for negative compliance testing
        "default_currency": "INR",
        "shipping_responsibility": "unknown",
        "includes_shipping_usually": None,
        "typical_lead_time_days": 15,
        "typical_credit_days": 60,
        "typical_tax_basis": "unknown",
        "requires_tolls_or_duties": True,
        "typical_toll_duty_pct": "1.5",
        "typical_toll_duty_fixed_inr": None,
        "notes": (
            "Proprietorship (est. 2019) | GIDC Makarpura, Vadodara. "
            "Capacity: 400 MT/month manual + semi-auto unit. "
            "Range: Flexible custom runs, selective 3/5-ply & packaging consumables, 100-200 GSM. "
            "Pricing: Negotiable email-only shorthand quotes; sometimes omits GST/freight basis. "
            "Commercials: Zero MOQ on repeat lines, Net 60 flexible credit, 15-day validity. "
            "Logistics: 15-day indicative lead time; freight basis frequently unstated. "
            "Tax: GSTIN requires buyer verification (intentionally malformed in E2E test). "
            "Compliance: Incomplete documentation (missing NABL ECT report; pending questionnaire items). "
            "Historical: 86.2% OTD, 1.8% defect rate."
        ),
        "structured_persona_jsonb": {
            "archetype": "flexible_terms_incomplete_docs",
            "registration_cin": "PROP-GJ-2019-7741",
            "factory_capacity_mt_month": 400,
            "moq_pcs": 0,
            "validity_days": 15,
            "product_range": ["custom short-run cartons", "partial SKU coverage", "consumables"],
            "gsm_range": "100-200 GSM",
            "unit_conventions": ["per_piece", "per_kg", "email_shorthand"],
            "freight_policy": "Unspecified — confirm before PO",
            "locations_served": ["Gujarat", "Maharashtra", "Karnataka"],
            "gst_rate_pct": "12",
            "discount_structure": "Negotiable case-by-case",
            "certifications": ["ISO 9001:2015 (copy awaited)", "ECT report missing"],
            "historical_otd_pct": 86.2,
            "historical_defect_rate_pct": 1.8,
        },
        "rough_buyer_note": (
            "Narmada gives Net 60 credit and takes tiny urgent MOQs, but emails casual incomplete quotes, "
            "leaves freight/GST vague, and frequently forgets to attach ECT reports."
        ),
    },
]
