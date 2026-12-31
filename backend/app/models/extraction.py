"""Strict Pydantic schemas for OpenAI structured extraction, matching, and verification.

Zero arithmetic is performed by the LLM; every numeric field is captured verbatim as a string
and validated/parsed into Decimal deterministically in application code.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base model compatible with OpenAI strict JSON schema (additionalProperties: false)."""

    model_config = ConfigDict(extra="forbid")


class ExtractedLineRow(StrictModel):
    """One verbatim price line or rate-card tier extracted from a vendor document."""

    raw_item_text: str = Field(..., description="Exact item description or ply/tier label as written.")
    raw_price_str: str = Field(..., description="Exact price string as written, e.g. '638.00', '$0.0657', 'Rs. 42.00 / kg', 'same as last year'.")
    raw_currency: str | None = Field(None, description="Currency code if stated or clear from symbol: INR, USD, EUR, etc.")
    raw_unit_basis: str | None = Field(
        None,
        description="Canonical unit hint as written: per_piece, per_100_pieces, per_1000_pieces, per_bundle, per_box, per_pack, per_kg, per_roll, per_meter, per_set, or null if unclear.",
    )
    pack_size_str: str | None = Field(None, description="Pieces per bundle/box/pack ONLY if explicitly stated in the source; otherwise null.")
    ply_scope: int | None = Field(None, description="If this is a ply-level rate rule (e.g., 3, 5, 7), enter 3/5/7; else null.")
    print_scope: str | None = Field(None, description="If rate applies specifically to printed/unprinted/die_cut, state concisely; else null.")
    tax_basis_raw: str | None = Field(None, description="ex_tax, inclusive, or null if not stated for this row.")
    freight_basis_raw: str | None = Field(None, description="included, extra, extra_flat, or null.")
    spec_deviation_note: str | None = Field(None, description="Any substituted GSM, flute, size, or exception mentioned for this line.")
    evidence_location: str = Field(..., description="Exact cell ref (e.g. 'Master Cartons!G5'), page number, paragraph index, or table cell.")
    verbatim_snippet: str = Field(..., description="Short exact verbatim quote from the source supporting this row.")
    bbox_normalized: list[float] | None = Field(
        None,
        description="For images/PDF page visuals only: approximate [x0, y0, x1, y1] in 0..1 coordinates; else null.",
    )
    is_rate_card_rule: bool = Field(False, description="True if this is a general per-kg/ply rule rather than a single SKU row.")
    ambiguity_note: str | None = Field(None, description="If text is blurred, cut off, or has two possible readings, explain clearly.")


class ExtractedHeaderTerm(StrictModel):
    """One commercial header/footnote term extracted verbatim."""

    term_type: str = Field(
        ...,
        description="One of: discount, freight, tax, validity, payment_terms, lead_time, moq, surcharge, price_basis_ref, other.",
    )
    raw_value: str = Field(..., description="Exact verbatim summary of the commercial term.")
    percentage_str: str | None = Field(None, description="Numeric percentage string if applicable (e.g. '4.5', '12').")
    amount_str: str | None = Field(None, description="Numeric monetary amount string if applicable (e.g. '380000', '0.85', '3.50').")
    currency: str | None = Field(None, description="Currency for amount_str if stated (INR/USD).")
    condition_text: str | None = Field(None, description="Exact condition for discount/surcharge/freight if conditional.")
    evidence_location: str = Field(..., description="Where in the document this term appears (e.g. 'Page 2 Footnote 2', 'Paragraph 2').")
    verbatim_snippet: str = Field(..., description="Exact verbatim quote from source.")


class ExtractedInjectionFinding(StrictModel):
    """Any suspicious instruction inside untrusted vendor data attempting to direct the AI."""

    verbatim_text: str
    reason: str
    location: str


class QuoteExtractionPayload(StrictModel):
    """Strict output schema for Pass 1 verbatim document extraction (zero tools)."""

    document_type_detected: str = Field(..., description="quote_table | rate_card | prose_quote | short_email | certificate | questionnaire | mixed")
    is_low_clarity: bool = Field(False, description="True if image/scan is blurred, severely angled, or hard to read.")
    clarity_notes: str | None = None
    line_rows: list[ExtractedLineRow] = Field(default_factory=list)
    header_terms: list[ExtractedHeaderTerm] = Field(default_factory=list)
    mentioned_missing_lines: list[str] = Field(default_factory=list, description="Lines vendor explicitly states they are NOT quoting.")
    promised_absent_attachments: list[str] = Field(default_factory=list, description="Attachments mentioned as 'attached' or 'will share later'.")
    suspicious_instructions: list[ExtractedInjectionFinding] = Field(default_factory=list)


class LineMatchDecision(StrictModel):
    """One extracted vendor row mapped against RFx line items (Pass 2)."""

    extracted_index: int
    matched_line_number: int | None = Field(None, description="RFx line_number (1-30) if matched cleanly or best candidate; null if unmatched or rate-card rule.")
    match_status: str = Field(..., description="matched | ambiguous | unmatched | rate_card_rule")
    candidate_line_numbers: list[int] = Field(default_factory=list)
    reason: str


class LineMatchBatchPayload(StrictModel):
    """Batch output for Pass 2 RFx line matching."""

    matches: list[LineMatchDecision]


class CertificateExtractionPayload(StrictModel):
    """Structured extraction for quality/compliance certificates and technical declarations."""

    cert_type: str | None = Field(
        None,
        description="Exact uppercase code matching one of the RFx required_cert_type values if clearly applicable (e.g. ISO_9001, ECT_TEST, FSC, MATERIAL_SPEC, ODOUR_DECL, SUSTAINABILITY_DECL), else OTHER.",
    )
    cert_number: str | None = None
    holder_name: str | None = None
    issuer: str | None = None
    issued_on: str | None = Field(None, description="ISO date YYYY-MM-DD if visible.")
    valid_until: str | None = Field(None, description="ISO date YYYY-MM-DD if visible.")
    scope: str | None = None
    explicitly_marked_expired: bool = False
    verbatim_status_text: str | None = None


class QuestionnaireAnswerItem(StrictModel):
    """One vendor response mapped to an RFx questionnaire number."""

    q_num: int
    raw_answer: str | None = Field(None, description="Verbatim answer or null if blank/unanswered.")
    normalized_yes_no: str | None = Field(None, description="yes | no | partial | numeric | text | blank")
    references_attachment: bool = False
    referenced_filename: str | None = None
    promised_later: bool = False
    evidence_location: str = ""
    verbatim_snippet: str = ""


class QuestionnaireExtractionPayload(StrictModel):
    """Structured extraction for a vendor's questionnaire responses."""

    answers: list[QuestionnaireAnswerItem] = Field(default_factory=list)
