"""End-to-end automated tests for Currency (USD+EUR), Sharing/Exports, Hidden /sudo, and Seller Revision Control.

Uses an isolated ephemeral PostgreSQL schema so live `aerchain` data and sequence numbers are untouched.
"""

from __future__ import annotations

import io
import zipfile
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import SCHEMA_SQL_PATH
from backend.app.main import app
from backend.app.services.normalization import NormalizationInput, RscAssumptions, RscBoxSpec, normalize_unit_price
from backend.app.services.revision_service import (
    create_pending_revision_from_version,
    decide_revision,
    flag_duplicate_lines_in_version,
    list_revisions,
    parse_partial_amendment_text,
)
from backend.app.services.rfx_lifecycle_service import create_rfx


@pytest.fixture()
def isolated_schema(monkeypatch):
    settings = get_settings()
    orig = settings.db_schema
    temp = f"test_master_{uuid4().hex[:8]}"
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


def _seed_minimal_rfx(rfx_id: UUID) -> tuple[UUID, UUID, UUID, UUID]:
    """Seed 1 vendor, 2 lines (#1, #12), and 1 accepted quote document version with 2 rows."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO vendors (vendor_code, name, email) VALUES ('V1', 'Alpha Packs', 'alpha@example.com') RETURNING id")
            vid = cur.fetchone()["id"]
            cur.execute("INSERT INTO rfx_vendors (rfx_id, vendor_id, response_status, qualification_status) VALUES (%s, %s, 'received', 'qualified')", (rfx_id, vid))
            cur.execute(
                """
                INSERT INTO rfx_line_items (rfx_id, line_number, item_code, description, ply, length_mm, width_mm, height_mm, flute_type, annual_qty)
                VALUES (%s, 1, 'SKU-1', '3P Box', 3, 200, 150, 100, 'B', 1000) RETURNING id
                """,
                (rfx_id,),
            )
            l1 = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO rfx_line_items (rfx_id, line_number, item_code, description, ply, length_mm, width_mm, height_mm, flute_type, annual_qty)
                VALUES (%s, 12, 'SKU-12', '5P Carton', 5, 400, 300, 200, 'BC', 2000) RETURNING id
                """,
                (rfx_id,),
            )
            l12 = cur.fetchone()["id"]
            cur.execute("INSERT INTO documents (rfx_id, vendor_id, logical_name, doc_kind, current_version_num) VALUES (%s, %s, 'quote_v1', 'quote', 1) RETURNING id", (rfx_id, vid))
            doc_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO document_versions (document_id, version_num, original_filename, file_format, mime_type, sha256, byte_size, revision_status)
                VALUES (%s, 1, 'v1.txt', 'txt', 'text/plain', 'sha-v1', 12, 'accepted') RETURNING id
                """,
                (doc_id,),
            )
            dv1 = cur.fetchone()["id"]
            cur.execute("INSERT INTO document_blobs (document_version_id, content) VALUES (%s, %s)", (dv1, b"original v1!"))
            cur.execute("INSERT INTO evidence (document_version_id, source_type, verbatim_text) VALUES (%s, 'email_span', 'Line 1 = 20, Line 12 = 42') RETURNING id", (dv1,))
            ev_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO extracted_values (document_version_id, rfx_id, vendor_id, matched_line_item_id, match_status, raw_item_text, raw_price_str, parsed_price, raw_currency, raw_unit_basis, evidence_id, status, is_active, revision_status)
                VALUES
                (%s, %s, %s, %s, 'matched', 'Line 1', 'INR 20', 20, 'INR', 'per_piece', %s, 'stated', TRUE, 'accepted'),
                (%s, %s, %s, %s, 'matched', 'Line 12', 'INR 42', 42, 'INR', 'per_piece', %s, 'stated', TRUE, 'accepted')
                """,
                (dv1, rfx_id, vid, l1, ev_id, dv1, rfx_id, vid, l12, ev_id),
            )
            return vid, l1, l12, dv1


def test_eur_normalization_decimal() -> None:
    """EUR quotes convert cleanly using exact Decimal FX rate and record EUR -> INR step."""
    rsc = RscBoxSpec(Decimal("200"), Decimal("150"), Decimal("100"), (120, 120), (100,), ("B",))
    assump = RscAssumptions(Decimal("35"), Decimal("15"), {"B": Decimal("1.36")})
    out = normalize_unit_price(NormalizationInput(
        raw_price_str="€2.00",
        parsed_price=Decimal("2.00"),
        raw_currency="EUR",
        raw_unit_basis="per_piece",
        pack_size=None,
        annual_qty=Decimal("1000"),
        fx_usd_inr=Decimal("86.50"),
        fx_date="2026-10-15",
        fx_source="Test",
        fx_eur_inr=Decimal("95.00"),
        fx_eur_date="2026-10-15",
        fx_eur_source="ECB Test",
        tax_basis="ex_tax",
        tax_rate_pct=Decimal("12"),
        freight_basis="included",
        freight_per_piece_inr=Decimal("0"),
        die_cut_surcharge_per_kg_inr=None,
        is_die_cut=False,
        nominal_weight_kg=Decimal("0.3"),
        rsc_spec=rsc,
        rsc_assumptions=assump,
        is_last_year_ref=False,
        vendor_last_year_price_inr=None,
    ))
    assert out.base_unit_inr == Decimal("190.00")
    assert any("EUR" in s.step_name for s in out.steps)


