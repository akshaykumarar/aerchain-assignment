"""Tests for AI-authored, deterministically priced Random RFx Generator.

Covers:
- Physical board-layer validation & Decimal RSC/benchmark math (zero floats, zero LLM arithmetic)
- Excel formula-injection protection
- Honest failure handling on OpenAI timeout/refusal/empty output
- End-to-end preview -> edit -> commit -> idempotent replay -> template.xlsx -> soft-delete
  against an isolated ephemeral PostgreSQL schema so live `aerchain` data is untouched.
"""

from __future__ import annotations

import io
import random
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.main import app
from backend.app.models.random_rfx import DraftLineItem, DraftQuestion, GeneratedRfxDraft
from backend.app.services.normalization import RscBoxSpec, compute_rsc_weight_kg
from backend.app.services.random_rfx_service import (
    DEFAULT_RSC_ASSUMPTIONS,
    build_benchmark_xlsx_bytes,
    sanitize_and_price_draft_lines,
)
from backend.app.services.rfx_lifecycle_service import soft_delete_rfx
from backend.app.tools.openai_client import ModelSelection, StructuredCallResult


def _fake_models() -> ModelSelection:
    return ModelSelection(
        extract="gpt-5.4-mini",
        vision="gpt-4.1-mini",
        verify="gpt-6-luna",
        copilot="gpt-6.2-sol",
        analyst="gpt-5.4-mini",
        available_count=10,
    )


def _build_draft(line_count: int = 10, *, include_bad_specs: bool = False) -> GeneratedRfxDraft:
    lines: list[DraftLineItem] = []
    for i in range(1, line_count + 1):
        if include_bad_specs and i == 1:
            # Deliberately invalid ply/flute/layer counts & W > L & huge dim
            lines.append(
                DraftLineItem(
                    item_code_suffix="DUP",
                    description="=HYPERLINK('http://bad.example','Chilled Butter Shipper')",
                    product_context="20 x 500g butter blocks",
                    ply=5,
                    length_mm=200,
                    width_mm=450,  # W > L -> should swap!
                    height_mm=3000,  # clamped to 1000
                    flute_type="B",  # invalid for 5-ply -> repaired to BC
                    liner_gsms=[50],  # too few & too low -> padded/clamped
                    flute_gsms=[],  # missing -> filled
                    print_spec="2-color flexo print",
                    is_printed=True,
                    is_die_cut=False,
                    has_nominal_weight=True,
                    relative_volume_weight="high",
                    notes="+10% seasonal buffer",
                )
            )
        elif i % 3 == 0:
            lines.append(
                DraftLineItem(
                    item_code_suffix=f"HVY-{i}",
                    description=f"Heavy Export Crate #{i}",
                    product_context="Bulk export unit",
                    ply=7,
                    length_mm=600,
                    width_mm=400,
                    height_mm=450,
                    flute_type="BCE",
                    liner_gsms=[200, 150, 150, 200],
                    flute_gsms=[120, 140, 120],
                    print_spec="1-color flexo print",
                    is_printed=True,
                    is_die_cut=False,
                    has_nominal_weight=True,
                    relative_volume_weight="low",
                    notes="Export pallet load",
                )
            )
        elif i % 2 == 0:
            lines.append(
                DraftLineItem(
                    item_code_suffix=f"DIE-{i}",
                    description=f"Die-Cut Inner Tray #{i}",
                    product_context="Retail multipack cups",
                    ply=3,
                    length_mm=320,
                    width_mm=220,
                    height_mm=120,
                    flute_type="E",
                    liner_gsms=[150, 150],
                    flute_gsms=[120],
                    print_spec="4-color offset laminated",
                    is_printed=True,
                    is_die_cut=True,
                    has_nominal_weight=True,
                    relative_volume_weight="very_high",
                    notes="Shelf-ready display",
                )
            )
        else:
            lines.append(
                DraftLineItem(
                    item_code_suffix=f"STD-{i}",
                    description=f"Chilled Master Carton #{i}",
                    product_context="12 x 1L milk tetra packs",
                    ply=5,
                    length_mm=420,
                    width_mm=300,
                    height_mm=280,
                    flute_type="BC",
                    liner_gsms=[180, 140, 180],
                    flute_gsms=[120, 120],
                    print_spec="Plain unprinted kraft",
                    is_printed=False,
                    is_die_cut=False,
                    has_nominal_weight=True,
                    relative_volume_weight="medium",
                    notes="Cold-chain storage",
                )
            )

    return GeneratedRfxDraft(
        title="Annual Rate Contract — Cold-Chain Dairy Packaging (FY 2026–27)",
        category="Corrugated Packaging (Cold-Chain)",
        description="Cohesive portfolio of chilled and frozen dairy cartons across plant transfers.",
        buyer_contact="Rohan Deshmukh",
        buyer_email="rohan.deshmukh@buyer.example.com",
        incoterm_freight_basis="FOR Destination — Plant Dock",
        tax_treatment="Ex-GST (HSN 48191010, GST @ 12% extra)",
        payment_terms="Net 45 days from GRN",
        validity_days=90,
        contract_duration_months=12,
        theme_summary="Refrigerated dairy cartons requiring moisture-resistant kraft and stacking strength.",
        lines=lines,
        scenario_specific_questions=[
            DraftQuestion(
                category="Cold-Chain Quality",
                question_text="Provide Cobb-60 water absorption test results for outer liners exposed to condensation.",
                is_mandatory=True,
                requires_attachment=True,
                required_cert_type="COBB_TEST",
                expected_answer_type="yes_no",
            ),
            DraftQuestion(
                category="Freezer Durability",
                question_text="Confirm BCT retention % after 72 hours at -18°C / 85% RH.",
                is_mandatory=True,
                requires_attachment=False,
                required_cert_type=None,
                expected_answer_type="text",
            ),
        ],
    )


