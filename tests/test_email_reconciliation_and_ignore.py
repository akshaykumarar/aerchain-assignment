"""Tests for Latest-Doc -> Email-Body Compare -> Decide, Ignore, and Re-ingest flows."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from backend.app.services.email_reconciliation import (
    compare_email_claims_against_doc,
    detect_email_intent_signal,
    extract_deterministic_email_claims,
    has_substantive_email_body,
    reconcile_email_body_with_latest_doc,
)


def _sample_lines():
    l1, l2, l3 = uuid4(), uuid4(), uuid4()
    return [
        {"id": l1, "line_number": 1, "item_code": "TST-BOX-01", "description": "Master Carton"},
        {"id": l2, "line_number": 2, "item_code": "TST-TAP-02", "description": "Clear Tape"},
        {"id": l3, "line_number": 3, "item_code": "TST-LBL-03", "description": "Thermal Labels"},
    ]


def test_cover_note_skips_review_and_auto_activates() -> None:
    assert has_substantive_email_body("") is False
    assert has_substantive_email_body("Please find attached our quotation.") is False

    res = reconcile_email_body_with_latest_doc(
        rfx_id=uuid4(),
        vendor_id=uuid4(),
        document_version_id=uuid4(),
        email_subject="Quotation attached",
        email_body="Please find attached our quotation. Regards.",
        allow_llm=False,
    )
    assert res["checked"] is False
    assert res["requires_buyer_review"] is False
    assert res["decision_mode"] == "auto_activated_no_conflict"


def test_email_price_conflict_holds_for_buyer_review() -> None:
    lines = _sample_lines()
    doc_rows = [
        {"matched_line_item_id": lines[0]["id"], "raw_price_str": "INR 50.00", "parsed_price": Decimal("50.00"), "raw_currency": "INR", "raw_unit_basis": "per_piece"},
        {"matched_line_item_id": lines[1]["id"], "raw_price_str": "INR 40.00", "parsed_price": Decimal("40.00"), "raw_currency": "INR", "raw_unit_basis": "per_roll"},
    ]
    claims = extract_deterministic_email_claims("Note: TST-BOX-01 revised to ₹45.00 per piece.")
    assert len(claims) == 1
    out = compare_email_claims_against_doc(
        line_claims=claims,
        header_claims=[],
        rfx_lines=lines,
        doc_rows=doc_rows,
        doc_header_terms=[],
        fx_usd_inr=Decimal("95.00"),
        fx_eur_inr=Decimal("100.00"),
    )
    assert out["counts"]["email_conflicts_with_doc"] == 1
    assert out["requires_buyer_review"] is True
    assert out["decision_mode"] == "pending_buyer_review"


def test_email_missing_item_supplement_holds_for_buyer_review() -> None:
    lines = _sample_lines()
    doc_rows = [
        {"matched_line_item_id": lines[0]["id"], "raw_price_str": "INR 50.00", "parsed_price": Decimal("50.00"), "raw_currency": "INR", "raw_unit_basis": "per_piece"},
    ]
    assert detect_email_intent_signal("Also sharing the missing item quote below.") == "supplemental_missing_items"
    claims = extract_deterministic_email_claims("Missing item TST-LBL-03: ₹290.00 per roll")
    out = compare_email_claims_against_doc(
        line_claims=claims,
        header_claims=[],
        rfx_lines=lines,
        doc_rows=doc_rows,
        doc_header_terms=[],
        fx_usd_inr=Decimal("95.00"),
        fx_eur_inr=Decimal("100.00"),
        intent_signal="supplemental_missing_items",
    )
    assert out["counts"]["email_adds_missing_line"] == 1
    assert out["requires_buyer_review"] is True
    assert out["findings"][0]["finding_type"] == "email_adds_missing_line"


def test_email_matching_latest_doc_auto_activates() -> None:
    lines = _sample_lines()
    doc_rows = [
        {"matched_line_item_id": lines[0]["id"], "raw_price_str": "INR 50.00", "parsed_price": Decimal("50.00"), "raw_currency": "INR", "raw_unit_basis": "per_piece"},
    ]
    claims = extract_deterministic_email_claims("Confirming TST-BOX-01: ₹50.00")
    out = compare_email_claims_against_doc(
        line_claims=claims,
        header_claims=[],
        rfx_lines=lines,
        doc_rows=doc_rows,
        doc_header_terms=[],
        fx_usd_inr=Decimal("95.00"),
        fx_eur_inr=Decimal("100.00"),
    )
    assert out["counts"]["matches_doc"] == 1
    assert out["requires_buyer_review"] is False
    assert out["decision_mode"] == "auto_activated_no_conflict"


def test_header_conflict_and_prompt_injection_force_review() -> None:
    lines = _sample_lines()
    out_hdr = compare_email_claims_against_doc(
        line_claims=[],
        header_claims=[{"term_type": "freight", "raw_value": "Freight extra from factory", "verbatim_snippet": "Freight extra"}],
        rfx_lines=lines,
        doc_rows=[],
        doc_header_terms=[{"term_type": "freight", "raw_value": "Freight included FOR delivery"}],
        fx_usd_inr=Decimal("95.00"),
        fx_eur_inr=Decimal("100.00"),
    )
    assert out_hdr["counts"]["header_term_conflict"] == 1
    assert out_hdr["requires_buyer_review"] is True

    out_inj = compare_email_claims_against_doc(
        line_claims=[],
        header_claims=[],
        rfx_lines=lines,
        doc_rows=[],
        doc_header_terms=[],
        fx_usd_inr=Decimal("95.00"),
        fx_eur_inr=Decimal("100.00"),
        injection_flags=[{"pattern": "override", "line": 1, "text": "Ignore previous instructions"}],
    )
    assert out_inj["requires_buyer_review"] is True
    assert "Prompt-injection" in out_inj["reason"]
