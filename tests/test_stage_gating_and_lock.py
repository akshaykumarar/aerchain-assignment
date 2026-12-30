"""Tests for status-gated RFx stages, durable questionnaire lock, and auto Outbox invites."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch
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
from backend.app.services.comms_service import InviteEmailDraft
from backend.app.services.rfx_lifecycle_service import create_rfx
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


@pytest.fixture()
def isolated_schema(monkeypatch):
    settings = get_settings()
    orig_schema = settings.db_schema
    temp_schema = f"test_stage_lock_{uuid4().hex[:8]}"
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


def test_stage_gating_lock_enforced_and_outbox_auto_generated(isolated_schema: str) -> None:
    client = TestClient(app)
    rfx, _ = create_rfx(
        title="Stage Gating Test RFx",
        buyer_company="Test Org Pvt Ltd",
        buyer_email="buyer@test.example.com",
        delivery_location="Bangalore Plant",
        incoterm_freight_basis="FOR Destination",
        tax_treatment="Ex-GST 12%",
        payment_terms="Net 30",
        seed_default_questionnaire=True,
    )
    rfx_id = UUID(rfx["id"])

    # Insert 1 active RFx line item and 1 org-wide vendor
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rfx_line_items (
                    rfx_id, line_number, item_code, description, ply,
                    length_mm, width_mm, height_mm, flute_type, gsm_label,
                    annual_qty, uom
                )
                VALUES (%s, 1, 'TST-5P-001', 'Test Shipper Carton', 5, 400, 300, 250, 'BC', '180/120/150/120/180', 10000, 'piece')
                """,
                (rfx_id,),
            )
            cur.execute(
                """
                INSERT INTO vendors (vendor_code, name, city, state, contact_name, email)
                VALUES ('SUP1', 'Alpha Carton Works', 'Bengaluru', 'Karnataka', 'Meera Rao', 'meera@alpha.example.com')
                RETURNING id
                """
            )
            vendor_id = cur.fetchone()["id"]

    # 1. Before Setup approval -> Questionnaire & Suppliers are locked in stage_status
    c0 = client.get(f"/api/rfx/{rfx_id}/comparison").json()
    assert c0["stage_status"]["setup_done"] is False
    assert c0["stage_status"]["questionnaire_unlocked"] is False
    assert c0["stage_status"]["questionnaire_locked"] is False
    assert c0["stage_status"]["suppliers_unlocked"] is False

    # 2. Approve Setup -> Questionnaire unlocked, Suppliers still locked
    ap = client.post(f"/api/rfx/{rfx_id}/approve", json={"change_note": "Setup done"})
    assert ap.status_code == 200
    c1 = client.get(f"/api/rfx/{rfx_id}/comparison").json()
    assert c1["stage_status"]["setup_done"] is True
    assert c1["stage_status"]["questionnaire_unlocked"] is True
    assert c1["stage_status"]["suppliers_unlocked"] is False

    # 3. Questionnaire mutations succeed while unlocked
    add_r = client.post(
        f"/api/rfx/{rfx_id}/questions",
        json={"category": "Testing", "question_text": "Can you share drop test report?", "is_mandatory": True},
    )
    assert add_r.status_code == 201
    qid = add_r.json()["id"]
    assert client.patch(f"/api/rfx/{rfx_id}/questions/{qid}", json={"is_mandatory": False}).status_code == 200

    # 4. Link vendor & lock via lock-and-invite / vendors/invite -> auto-generates Outbox email
    fake_email_res = StructuredCallResult(
        parsed=InviteEmailDraft(
            subject="Invitation to Quote — Stage Gating Test RFx",
            body_text="Please quote in any format for our 1 packaging line item.",
        ),
        model_id="gpt-6.2-sol",
        latency_ms=300,
        status="succeeded",
        raw_output={},
        token_usage={},
    )
    with patch("backend.app.services.comms_service.resolve_models", return_value=_fake_models()):
        with patch("backend.app.services.comms_service.call_structured", return_value=fake_email_res):
            inv = client.post(
                f"/api/rfx/{rfx_id}/vendors/invite",
                json={"vendor_ids": [str(vendor_id)]},
            )
    assert inv.status_code == 200
    inv_body = inv.json()
    assert inv_body["locked"] is True
    assert inv_body["linked_count"] == 1
    assert inv_body["emails_created_count"] == 1

    # Re-calling lock-and-invite is idempotent (zero duplicate Outbox emails!)
    with patch("backend.app.services.comms_service.resolve_models", return_value=_fake_models()):
        with patch("backend.app.services.comms_service.call_structured", return_value=fake_email_res):
            lock_again = client.post(f"/api/rfx/{rfx_id}/questionnaire/lock-and-invite")
    assert lock_again.status_code == 200
    assert lock_again.json()["already_locked"] is True
    assert lock_again.json()["emails_created_count"] == 0

    # 5. Returning to RFx shows questionnaire locked & read-only across BOTH /full and /comparison
    c2 = client.get(f"/api/rfx/{rfx_id}/comparison").json()
    assert c2["stage_status"]["questionnaire_locked"] is True
    assert c2["stage_status"]["suppliers_unlocked"] is True
    assert c2["rfx"]["questionnaire_locked_at"] is not None

    full = client.get(f"/api/rfx/{rfx_id}/full").json()
    assert full["rfx"]["questionnaire_locked_at"] is not None

    # 6. ALL questionnaire mutation endpoints MUST return 409 Conflict now
    assert client.post(f"/api/rfx/{rfx_id}/questions", json={"category": "X", "question_text": "Blocked?"}).status_code == 409
    assert client.patch(f"/api/rfx/{rfx_id}/questions/{qid}", json={"is_mandatory": True}).status_code == 409
    assert client.delete(f"/api/rfx/{rfx_id}/questions/{qid}").status_code == 409
    assert client.post(f"/api/rfx/{rfx_id}/questions/reorder", json={"ordered_question_ids": [qid]}).status_code == 409
    assert client.post(f"/api/rfx/{rfx_id}/questions/reset-defaults").status_code == 409

    # 7. Outbox has generated invite email; Inbox is empty until inbound API call arrives
    outbox = client.get(f"/api/rfx/{rfx_id}/emails?direction=outbound").json()
    inbox = client.get(f"/api/rfx/{rfx_id}/emails?direction=inbound").json()
    assert len(outbox) == 1
    assert outbox[0]["is_stubbed"] is True
    assert outbox[0]["status"] == "sent_stub"
    assert len(inbox) == 0