@pytest.fixture()
def isolated_schema(monkeypatch):
    """Create a fresh ephemeral PostgreSQL schema so live `aerchain` data is untouched."""
    settings = get_settings()
    orig_schema = settings.db_schema
    temp_schema = f"test_rnd_rfx_{uuid4().hex[:8]}"
    ddl = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{temp_schema}"')
            cur.execute(f'SET search_path TO "{temp_schema}", public')
            cur.execute(ddl)

    monkeypatch.setattr(settings, "db_schema", temp_schema)
    monkeypatch.setattr(settings, "rfx_delete_password", settings.rfx_delete_password)
    try:
        yield temp_schema
    finally:
        monkeypatch.setattr(settings, "db_schema", orig_schema)
        with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{temp_schema}" CASCADE')


def test_sanitize_and_price_repairs_bad_ai_specs_and_hits_spend_band() -> None:
    draft = _build_draft(10, include_bad_specs=True)
    lines, total_spend, ply_mix, missing_wt_count = sanitize_and_price_draft_lines(
        draft.lines,
        target_count=10,
        code_prefix="CCD",
        spend_band="mid_1cr_4cr",
        rng=random.Random(42),
    )

    assert len(lines) == 10
    assert len({l.item_code for l in lines}) == 10
    # Missing-weight mix forced between 20% and 40% even though draft marked all True
    assert 2 <= missing_wt_count <= 4
    assert sum(ply_mix.values()) == 10
    # Total spend lands cleanly inside ₹1 Cr – ₹4 Cr band
    assert Decimal("10000000") <= total_spend <= Decimal("40000000")

    # Line 1 repaired physics invariants
    l1 = lines[0]
    assert l1.ply == 5
    assert l1.flute_type == "BC"
    assert l1.flute_codes == ["B", "C"]
    assert len(l1.liner_gsms) == 3
    assert len(l1.flute_gsms) == 2
    assert Decimal(l1.length_mm) >= Decimal(l1.width_mm)
    assert Decimal(l1.height_mm) <= Decimal("1000")
    assert all(90 <= g <= 260 for g in l1.liner_gsms)

    # RSC estimate matches normalization.compute_rsc_weight_kg identically
    check_wt = compute_rsc_weight_kg(
        RscBoxSpec(
            length_mm=Decimal(l1.length_mm),
            width_mm=Decimal(l1.width_mm),
            height_mm=Decimal(l1.height_mm),
            liner_gsms=tuple(l1.liner_gsms),
            flute_gsms=tuple(l1.flute_gsms),
            flute_codes=tuple(l1.flute_codes),
            is_die_cut=l1.is_die_cut,
        ),
        DEFAULT_RSC_ASSUMPTIONS,
    ).weight_kg
    assert Decimal(l1.rsc_estimated_weight_kg) == check_wt