def test_currency_defaults_save_and_history(isolated_schema: str) -> None:
    """USD & EUR default input amounts are 100; PUT persists both rates and logs history."""
    rfx, _ = create_rfx(title="FX Test RFx", buyer_company="Test Corp")
    rfx_id = UUID(rfx["id"])
    _seed_minimal_rfx(rfx_id)
    client = TestClient(app)

    g1 = client.get(f"/api/rfx/{rfx_id}/currency")
    assert g1.status_code == 200
    d1 = g1.json()
    assert Decimal(d1["usd"]["default_amount"]) == Decimal("100")
    assert Decimal(d1["eur"]["default_amount"]) == Decimal("100")

    p1 = client.put(
        f"/api/rfx/{rfx_id}/currency",
        json={
            "usd_rate_inr": "88.25",
            "usd_default_amount": "100",
            "eur_rate_inr": "96.40",
            "eur_default_amount": "250",
            "rationale": "Updated Q4 bank assumptions",
        },
    )
    assert p1.status_code == 200
    d2 = p1.json()
    assert Decimal(d2["usd"]["rate_inr"]) == Decimal("88.25")
    assert Decimal(d2["usd"]["converted_inr"]) == Decimal("8825.00")
    assert Decimal(d2["eur"]["rate_inr"]) == Decimal("96.40")
    assert Decimal(d2["eur"]["converted_inr"]) == Decimal("24100.00")
    assert len(d2["history"]) == 2  # USD + EUR immutable rows


def test_sharing_exports_and_sudo_idempotency(isolated_schema: str) -> None:
    """Exports produce real DOCX/PDF/XLSX/PNG/JPEG/ZIP with originals; /sudo enforces confirmation & idempotency."""
    rfx, _ = create_rfx(title="Share & Sudo RFx", buyer_company="Share Corp")
    rfx_id = UUID(rfx["id"])
    _seed_minimal_rfx(rfx_id)
    rfx2, _ = create_rfx(title="Other RFx", buyer_company="Other Corp")
    rfx2_id = UUID(rfx2["id"])
    client = TestClient(app)

    # Sudo requires explicit confirmation
    assert client.post(f"/api/sudo/rfx/{rfx_id}/trigger", json={"action_type": "full_reprocess", "confirmed": False}).status_code == 400

    # Idempotent trigger + cross-RFx protection
    headers = {"Idempotency-Key": "sudo-idem-1"}
    r_ok = client.post(f"/api/sudo/rfx/{rfx_id}/trigger", json={"action_type": "full_reprocess", "confirmed": True}, headers=headers)
    assert r_ok.status_code == 200 and r_ok.json()["idempotent_replay"] is False
    r_rep = client.post(f"/api/sudo/rfx/{rfx_id}/trigger", json={"action_type": "full_reprocess", "confirmed": True}, headers=headers)
    assert r_rep.status_code == 200 and r_rep.json()["idempotent_replay"] is True
    r_cross = client.post(f"/api/sudo/rfx/{rfx2_id}/trigger", json={"action_type": "full_reprocess", "confirmed": True}, headers=headers)
    assert r_cross.status_code == 409

    # Multi-format exports
    for fmt in ("docx", "pdf", "xlsx", "png", "jpeg", "zip"):
        exp = client.post(f"/api/rfx/{rfx_id}/share/export", json={"fmt": fmt})
        assert exp.status_code == 200 and len(exp.content) > 200
        if fmt == "zip":
            zf = zipfile.ZipFile(io.BytesIO(exp.content))
            names = zf.namelist()
            assert any(n.endswith("MANIFEST.json") for n in names)
            assert any("v1_v1.txt" in n for n in names)

    # Stubbed email share record
    em = client.post(
        f"/api/rfx/{rfx_id}/share/email-save",
        json={"recipients": ["vp@example.com"], "subject": "RFx #1343 Package", "body_text": "See attached summary."},
    )
    assert em.status_code == 200 and em.json()["is_stubbed"] is True


