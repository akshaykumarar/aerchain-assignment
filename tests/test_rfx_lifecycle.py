"""Comprehensive tests for Dual RFx Identification & Application-Wide Soft Deletion.

Runs against an isolated ephemeral PostgreSQL schema so the live `aerchain` dataset and
`rfx_number_seq` are never polluted or shifted.
"""

from __future__ import annotations

import concurrent.futures
import os
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.main import app
from backend.app.services.rfx_lifecycle_service import (
    create_rfx,
    list_active_rfx,
    list_audit_events,
    list_deleted_rfx,
    restore_rfx,
    soft_delete_rfx,
)


@pytest.fixture()
def isolated_schema(monkeypatch):
    """Create a fresh schema applying schema.sql, point Settings.db_schema at it, and clean up."""
    settings = get_settings()
    orig_schema = settings.db_schema
    temp_schema = f"test_rfx_life_{uuid4().hex[:8]}"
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


def test_dual_id_starts_at_1343_and_is_uuid_pk(isolated_schema: str) -> None:
    """First RFx starts at 1343, subsequent are 1344/1345, and internal PK/FKs are UUID."""
    r1, replay1 = create_rfx(title="Corrugated Packaging A", buyer_company="Acme Foods")
    r2, replay2 = create_rfx(title="Corrugated Packaging B", buyer_company="Acme Foods")
    assert replay1 is False and replay2 is False
    assert r1["rfx_number"] == 1343
    assert r1["display_ref"] == "RFx #1343"
    assert r2["rfx_number"] == 1344
    assert r2["display_ref"] == "RFx #1344"

    # Both IDs are valid UUIDs and distinct
    u1 = UUID(r1["id"])
    u2 = UUID(r2["id"])
    assert u1 != u2

    # Confirm PostgreSQL FK relationships use UUID and ON DELETE RESTRICT (zero CASCADE/SET NULL)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS bad
                FROM pg_constraint pc
                JOIN pg_namespace ns ON ns.oid = pc.connamespace
                WHERE ns.nspname = current_schema()
                  AND pc.contype = 'f'
                  AND pc.confdeltype IN ('c', 'n')
                """
            )
            assert int(cur.fetchone()["bad"]) == 0


def test_idempotent_creation_prevents_duplicates(isolated_schema: str) -> None:
    """Retrying creation with the same Idempotency-Key returns the same RFx without a second row."""
    client = TestClient(app)
    headers = {"Idempotency-Key": f"idem-{uuid4().hex}"}
    payload = {"title": "Idempotent RFx", "buyer_company": "Test Co"}

    res1 = client.post("/api/rfx", json=payload, headers=headers)
    res2 = client.post("/api/rfx", json=payload, headers=headers)
    assert res1.status_code == 201
    assert res2.status_code == 200
    assert res2.headers.get("X-Idempotent-Replay") == "true"

    d1 = res1.json()
    d2 = res2.json()
    assert d1["id"] == d2["id"]
    assert d1["rfx_number"] == d2["rfx_number"] == 1343
    assert len(list_active_rfx()) == 1


def test_concurrent_rfx_creation_unique_numbers(isolated_schema: str) -> None:
    """Parallel RFx creations claim distinct sequence-backed RFx numbers with zero collisions."""
    def _make(i: int) -> dict:
        rec, _ = create_rfx(title=f"Concurrent RFx {i}", buyer_company="Parallel Corp")
        return rec

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_make, range(8)))

    numbers = [r["rfx_number"] for r in results]
    ids = [r["id"] for r in results]
    assert len(set(numbers)) == 8
    assert len(set(ids)) == 8
    assert min(numbers) == 1343
    assert max(numbers) == 1350


def test_soft_delete_password_isolation_and_selective_restore(isolated_schema: str) -> None:
    """Password check, no physical delete, DB RESTRICT, view isolation, no ID reuse, selective restore."""
    rfx, _ = create_rfx(title="Full Lifecycle RFx", buyer_company="Sahyadri Foods")
    rfx_id = UUID(rfx["id"])
    rfx_num = rfx["rfx_number"]
    assert rfx_num == 1343

    # Seed a vendor, line 1 (active), line 2 (independently soft-deleted BEFORE parent delete),
    # a document + version + BYTEA blob, and an immutable decision row.
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO vendors (vendor_code, name) VALUES ('V1', 'Test Vendor') RETURNING id"
            )
            vendor_id = cur.fetchone()["id"]
            cur.execute(
                "INSERT INTO rfx_vendors (rfx_id, vendor_id) VALUES (%s, %s)",
                (rfx_id, vendor_id),
            )
            cur.execute(
                """
                INSERT INTO rfx_line_items (rfx_id, line_number, item_code, description, ply, length_mm, width_mm, height_mm, flute_type, annual_qty)
                VALUES (%s, 1, 'SKU-1', 'Active Line', 3, 100, 100, 100, 'B', 1000)
                RETURNING id
                """,
                (rfx_id,),
            )
            line1_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO rfx_line_items (rfx_id, line_number, item_code, description, ply, length_mm, width_mm, height_mm, flute_type, annual_qty, deleted_at)
                VALUES (%s, 2, 'SKU-2', 'Previously Deleted Line', 3, 100, 100, 100, 'B', 500, NOW())
                RETURNING id
                """,
                (rfx_id,),
            )
            line2_id = cur.fetchone()["id"]
            cur.execute(
                "INSERT INTO documents (rfx_id, vendor_id, logical_name, doc_kind, current_version_num) VALUES (%s, %s, 'q1', 'quote', 1) RETURNING id",
                (rfx_id, vendor_id),
            )
            doc_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO document_versions (document_id, version_num, original_filename, file_format, mime_type, sha256, byte_size)
                VALUES (%s, 1, 'quote.txt', 'txt', 'text/plain', 'abc123', 11)
                RETURNING id
                """,
                (doc_id,),
            )
            dv_id = cur.fetchone()["id"]
            cur.execute(
                "INSERT INTO document_blobs (document_version_id, content) VALUES (%s, %s)",
                (dv_id, b"hello world"),
            )
            cur.execute(
                """
                INSERT INTO decisions (rfx_id, action_type, target_table, target_id, new_value_jsonb, rationale)
                VALUES (%s, 'approve_rfx', 'rfx', %s, '{}'::jsonb, 'Initial approval')
                RETURNING id
                """,
                (rfx_id, str(rfx_id)),
            )
            decision_id = cur.fetchone()["id"]

    # Database-level ON DELETE RESTRICT must block physical deletion of parent RFx
    with pytest.raises(psycopg.errors.RestrictViolation):
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM rfx WHERE id = %s", (rfx_id,))

    client = TestClient(app)

    # Wrong password rejected (403) and logged without storing the password
    bad_del = client.post(f"/api/rfx/{rfx_id}/delete", json={"password": "wrong-password-123", "reason": "test"})
    assert bad_del.status_code == 403
    events = list_audit_events(rfx_id)
    assert any(e["event_type"] == "delete_password_failed" for e in events)
    assert "wrong-password-123" not in str(events)

    # Correct password from RFX_DELETE_PASSWORD soft-deletes cleanly
    configured_pw = get_settings().rfx_delete_password.get_secret_value()
    good_del = client.delete(f"/api/rfx/{rfx_id}", json={"password": configured_pw, "reason": "Cleanup test"}) if False else client.request(
        "DELETE", f"/api/rfx/{rfx_id}", json={"password": configured_pw, "reason": "Cleanup test"}
    )
    assert good_del.status_code == 200
    assert good_del.json()["display_ref"] == "RFx #1343"

    # Excluded from active list, workspace endpoints, document download, and analytical views; shown in deleted list
    assert len(list_active_rfx()) == 0
    deleted = list_deleted_rfx()
    assert len(deleted) == 1 and deleted[0]["id"] == str(rfx_id) and deleted[0]["rfx_number"] == 1343
    assert client.get(f"/api/rfx/{rfx_id}").status_code == 404
    assert client.get(f"/api/rfx/{rfx_id}/comparison").status_code == 404
    assert client.get(f"/api/rfx/{rfx_id}/issues").status_code == 404
    assert client.get(f"/api/rfx/{rfx_id}/decisions").status_code == 404
    assert client.get(f"/api/documents/{dv_id}/blob").status_code == 404

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM v_comparison_grid WHERE rfx_id = %s", (rfx_id,))
            assert int(cur.fetchone()["c"]) == 0
            cur.execute("SELECT COUNT(*) AS c FROM v_vendor_summary WHERE rfx_id = %s", (rfx_id,))
            assert int(cur.fetchone()["c"]) == 0
            # Physical records, binary blob, shared vendor, and immutable decision are all preserved!
            cur.execute("SELECT content FROM document_blobs WHERE document_version_id = %s", (dv_id,))
            assert bytes(cur.fetchone()["content"]) == b"hello world"
            cur.execute("SELECT id FROM decisions WHERE id = %s", (decision_id,))
            assert cur.fetchone()["id"] == decision_id
            cur.execute("SELECT deleted_at FROM vendors WHERE id = %s", (vendor_id,))
            assert cur.fetchone()["deleted_at"] is None

    # Creating a new RFx after soft delete must NEVER reuse 1343
    nxt, _ = create_rfx(title="Next RFx", buyer_company="Sahyadri Foods")
    assert nxt["rfx_number"] == 1344

    # Double-delete returns 409
    dup_del = client.post(f"/api/rfx/{rfx_id}/delete", json={"password": configured_pw, "reason": "dup"})
    assert dup_del.status_code == 409

    # Restore preserves original UUID, rfx_number 1343, active line 1, blob, decision —
    # and does NOT resurrect independently deleted line 2!
    rest = client.post(f"/api/rfx/{rfx_id}/restore", json={"reason": "Restore for audit"})
    assert rest.status_code == 200
    assert rest.json()["id"] == str(rfx_id)
    assert rest.json()["rfx_number"] == 1343
    assert client.get(f"/api/rfx/{rfx_id}").status_code == 200
    assert client.get(f"/api/documents/{dv_id}/blob").status_code == 200

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT deleted_at FROM rfx_line_items WHERE id = %s", (line1_id,))
            assert cur.fetchone()["deleted_at"] is None
            cur.execute("SELECT deleted_at FROM rfx_line_items WHERE id = %s", (line2_id,))
            assert cur.fetchone()["deleted_at"] is not None


def test_live_schema_and_swagger_contract() -> None:
    """Verify live `aerchain` schema invariants and OpenAPI/Swagger endpoint docs."""
    client = TestClient(app)
    res = client.get("/api/rfx")
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 1
    first = min(items, key=lambda x: x["rfx_number"])
    assert first["rfx_number"] == 1343
    assert first["display_ref"] == "RFx #1343"
    UUID(first["id"])

    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    assert "/api/rfx" in paths and "post" in paths["/api/rfx"] and "get" in paths["/api/rfx"]
    assert "/api/rfx/deleted" in paths and "get" in paths["/api/rfx/deleted"]
    assert "/api/rfx/{rfx_id}" in paths and "delete" in paths["/api/rfx/{rfx_id}"]
    assert "/api/rfx/{rfx_id}/delete" in paths and "post" in paths["/api/rfx/{rfx_id}/delete"]
    assert "/api/rfx/{rfx_id}/restore" in paths and "post" in paths["/api/rfx/{rfx_id}/restore"]
    assert "/api/rfx/{rfx_id}/audit-events" in paths and "get" in paths["/api/rfx/{rfx_id}/audit-events"]
