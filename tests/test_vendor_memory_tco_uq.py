"""Tests for org-wide vendor memory, questionnaires, Excel template, relative rules, TCO & UQ."""

from __future__ import annotations

import io
from decimal import Decimal
from uuid import UUID, uuid4

import openpyxl
import psycopg
import pytest

from backend.app.config import get_settings
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.services.excel_template_service import _safe, build_standard_rfx_excel_template
from backend.app.services.questionnaire_service import (
    add_rfx_question,
    list_default_templates,
    reorder_rfx_questions,
    reset_rfx_questions_to_defaults,
    soft_delete_rfx_question,
)
from backend.app.services.relative_rule_engine import (
    AnchorQuote,
    ItemContext,
    RuleInput,
    resolve_item_relative_price,
)
from backend.app.services.rfx_copilot_service import get_rfx_full
from backend.app.services.rfx_lifecycle_service import create_rfx, soft_delete_rfx
from backend.app.services.tco_service import classify_cross_border, compute_tco_components
from backend.app.services.uq_service import (
    compute_selective_prediction_metrics,
    evaluate_cross_strategy_disagreement,
)
from backend.app.services.vendor_profile_service import (
    add_vendor_quote_history,
    create_org_vendor,
    create_vendor_note,
    get_org_vendor_detail,
    get_vendor_note_revisions,
    update_vendor_note,
)


@pytest.fixture()
def isolated_schema(monkeypatch):
    """Run live PostgreSQL tests inside a disposable schema so live data stays untouched."""
    settings = get_settings()
    orig_schema = settings.db_schema
    temp_schema = f"test_vm_tco_{uuid4().hex[:8]}"
    ddl = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{temp_schema}"')
            cur.execute(f'SET search_path TO "{temp_schema}", public')
            cur.execute(ddl)

    monkeypatch.setattr(settings, "db_schema", temp_schema)
    try:
        yield temp_schema
    finally:
        monkeypatch.setattr(settings, "db_schema", orig_schema)
        with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{temp_schema}" CASCADE')


def test_relative_rule_exact_percent_and_plastics_discount() -> None:
    item = ItemContext(
        line_item_id="l1",
        item_code="PL-STR-01",
        description="PP Strapping Roll",
        ply=None,
        is_printed=False,
        category_tags=("plastics",),
    )
    rules = [
        RuleInput("r1", "category", "plastics", "last_awarded", "percent_delta", Decimal("-15"), None, "-15% discount for plastics"),
    ]
    anchors = [
        AnchorQuote("h1", "last_awarded", Decimal("100.00"), Decimal("100.00"), "INR", "per_piece", "FY2025-26", "2026-01-01"),
    ]
    out = resolve_item_relative_price(item=item, rules=rules, historical_anchors=anchors)
    assert out["matched"] is True
    assert out["status"] == "derived"
    assert Decimal(out["resolved_price_inr"]) == Decimal("85.0000")


def test_relative_rule_collision_paper_vs_packing_tape_is_ambiguous() -> None:
    kraft_tape = ItemContext(
        line_item_id="l2",
        item_code="TP-KRF-01",
        description="Kraft Paper Packing Tape",
        ply=None,
        is_printed=False,
        category_tags=("paper_products", "packing_tape"),
    )
    rules = [
        RuleInput("r1", "category", "paper_products", "last_awarded", "percent_delta", Decimal("5"), None, "+5% increase for paper products"),
        RuleInput("r2", "category", "packing_tape", "last_awarded", "percent_delta", Decimal("10"), None, "+10% increase in packing tape"),
    ]
    anchors = [
        AnchorQuote("h1", "last_awarded", Decimal("200.00"), Decimal("200.00"), "INR", "per_piece", "FY2025-26", "2026-01-01"),
    ]
    out = resolve_item_relative_price(item=kraft_tape, rules=rules, historical_anchors=anchors)
    assert out["status"] == "ambiguous"
    assert out["resolved_price_inr"] is None
    assert Decimal(out["sensitivity_low_inr"]) == Decimal("210.0000")
    assert Decimal(out["sensitivity_high_inr"]) == Decimal("220.0000")
    assert Decimal(out["spread_inr"]) == Decimal("10.00")
    assert "relative_rule_collision" in out["flags"]