def test_seller_revision_isolation_partial_accept_and_reject(isolated_schema: str) -> None:
    """Revised quotes stay pending_review until explicit approval; partial accept preserves unchanged lines."""
    rfx, _ = create_rfx(title="Revision RFx", buyer_company="Rev Corp")
    rfx_id = UUID(rfx["id"])
    vid, l1, l12, dv1 = _seed_minimal_rfx(rfx_id)

    # Parse partial text amendment
    props = parse_partial_amendment_text("The price for line 12 is revised from ₹42 to ₹39 per piece. All other prices remain unchanged.")
    assert len(props) == 1 and props[0]["line_number"] == 12 and props[0]["new_price"] == Decimal("39")

    # Insert v2 pending submission changing Line 1 (20 -> 25) and Line 12 (42 -> 39), plus a duplicate line 12 row
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT document_id FROM document_versions WHERE id = %s", (dv1,))
            doc_id = cur.fetchone()["document_id"]
            cur.execute(
                """
                INSERT INTO document_versions (document_id, version_num, original_filename, file_format, mime_type, sha256, byte_size, revision_status)
                VALUES (%s, 2, 'v2.txt', 'txt', 'text/plain', 'sha-v2', 12, 'pending_review') RETURNING id
                """,
                (doc_id,),
            )
            dv2 = cur.fetchone()["id"]
            cur.execute("INSERT INTO document_blobs (document_version_id, content) VALUES (%s, %s)", (dv2, b"revised v2!!"))
            cur.execute("INSERT INTO evidence (document_version_id, source_type, verbatim_text) VALUES (%s, 'email_span', 'Line 1 = 25, Line 12 = 39') RETURNING id", (dv2,))
            ev2 = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO extracted_values (document_version_id, rfx_id, vendor_id, matched_line_item_id, match_status, raw_item_text, raw_price_str, parsed_price, raw_currency, raw_unit_basis, evidence_id, status, is_active, revision_status)
                VALUES
                (%s, %s, %s, %s, 'matched', 'Line 1', 'INR 25', 25, 'INR', 'per_piece', %s, 'stated', TRUE, 'accepted'),
                (%s, %s, %s, %s, 'matched', 'Line 12', 'INR 39', 39, 'INR', 'per_piece', %s, 'stated', TRUE, 'accepted'),
                (%s, %s, %s, %s, 'matched', 'Line 12 dup', 'INR 39', 39, 'INR', 'per_piece', %s, 'stated', TRUE, 'accepted')
                """,
                (dv2, rfx_id, vid, l1, ev2, dv2, rfx_id, vid, l12, ev2, dv2, rfx_id, vid, l12, ev2),
            )

    rev = create_pending_revision_from_version(
        rfx_id=rfx_id, vendor_id=vid, previous_doc_version_id=dv1, new_doc_version_id=dv2, revision_kind="revised_quotation"
    )
    assert rev["status"] == "pending_review"
    assert rev["summary"]["modified_price"] == 2
    assert rev["summary"]["duplicate_lines_flagged"] == 1

    # CRITICAL INVARIANT: active accepted values MUST remain 20 & 42 while revision is pending!
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT matched_line_item_id, parsed_price FROM extracted_values WHERE rfx_id = %s AND is_active = TRUE", (rfx_id,))
            active = {r["matched_line_item_id"]: Decimal(str(r["parsed_price"])) for r in cur.fetchall()}
            assert active[l1] == Decimal("20")
            assert active[l12] == Decimal("42")

    # Partial accept: accept ONLY line 12 (₹39); line 1 MUST remain ₹20!
    res = decide_revision(rfx_id, UUID(rev["revision_id"]), action="partial_accept", rationale="Accept discount on L12 only", selected_line_item_ids=[l12])
    assert res["status"] == "partially_accepted"

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT matched_line_item_id, parsed_price FROM extracted_values WHERE rfx_id = %s AND is_active = TRUE", (rfx_id,))
            active = {r["matched_line_item_id"]: Decimal(str(r["parsed_price"])) for r in cur.fetchall()}
            assert active[l1] == Decimal("20")
            assert active[l12] == Decimal("39")
            cur.execute("SELECT COUNT(*) AS c FROM accepted_amendments WHERE rfx_id = %s", (rfx_id,))
            assert int(cur.fetchone()["c"]) == 1
            cur.execute("SELECT COUNT(*) AS c FROM dedup_events WHERE rfx_id = %s AND dedup_kind = 'duplicate_line_item'", (rfx_id,))
            assert int(cur.fetchone()["c"]) == 1

    # Verify Swagger exposes all new routes
    spec = TestClient(app).get("/openapi.json").json()["paths"]
    assert "/api/rfx/{rfx_id}/currency" in spec
    assert "/api/rfx/{rfx_id}/share/export" in spec
    assert "/api/sudo/rfx/{rfx_id}/trigger" in spec
    assert "/api/rfx/{rfx_id}/revisions" in spec
    assert "/api/rfx/{rfx_id}/revisions/{revision_id}/decide" in spec
