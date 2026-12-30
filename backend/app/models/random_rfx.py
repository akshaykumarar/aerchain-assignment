"""Pydantic v2 schemas for the AI-authored, deterministically-priced Random RFx Generator.

Strict separation of responsibilities:
- GeneratedRfxDraft (OpenAI structured output) contains ZERO price, weight, or total fields.
- PreviewLineItem / RandomRfxPreview / CommitLineItem carry exact Decimal values serialized as strings.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

SpendBand = Literal["small_25l_1cr", "mid_1cr_4cr", "large_4cr_10cr"]

ThemeKey = Literal[
    "random",
    "cold_chain_dairy",
    "ecommerce_d2c",
    "pharma_export",
    "automotive_ckd",
    "craft_beverage",
    "consumer_electronics",
    "agro_export",
    "personal_care_retail",
]

FluteType = Literal["B", "C", "E", "BC", "EB", "EC", "BCE", "BCB"]
ItemKind = Literal["corrugated_box", "twine_or_strap", "film_or_tape", "consumable"]
UomType = Literal["piece", "kg", "roll", "bundle", "meter", "set"]
VolumeWeight = Literal["low", "medium", "high", "very_high"]
AnswerType = Literal["yes_no", "text", "number_days"]


class RandomRfxOptions(BaseModel):
    """Buyer-configurable generation options for POST /api/rfx/generate-preview."""

    theme: ThemeKey = "random"
    custom_hint: str = Field("", max_length=300, description="Optional procurement context hint.")
    line_count: int = Field(20, ge=5, le=50, description="Number of coherent SKUs to generate (5–50).")
    spend_band: SpendBand = "mid_1cr_4cr"
    delivery_office_id: UUID | None = Field(
        None, description="Specific active org office UUID, or null to pick one at random."
    )
    include_tailored_questionnaire: bool = True
    include_historical_benchmarks: bool = Field(
        False,
        description="Optional internal vendor-analysis reference only (not part of the RFx sent to vendors).",
    )


# ---------------------------------------------------------------------------
# OpenAI strict structured-output schemas (ZERO arithmetic / pricing fields)
# ---------------------------------------------------------------------------


class DraftLineItem(BaseModel):
    """One SKU specification authored by OpenAI (no price, weight, or spend math).

    Supports both corrugated boxes (L×W×H, ply, flute, GSM) and packaging consumables
    (e.g. twine measured in kg with thickness_mm only, tape/film measured in rolls).
    """

    item_code_suffix: str
    description: str
    product_context: str
    item_kind: ItemKind = "corrugated_box"
    uom: UomType = "piece"
    ply: Literal[3, 5, 7] | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None
    thickness_mm: float | None = None
    dimension_spec: str = ""
    flute_type: FluteType | None = None
    liner_gsms: list[int] = Field(default_factory=list)
    flute_gsms: list[int] = Field(default_factory=list)
    print_spec: str = "Plain unprinted kraft"
    is_printed: bool = False
    is_die_cut: bool = False
    has_nominal_weight: bool = True
    relative_volume_weight: VolumeWeight = "medium"
    notes: str = ""


class DraftQuestion(BaseModel):
    """One scenario-specific quality/compliance question authored by OpenAI."""

    category: str
    question_text: str
    is_mandatory: bool
    requires_attachment: bool
    required_cert_type: str | None = None
    expected_answer_type: AnswerType = "text"


class GeneratedRfxDraft(BaseModel):
    """Top-level OpenAI structured output payload for random RFx authoring."""

    title: str
    category: str
    description: str
    buyer_contact: str
    buyer_email: str
    incoterm_freight_basis: str
    tax_treatment: str
    payment_terms: str
    validity_days: int
    contract_duration_months: int
    theme_summary: str
    lines: list[DraftLineItem]
    scenario_specific_questions: list[DraftQuestion] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Deterministic validated preview & commit payloads
# ---------------------------------------------------------------------------


class PreviewLineItem(BaseModel):
    """Validated SKU with deterministically computed weight/benchmark matching its item_kind & UOM."""

    line_number: int
    item_code: str
    description: str
    product_context: str = ""
    item_kind: ItemKind = "corrugated_box"
    ply: Literal[3, 5, 7] | None = None
    length_mm: str | None = None
    width_mm: str | None = None
    height_mm: str | None = None
    thickness_mm: str | None = None
    dimension_spec: str = ""
    flute_type: str = ""
    liner_gsms: list[int] = Field(default_factory=list)
    flute_gsms: list[int] = Field(default_factory=list)
    flute_codes: list[str] = Field(default_factory=list)
    gsm_label: str = ""
    print_spec: str = ""
    is_printed: bool = False
    is_die_cut: bool = False
    nominal_weight_kg: str | None = None
    rsc_estimated_weight_kg: str | None = None
    weight_source: Literal["nominal", "rsc_derived", "not_applicable"] = "nominal"
    annual_qty: str
    uom: str = "piece"
    benchmark_inr_per_piece: str
    benchmark_annual_spend_inr: str
    category_tags: list[str] = Field(default_factory=list)
    notes: str = ""


class PreviewQuestion(BaseModel):
    """One merged questionnaire row (org default or scenario-specific AI addition)."""

    q_num: int
    category: str
    question_text: str
    is_mandatory: bool
    requires_attachment: bool
    required_cert_type: str | None = None
    expected_answer_type: str = "text"
    source: Literal["org_default", "scenario_ai"] = "org_default"


class RandomRfxPreview(BaseModel):
    """Complete preview returned by POST /api/rfx/generate-preview (zero DB mutations)."""

    theme_key: str
    theme_label: str
    theme_summary: str
    model_id: str
    title: str
    category: str
    description: str
    buyer_company: str
    buyer_contact: str
    buyer_email: str
    delivery_office_id: str | None = None
    delivery_office_label: str
    delivery_location: str
    buyer_state: str
    buyer_country: str
    incoterm_freight_basis: str
    tax_treatment: str
    payment_terms: str
    validity_days: int
    contract_duration_months: int
    spend_band: SpendBand
    estimated_annual_spend_inr: str
    ply_mix: dict[str, int]
    missing_weight_count: int
    include_tailored_questionnaire: bool
    include_historical_benchmarks: bool
    lines: list[PreviewLineItem]
    questions: list[PreviewQuestion]
    warnings: list[str] = Field(default_factory=list)


class CommitLineItem(BaseModel):
    """Buyer-approved SKU submitted for server-side re-validation & DB commit."""

    item_code: str = Field(..., min_length=2, max_length=64)
    description: str = Field(..., min_length=2, max_length=400)
    item_kind: ItemKind = "corrugated_box"
    ply: Literal[3, 5, 7] | None = None
    length_mm: str | None = None
    width_mm: str | None = None
    height_mm: str | None = None
    thickness_mm: str | None = None
    dimension_spec: str = Field("", max_length=160)
    flute_type: str = Field("", max_length=12)
    liner_gsms: list[int] = Field(default_factory=list)
    flute_gsms: list[int] = Field(default_factory=list)
    flute_codes: list[str] = Field(default_factory=list)
    print_spec: str = Field("Plain unprinted kraft", max_length=200)
    is_printed: bool = False
    is_die_cut: bool = False
    has_nominal_weight: bool = True
    nominal_weight_kg: str | None = None
    annual_qty: str
    uom: str = Field("piece", max_length=32)
    notes: str = Field("", max_length=600)


class CommitQuestion(BaseModel):
    """Buyer-approved questionnaire item submitted for atomic DB commit."""

    category: str = Field("General", max_length=120)
    question_text: str = Field(..., min_length=4, max_length=1000)
    is_mandatory: bool = False
    requires_attachment: bool = False
    required_cert_type: str | None = Field(None, max_length=64)
    expected_answer_type: AnswerType = "text"


class RandomRfxCommitRequest(BaseModel):
    """Edited preview payload persisted via POST /api/rfx/generate-commit."""

    title: str = Field(..., min_length=2, max_length=300)
    category: str = Field("Corrugated Packaging", max_length=120)
    description: str = Field("", max_length=2000)
    buyer_contact: str = Field("", max_length=150)
    buyer_email: str = Field("", max_length=200)
    delivery_office_id: UUID | None = None
    incoterm_freight_basis: str = Field("", max_length=200)
    tax_treatment: str = Field("", max_length=200)
    payment_terms: str = Field("", max_length=200)
    validity_days: int | None = Field(90, ge=1, le=3650)
    contract_duration_months: int | None = Field(12, ge=1, le=120)
    theme_key: str = Field("random", max_length=64)
    theme_label: str = Field("", max_length=120)
    model_id: str = Field("", max_length=120)
    include_historical_benchmarks: bool = Field(
        False,
        description="Optional internal vendor-analysis reference only (not part of the RFx).",
    )
    lines: list[CommitLineItem] = Field(..., min_length=1, max_length=50)
    questions: list[CommitQuestion] = Field(default_factory=list, max_length=40)
    idempotency_key: str | None = Field(None, max_length=200)