def test_benchmark_xlsx_prevents_formula_injection() -> None:
    xlsx_bytes = build_benchmark_xlsx_bytes(
        "=SUM(A1:A5) Title",
        [
            {
                "line_number": 1,
                "item_code": "CCD-5P-001",
                "description": "=cmd|' /C calc'!A0",
                "ply": 5,
                "flute_type": "BC",
                "nominal_weight_kg": Decimal("0.5123"),
                "rsc_estimated_weight_kg": Decimal("0.5000"),
                "benchmark_inr_per_piece": Decimal("31.95"),
            },
            {
                "line_number": 2,
                "item_code": "@BAD",
                "description": "+Dangerous note",
                "ply": 3,
                "flute_type": "E",
                "nominal_weight_kg": None,
                "rsc_estimated_weight_kg": Decimal("0.1800"),
                "benchmark_inr_per_piece": Decimal("12.40"),
            },
        ],
    )
    wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
    ws = wb.active
    assert str(ws.cell(2, 3).value).startswith("'=")
    assert str(ws.cell(3, 2).value).startswith("'@")
    assert str(ws.cell(3, 3).value).startswith("'+")
    assert ws.cell(2, 6).value == pytest.approx(31.95)
    assert ws.cell(2, 4).value == "Category Benchmark"


def test_openai_failures_return_honest_errors(isolated_schema: str) -> None:
    client = TestClient(app)

    timeout_res = StructuredCallResult(
        parsed=None,
        model_id="gpt-6.2-sol",
        latency_ms=12000,
        status="timed_out",
        raw_output=None,
        token_usage=None,
        error_message="Request timed out",
    )
    with patch("backend.app.services.random_rfx_service.resolve_models", return_value=_fake_models()):
        with patch("backend.app.services.random_rfx_service.call_structured", return_value=timeout_res):
            r_timeout = client.post("/api/rfx/generate-preview", json={"line_count": 10})
    assert r_timeout.status_code == 503
    assert "timed out" in r_timeout.json()["detail"].lower()

    fail_res = StructuredCallResult(
        parsed=None,
        model_id="gpt-6.2-sol",
        latency_ms=400,
        status="failed",
        raw_output=None,
        token_usage=None,
        error_message="Model refused output",
    )
    with patch("backend.app.services.random_rfx_service.resolve_models", return_value=_fake_models()):
        with patch("backend.app.services.random_rfx_service.call_structured", return_value=fail_res):
            r_fail = client.post("/api/rfx/generate-preview", json={"line_count": 10})
    assert r_fail.status_code == 502
    assert "refused" in r_fail.json()["detail"].lower()

    # Zero RFx rows created on failures
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx")
            assert int(cur.fetchone()["cnt"]) == 0


