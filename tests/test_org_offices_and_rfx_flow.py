"""Tests for Org Profile, Delivery Offices, Guided Create RFx & Archive semantics.

Runs inside an isolated ephemeral PostgreSQL schema so live `aerchain` data stays untouched.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.main import app
from backend.app.services.org_service import (
    OfficeInUseError,
    archive_org_office,
    create_org_office,
    get_org_profile_and_offices,
    update_org_office,
)
from backend.app.services.rfx_copilot_service import get_rfx_full, update_rfx_header
from backend.app.services.rfx_lifecycle_service import create_rfx, soft_delete_rfx
from backend.app.services.tco_service import classify_cross_border


@pytest.fixture()
def isolated_schema(monkeypatch):
    settings = get_settings()
    orig = settings.db_schema
    temp = f"test_org_off_{uuid4().hex[:8]}"
    ddl = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{temp}"')
            cur.execute(f'SET search_path TO "{temp}", public')
            cur.execute(ddl)
    monkeypatch.setattr(settings, "db_schema", temp)
    try:
        yield temp
    finally:
        monkeypatch.setattr(settings, "db_schema", orig)
        with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{temp}" CASCADE')


def test_org_profile_and_four_offices_seeded(isolated_schema: str) -> None:
    data = get_org_profile_and_offices()
    assert data["profile"]["legal_name"] == "Sample Company Private Limited"
    cities = {o["city"] for o in data["offices"]}
    assert cities == {"Bangalore", "Mysore", "Mumbai", "Chennai"}
    defaults = [o for o in data["offices"] if o["is_default"]]
    assert len(defaults) == 1 and defaults[0]["city"] == "Bangalore"


def test_create_rfx_with_delivery_office_auto_fills_org_and_questionnaire(isolated_schema: str) -> None:
    data = get_org_profile_and_offices()
    mumbai = next(o for o in data["offices"] if o["city"] == "Mumbai")
    rfx, replay = create_rfx(
        title="Annual Cartons — Mumbai",
        delivery_office_id=UUID(mumbai["id"]),
        seed_default_questionnaire=True,
        idempotency_key=f"office-rfx-{uuid4().hex}",
    )
    assert replay is False
    assert rfx["buyer_company"] == "Sample Company Private Limited"
    assert rfx["buyer_state"] == "Maharashtra"
    assert rfx["delivery_office_id"] == mumbai["id"]

    full = get_rfx_full(UUID(rfx["id"]))
    assert len(full["questions"]) == 10

    # Archiving an office referenced by an active RFx MUST fail with OfficeInUseError
    with pytest.raises(OfficeInUseError):
        archive_org_office(UUID(mumbai["id"]))

    # Switching delivery office from Mumbai (MH) to Chennai (TN) updates state and toll classification
    chennai = next(o for o in data["offices"] if o["city"] == "Chennai")
    update_rfx_header(UUID(rfx["id"]), {"delivery_office_id": chennai["id"]})
    full_after = get_rfx_full(UUID(rfx["id"]))
    assert full_after["rfx"]["buyer_state"] == "Tamil Nadu"
    assert classify_cross_border("Maharashtra", "IN", full_after["rfx"]["buyer_state"], "IN") == "interstate"

    # Now Mumbai can be archived safely
    archived = archive_org_office(UUID(mumbai["id"]))
    assert archived["archived"] is True


def test_org_office_api_and_archived_alias(isolated_schema: str) -> None:
    client = TestClient(app)
    r_org = client.get("/api/org")
    assert r_org.status_code == 200
    assert len(r_org.json()["offices"]) == 4

    r_new = client.post("/api/org/offices", json={
        "office_name": "Hyderabad Depot",
        "city": "Hyderabad",
        "state": "Telangana",
        "country": "IN",
        "is_default": True,
    })
    assert r_new.status_code == 201
    hyd_id = r_new.json()["id"]

    # Confirm single default invariant shifted to Hyderabad
    offices = client.get("/api/org/offices").json()
    assert [o["city"] for o in offices if o["is_default"]] == ["Hyderabad"]

    # Create RFx through API with ONLY title + delivery_office_id (no buyer_company!)
    r_rfx = client.post("/api/rfx", json={
        "title": "Hyderabad Packaging RFx",
        "delivery_office_id": hyd_id,
    })
    assert r_rfx.status_code == 201
    assert r_rfx.json()["buyer_company"] == "Sample Company Private Limited"
    assert r_rfx.json()["buyer_state"] == "Telangana"

    # Archive RFx and confirm both /archived and legacy /deleted return it
    pw = get_settings().rfx_delete_password
    if pw and pw.get_secret_value():
        soft_delete_rfx(UUID(r_rfx.json()["id"]), password=pw.get_secret_value(), reason="archive test")
        assert len(client.get("/api/rfx/archived").json()) == 1
        assert len(client.get("/api/rfx/deleted").json()) == 1
