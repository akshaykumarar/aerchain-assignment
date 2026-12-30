"""Comprehensive tests verifying all 5 user-reported fixes:
1. Lock-out applies ONLY to Setup & Questionnaire; post-questionnaire ALL stages are unlocked.
2. Compare returns ONLY responded vendors in `vendors`, listing non-responders in `awaiting_vendors`.
3. New vendor cross-check & approval queue (`pending_vendor_approvals`) prevents blind inserts into `vendors`.
4. Org-wide default FX rates (`USD=95 INR`, `EUR=100 INR`) auto-apply to newly created RFx events.
5. Flexible line-item dimensions & UOM (e.g., twine in kg with thickness mm only, tape/film in roll, boxes with L×W×H).
"""

from __future__ import annotations

import random
import sys
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.main import app
from backend.app.models.random_rfx import DraftLineItem, RandomRfxCommitRequest
from backend.app.services.random_rfx_service import commit_generated_rfx, sanitize_and_price_draft_lines
from backend.app.services.rfx_lifecycle_service import create_rfx


@pytest.fixture()
def isolated_schema(monkeypatch):
    settings = get_settings()
    orig_schema = settings.db_schema
    temp_schema = f"test_five_fixes_{uuid4().hex[:8]}"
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


def test_org_fx_defaults_post_q_access_responded_split_and_vendor_approvals(isolated_schema: str) -> None:
    client = TestClient(app)

    # 4. Org defaults USD=95, EUR=100 apply automatically to new RFx
    org = client.get("/api/org").json()["profile"]
    assert Decimal(str(org["default_fx_usd_inr"])) == Decimal("95")
    assert Decimal(str(org["default_fx_eur_inr"])) == Decimal("100")

    rfx, _ = create_rfx(title="Five Fixes RFx", seed_default_questionnaire=True)
    rfx_id = UUID(rfx["id"])
    assert Decimal(str(rfx["fx_rate_usd_inr"])) == Decimal("95")
    assert Decimal(str(rfx["fx_rate_eur_inr"])) == Decimal("100")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rfx_line_items (rfx_id, line_number, item_code, description, item_kind, ply, thickness_mm, dimension_spec, annual_qty, uom)
                VALUES (%s, 1, 'TW-001', 'PP Packing Twine 2mm', 'twine_or_strap', NULL, 2, '2 mm PP twine', 5000, 'kg')
                """,
                (rfx_id,),
            )
            cur.execute(
                """
                INSERT INTO vendors (vendor_code, name, city, state, email, gstin)
                VALUES
                  ('V1', 'Known Packaging LLP', 'Pune', 'Maharashtra', 'sales@known.example.com', '27AABCK1234F1Z5'),
                  ('V2', 'Silent Supplier Pvt Ltd', 'Chennai', 'Tamil Nadu', 'info@silent.example.com', '33AABCS5678G1Z9')
                RETURNING id, vendor_code
                """
            )
            vrows = cur.fetchall()
            v1_id = vrows[0]["id"]
            v2_id = vrows[1]["id"]
            cur.execute(
                "INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status) VALUES (%s, %s, 'pending'), (%s, %s, 'pending')",
                (rfx_id, v1_id, rfx_id, v2_id),
            )

    # Approve Setup + lock questionnaire (without any vendor responses yet)
    assert client.post(f"/api/rfx/{rfx_id}/approve", json={"change_note": "ok"}).status_code == 200
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE rfx SET questionnaire_locked_at = NOW(), questionnaire_locked_by = 'buyer' WHERE id = %s", (rfx_id,))

    # 1. Post-questionnaire ALL downstream stages (Suppliers, Compare, Resolve, Award) are unlocked!
    comp = client.get(f"/api/rfx/{rfx_id}/comparison").json()
    st = comp["stage_status"]
    assert st["questionnaire_locked"] is True
    assert st["suppliers_unlocked"] is True
    assert st["compare_unlocked"] is True
    assert st["resolve_unlocked"] is True
    assert st["award_unlocked"] is True

    # 2. NO vendors have responded yet -> `vendors` MUST be empty, both in `awaiting_vendors`!
    assert len(comp["vendors"]) == 0
    assert len(comp["awaiting_vendors"]) == 2
    assert comp["kpis"]["best_qualified_split_base_inr"] is None

    # 5. Nullable ply/length renders cleanly in comparison line payload
    assert comp["lines"][0]["ply"] is None
    assert comp["lines"][0]["size_label"] == "2 mm PP twine"
    assert comp["lines"][0]["uom"] == "kg"

    # 3. New vendor response cross-check & approval queue
    # High-risk duplicate GSTIN match
    dup_resp = client.post(
        f"/api/rfx/{rfx_id}/pending-vendors/submit",
        data={
            "vendor_name": "Known Pack Co",
            "vendor_email": "alt@known.example.com",
            "vendor_gstin": "27AABCK1234F1Z5",
        },
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["cross_check"]["risk_level"] == "high"

    # Clear brand-new vendor -> NOT inserted into `vendors` yet!
    new_resp = client.post(
        f"/api/rfx/{rfx_id}/pending-vendors/submit",
        data={
            "vendor_name": "Kaveri Twine Mills",
            "vendor_email": "quotes@kaveritwine.example.com",
            "vendor_gstin": "29AABCK9999H1Z2",
            "vendor_city": "Mysuru",
            "vendor_state": "Karnataka",
        },
    )
    assert new_resp.status_code == 201
    appr_id = new_resp.json()["id"]
    assert new_resp.json()["cross_check"]["risk_level"] == "clear"

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM vendors")
            assert int(cur.fetchone()["cnt"]) == 2  # still ONLY V1 & V2!

    # Approve brand-new vendor -> inserted into `vendors`, linked to RFx as `received`, shows up in responded!
    dec = client.post(
        f"/api/rfx/{rfx_id}/pending-vendors/{appr_id}/decide",
        json={"decision": "approve_new", "review_note": "Verified GSTIN", "run_extraction": False},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved_new"

    comp_after = client.get(f"/api/rfx/{rfx_id}/comparison").json()
    assert len(comp_after["vendors"]) == 1
    assert comp_after["vendors"][0]["name"] == "Kaveri Twine Mills"
    assert len(comp_after["awaiting_vendors"]) == 2  # V1 & V2 still awaiting


def test_random_rfx_supports_flexible_twine_tape_and_boxes(isolated_schema: str) -> None:
    draft_lines = [
        DraftLineItem(
            item_code_suffix="BOX1",
            description="5-Ply Master Carton",
            product_context="Shipping box",
            item_kind="corrugated_box",
            uom="piece",
            ply=5,
            length_mm=400,
            width_mm=300,
            height_mm=250,
            flute_type="BC",
            liner_gsms=[180, 140, 180],
            flute_gsms=[120, 120],
            has_nominal_weight=True,
            relative_volume_weight="high",
        ),
        DraftLineItem(
            item_code_suffix="TWN1",
            description="PP Packing Twine 2mm",
            product_context="Bundle tying",
            item_kind="twine_or_strap",
            uom="kg",
            thickness_mm=2,
            dimension_spec="2 mm PP twine",
            relative_volume_weight="medium",
        ),
        DraftLineItem(
            item_code_suffix="TAPE1",
            description="BOPP Brown Packing Tape",
            product_context="Carton sealing",
            item_kind="film_or_tape",
            uom="roll",
            dimension_spec="48 mm × 65 m, 42 µm",
            relative_volume_weight="low",
        ),
    ]
    preview_lines, total_spend, mix, _ = sanitize_and_price_draft_lines(
        draft_lines,
        target_count=3,
        code_prefix="FLX",
        spend_band="small_25l_1cr",
        rng=random.Random(7),
    )
    assert mix["5"] == 1
    assert mix["other"] == 2
    assert preview_lines[1].ply is None
    assert preview_lines[1].length_mm is None
    assert preview_lines[1].uom == "kg"
    assert preview_lines[1].thickness_mm == "2"
    assert preview_lines[2].uom == "roll"
    assert preview_lines[2].dimension_spec == "48 mm × 65 m, 42 µm"
    assert total_spend > 0

    req = RandomRfxCommitRequest(
        title="Mixed Packaging RFx",
        lines=[
            {
                "item_code": l.item_code,
                "description": l.description,
                "item_kind": l.item_kind,
                "ply": l.ply,
                "length_mm": l.length_mm,
                "width_mm": l.width_mm,
                "height_mm": l.height_mm,
                "thickness_mm": l.thickness_mm,
                "dimension_spec": l.dimension_spec,
                "flute_type": l.flute_type,
                "liner_gsms": l.liner_gsms,
                "flute_gsms": l.flute_gsms,
                "flute_codes": l.flute_codes,
                "print_spec": l.print_spec,
                "is_printed": l.is_printed,
                "is_die_cut": l.is_die_cut,
                "has_nominal_weight": l.item_kind == "corrugated_box" and l.nominal_weight_kg is not None,
                "nominal_weight_kg": l.nominal_weight_kg,
                "annual_qty": l.annual_qty,
                "uom": l.uom,
                "notes": l.notes,
            }
            for l in preview_lines
        ],
    )
    created, replay = commit_generated_rfx(req, idempotency_key=f"flx-{uuid4().hex}")
    assert replay is False
    assert created["line_count"] == 3
    # By default, RFx creation does NOT attach last-year vendor-analysis reference data
    assert created["benchmark_document_version_id"] is None
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM historical_prices WHERE rfx_id = %s", (UUID(created["id"]),))
            assert int(cur.fetchone()["cnt"]) == 0
    client = TestClient(app)
    tpl = client.get(f"/api/rfx/{created['id']}/template.xlsx")
    assert tpl.status_code == 200
    assert client.get(f"/api/rfx/{created['id']}/comparison").status_code == 200