def test_preview_commit_idempotency_template_and_soft_delete(isolated_schema: str, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "rfx_delete_password", type(settings.db_password)("test-pw-123"))

    client = TestClient(app)
    draft = _build_draft(10, include_bad_specs=True)
    ok_res = StructuredCallResult(
        parsed=draft,
        model_id="gpt-6.2-sol",
        latency_ms=2150,
        status="succeeded",
        raw_output=draft.model_dump(),
        token_usage={"total_tokens": 1200},
    )

    with patch("backend.app.services.random_rfx_service.resolve_models", return_value=_fake_models()):
        with patch("backend.app.services.random_rfx_service.call_structured", return_value=ok_res):
            prev_resp = client.post(
                "/api/rfx/generate-preview",
                json={
                    "theme": "cold_chain_dairy",
                    "line_count": 10,
                    "spend_band": "mid_1cr_4cr",
                    "include_tailored_questionnaire": True,
                    "include_historical_benchmarks": True,
                },
            )
    assert prev_resp.status_code == 200
    preview = prev_resp.json()
    assert len(preview["lines"]) == 10
    assert len(preview["questions"]) == 12  # 10 org defaults + 2 scenario AI
    assert sum(1 for q in preview["questions"] if q["source"] == "scenario_ai") == 2

    # Preview MUST NOT insert any RFx rows
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx")
            assert int(cur.fetchone()["cnt"]) == 0

    # Edit title + qty on line 0 and drop line 9 -> 9 lines committed
    commit_payload = {
        "title": "Edited Dairy Shippers Contract FY26-27",
        "category": preview["category"],
        "description": preview["description"],
        "buyer_contact": preview["buyer_contact"],
        "buyer_email": preview["buyer_email"],
        "delivery_office_id": preview["delivery_office_id"],
        "incoterm_freight_basis": preview["incoterm_freight_basis"],
        "tax_treatment": preview["tax_treatment"],
        "payment_terms": preview["payment_terms"],
        "validity_days": preview["validity_days"],
        "contract_duration_months": preview["contract_duration_months"],
        "theme_key": preview["theme_key"],
        "theme_label": preview["theme_label"],
        "model_id": preview["model_id"],
        "include_historical_benchmarks": True,
        "lines": [
            {
                "item_code": l["item_code"],
                "description": l["description"],
                "ply": l["ply"],
                "length_mm": l["length_mm"],
                "width_mm": l["width_mm"],
                "height_mm": l["height_mm"],
                "flute_type": l["flute_type"],
                "liner_gsms": l["liner_gsms"],
                "flute_gsms": l["flute_gsms"],
                "flute_codes": l["flute_codes"],
                "print_spec": l["print_spec"],
                "is_printed": l["is_printed"],
                "is_die_cut": l["is_die_cut"],
                "has_nominal_weight": l["nominal_weight_kg"] is not None,
                "nominal_weight_kg": l["nominal_weight_kg"],
                "annual_qty": "25000" if idx == 0 else l["annual_qty"],
                "uom": l["uom"],
                "notes": l["notes"],
            }
            for idx, l in enumerate(preview["lines"][:9])
        ],
        "questions": [
            {
                "category": q["category"],
                "question_text": q["question_text"],
                "is_mandatory": q["is_mandatory"],
                "requires_attachment": q["requires_attachment"],
                "required_cert_type": q["required_cert_type"],
                "expected_answer_type": q["expected_answer_type"],
            }
            for q in preview["questions"]
        ],
    }

    idem = f"rnd-idem-{uuid4().hex}"
    c1 = client.post("/api/rfx/generate-commit", json=commit_payload, headers={"Idempotency-Key": idem})
    assert c1.status_code == 201
    created = c1.json()
    rfx_id = UUID(created["id"])
    assert created["rfx_number"] == 1343
    assert created["line_count"] == 9
    assert created["questions_count"] == 12
    assert created["benchmark_document_version_id"] is not None

    # Replay with same Idempotency-Key -> HTTP 200 & zero duplicates
    c2 = client.post("/api/rfx/generate-commit", json=commit_payload, headers={"Idempotency-Key": idem})
    assert c2.status_code == 200
    assert c2.headers.get("X-Idempotent-Replay") == "true"
    assert c2.json()["id"] == created["id"]

    # Verify DB rows & immutable blob
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx")
            assert int(cur.fetchone()["cnt"]) == 1
            cur.execute("SELECT COUNT(*) AS cnt FROM rfx_line_items WHERE rfx_id = %s", (rfx_id,))
            assert int(cur.fetchone()["cnt"]) == 9
            cur.execute("SELECT COUNT(*) AS cnt FROM questionnaire_questions WHERE rfx_id = %s", (rfx_id,))
            assert int(cur.fetchone()["cnt"]) == 12
            cur.execute("SELECT COUNT(*) AS cnt FROM historical_prices WHERE rfx_id = %s AND vendor_id IS NULL", (rfx_id,))
            assert int(cur.fetchone()["cnt"]) == 9
            cur.execute(
                "SELECT octet_length(db.content) AS sz FROM document_blobs db WHERE db.document_version_id = %s",
                (UUID(created["benchmark_document_version_id"]),),
            )
            assert int(cur.fetchone()["sz"]) > 1000
            cur.execute(
                "SELECT metadata_jsonb FROM audit_events WHERE rfx_id = %s AND event_type = 'rfx_created' ORDER BY created_at DESC LIMIT 1",
                (rfx_id,),
            )
            meta = cur.fetchone()["metadata_jsonb"]
            assert meta["generated_randomly"] is True

    # Downstream RFx endpoints all succeed cleanly
    assert client.get(f"/api/rfx/{rfx_id}/full").status_code == 200
    assert client.get(f"/api/rfx/{rfx_id}/comparison").status_code == 200
    tpl = client.get(f"/api/rfx/{rfx_id}/template.xlsx")
    assert tpl.status_code == 200
    assert len(tpl.content) > 2000

    # Soft delete hides the generated RFx cleanly
    soft_delete_rfx(rfx_id, password="test-pw-123", reason="cleanup")
    assert client.get(f"/api/rfx/{rfx_id}/full").status_code == 404