def test_relative_rule_missing_anchor_is_never_zero() -> None:
    new_sku = ItemContext("l3", "NEW-99", "Brand New SKU", 5, True, ("corrugated_5ply",))
    rules = [RuleInput("r1", "all_items", "*", "unspecified_last_year", "percent_delta", Decimal("10"), None, "+10% vs last year")]
    out = resolve_item_relative_price(item=new_sku, rules=rules, historical_anchors=[])
    assert out["status"] == "missing"
    assert out["resolved_price_inr"] is None
    assert "missing_historical_anchor" in out["flags"]


def test_relative_rule_conflicting_anchors_flagged() -> None:
    item = ItemContext("l4", "BOX-1", "Box 1", 5, True, ("corrugated_5ply",))
    rules = [RuleInput("r1", "all_items", "*", "unspecified_last_year", "percent_delta", Decimal("10"), None, "+10% vs last year")]
    anchors = [
        AnchorQuote("h1", "last_quoted", Decimal("100.00"), Decimal("100.00"), "INR", "per_piece", "FY2025-26", "2026-01-01"),
        AnchorQuote("h2", "last_awarded", Decimal("90.00"), Decimal("90.00"), "INR", "per_piece", "FY2025-26", "2026-02-01"),
    ]
    out = resolve_item_relative_price(item=item, rules=rules, historical_anchors=anchors)
    assert out["status"] == "ambiguous"
    assert "conflicting_historical_anchors" in out["flags"]


def test_tco_cross_border_and_components_decimal() -> None:
    assert classify_cross_border("Maharashtra", "IN", "Maharashtra", "IN") == "same_state"
    assert classify_cross_border("Gujarat", "IN", "Maharashtra", "IN") == "interstate"
    assert classify_cross_border("Guangdong", "CN", "Maharashtra", "IN") == "international"
    assert classify_cross_border("", "IN", "Maharashtra", "IN") == "unknown"

    # Base 100 + freight 2 = 102; toll 5% on base = 5 + fixed 1000/1000 = 1 -> 6/pc
    # Credit: Net 60 vs benchmark 30 at 10% p.a. -> saves money (negative cost)
    # Lead time: 18d vs 10d target = 8 late days at 0.1%/day -> +0.8% of 102
    res = compute_tco_components(
        base_unit_inr=Decimal("100"),
        freight_per_piece_inr=Decimal("2"),
        annual_qty=Decimal("1000"),
        toll_duty_pct=Decimal("5"),
        toll_duty_fixed_inr=Decimal("1000"),
        vendor_credit_days=60,
        credit_benchmark_days=30,
        cost_of_capital_pct_annual=Decimal("10"),
        vendor_lead_time_days=18,
        target_lead_time_days=10,
        delay_cost_pct_per_day=Decimal("0.1"),
    )
    assert res["toll_duty_per_piece_inr"] == Decimal("6.0000")
    assert res["credit_cost_per_piece_inr"] < Decimal("0")
    assert res["lead_time_cost_per_piece_inr"] > Decimal("0")
    assert res["tco_unit_inr"] == Decimal("102") + res["toll_duty_per_piece_inr"] + res["credit_cost_per_piece_inr"] + res["lead_time_cost_per_piece_inr"]


def test_uq_disagreement_and_selective_prediction() -> None:
    primary = [
        {"matched_line_number": 1, "raw_price_str": "100", "parsed_price": Decimal("100"), "raw_unit_basis": "per_piece"},
        {"matched_line_number": 2, "raw_price_str": "50", "parsed_price": Decimal("50"), "raw_unit_basis": "per_kg"},
        {"matched_line_number": 3, "raw_price_str": "75", "parsed_price": Decimal("75"), "raw_unit_basis": "per_piece"},
    ]
    secondary = [
        {"matched_line_number": 1, "raw_price_str": "100", "parsed_price": Decimal("100"), "raw_unit_basis": "per_piece"},
        {"matched_line_number": 2, "raw_price_str": "55", "parsed_price": Decimal("55"), "raw_unit_basis": "per_kg"},
    ]
    dis = evaluate_cross_strategy_disagreement(primary, secondary)
    assert dis["agreed_count"] == 1
    assert dis["disagreement_count"] == 2

    metrics = compute_selective_prediction_metrics([
        {"status": "stated", "is_correct": True},
        {"status": "buyer_confirmed", "is_correct": True},
        {"status": "ambiguous", "is_correct": False},
        {"status": "derived", "is_correct": True},
    ])
    assert metrics["coverage"] == 0.5
    assert metrics["selective_accuracy"] == 1.0
    assert metrics["silent_errors_in_auto_accept"] == 0
    assert metrics["routing_error_recall"] == 1.0


def test_excel_formula_injection_sanitized() -> None:
    assert _safe("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert _safe("+10% vs LY") == "'+10% vs LY"
    assert _safe("Corrugated Box") == "Corrugated Box"


def test_live_default_questionnaire_and_excel_template_roundtrip(isolated_schema: str) -> None:
    defaults = list_default_templates()
    assert len(defaults) == 10

    rfx_payload, is_replay = create_rfx(
        title="Test Questionnaire & Template RFx",
        buyer_company="Test Org Ltd",
        buyer_state="Maharashtra",
        buyer_country="IN",
        seed_default_questionnaire=True,
        idempotency_key=f"test-qt-{uuid4().hex}",
    )
    assert not is_replay
    rid = UUID(rfx_payload["id"])

    full = get_rfx_full(rid)
    assert len(full["questions"]) == 10

    added = add_rfx_question(rid, {"category": "Logistics", "question_text": "Who pays highway tolls?", "is_mandatory": True})
    full2 = get_rfx_full(rid)
    assert len(full2["questions"]) == 11

    # Reorder last to first
    ids = [UUID(q["id"]) for q in full2["questions"]]
    reordered = reorder_rfx_questions(rid, [ids[-1], *ids[:-1]])
    assert reordered[0]["question_text"] == "Who pays highway tolls?"

    soft_delete_rfx_question(rid, UUID(added["id"]))
    assert len(get_rfx_full(rid)["questions"]) == 10

    # Reset defaults
    reset = reset_rfx_questions_to_defaults(rid)
    assert len(reset) == 10

    # Generate and inspect 4-tab standard org Excel template
    xlsx_bytes, fname = build_standard_rfx_excel_template(rid)
    assert fname.endswith(".xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Instructions", "Vendor Info & Terms", "Line Items Quote", "Questionnaire"]
    assert wb["Questionnaire"].max_row == 11  # header + 10 questions


def test_live_org_vendor_and_immutable_note_revisions(isolated_schema: str) -> None:
    code = f"TV{uuid4().hex[:6].upper()}"
    v = create_org_vendor({
        "name": f"Test Vendor {code}",
        "vendor_code": code,
        "origin_city": "Pune",
        "origin_state": "Maharashtra",
        "origin_country": "IN",
        "default_currency": "USD",
        "shipping_responsibility": "buyer_ex_works",
        "typical_lead_time_days": 10,
        "typical_credit_days": 30,
    })
    vid = UUID(v["id"])

    note = create_vendor_note(
        vid,
        raw_note="always quotes USD, excludes shipping, 10 day turnaround",
        cleaned_summary="Quotes in USD only, ex-works (no shipping), 10-day turnaround.",
        tags=["usd_only", "ex_works"],
    )
    nid = UUID(note["id"])

    updated = update_vendor_note(
        vid,
        nid,
        {"cleaned_summary": "Quotes USD ex-works; 10-day lead time; Net 30."},
        change_reason="Added credit term",
    )
    assert "Net 30" in updated["cleaned_summary"]

    revs = get_vendor_note_revisions(vid, nid)
    assert len(revs) == 2
    assert revs[0]["revision_num"] == 2
    assert revs[1]["revision_num"] == 1

    add_vendor_quote_history(vid, {
        "item_code": "BOX-5P-01",
        "item_description": "5-Ply Export Carton",
        "quote_kind": "last_awarded",
        "unit_price": "100.00",
        "currency": "INR",
        "unit_basis": "per_piece",
        "period_label": "FY2025-26",
    })

    # Soft-deleting an RFx in the org MUST NOT delete org-wide vendors, notes, or quote history
    rfx_payload, _ = create_rfx(title="Temp RFx", buyer_company="Org Co")
    pw = get_settings().rfx_delete_password
    if pw and pw.get_secret_value():
        soft_delete_rfx(UUID(rfx_payload["id"]), password=pw.get_secret_value(), reason="Test isolation")

    detail = get_org_vendor_detail(vid)
    assert detail["vendor"]["default_currency"] == "USD"
    assert len(detail["notes"]) == 1
    assert len(detail["quote_history"]) == 1
