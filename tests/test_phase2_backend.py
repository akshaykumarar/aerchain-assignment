"""Phase 2 tests: renderers, injection guard, verification, anti-hardcoding, and PostgreSQL integrity."""

from __future__ import annotations

import io
import re
import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn
from backend.app.models.enums import ValueStatus
from backend.app.services.ingest_service import compute_sha256, detect_file_format, get_document_blob, ingest_document
from backend.app.services.injection_guard import scan_for_prompt_injection, wrap_untrusted_text
from backend.app.services.renderers import render_document
from backend.app.services.verification import (
    check_peer_price_band,
    compute_extraction_status,
    parse_price_decimal,
)

GEN_DIR = ROOT / "data" / "generated"


def test_render_xlsx_notes_merged_and_hidden_row() -> None:
    content = (GEN_DIR / "vendor_a" / "sahyadri_packwell_quote.xlsx").read_bytes()
    rendered = render_document(content, "xlsx")
    assert len(rendered.metadata["sheet_names"]) == 2
    assert len(rendered.metadata["hidden_rows"]) == 1
    assert "[HIDDEN_ROW]" in rendered.text_content
    assert len(rendered.metadata["merged_spans"]) >= 4


def test_render_pdf_produces_text_and_images() -> None:
    content = (GEN_DIR / "vendor_b" / "apex_corrugators_quote.pdf").read_bytes()
    rendered = render_document(content, "pdf")
    assert rendered.metadata["page_count"] == 2
    assert len(rendered.images) == 2
    assert "4.5% volume rebate" in rendered.text_content


def test_render_docx_preserves_prose_and_table() -> None:
    content = (GEN_DIR / "vendor_c" / "deccan_boxcraft_quote.docx").read_bytes()
    rendered = render_document(content, "docx")
    assert rendered.metadata["table_count"] == 1
    assert "inclusive of 12% GST" in rendered.text_content
    assert "T1:R1:" in rendered.text_content


def test_render_image_exif_preserves_bytes_and_rotates() -> None:
    # Create synthetic JPEG with EXIF Orientation=6 (90° CW)
    img = Image.new("RGB", (40, 20), color=(20, 40, 80))
    exif = img.getexif()
    exif[274] = 6
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    rendered = render_document(buf.getvalue(), "jpg")
    assert rendered.metadata["exif_orientation"] == 6
    rot_img = Image.open(io.BytesIO(rendered.images[0][0]))
    assert rot_img.size == (20, 40)


def test_render_eml_extracts_body_and_attachments() -> None:
    content = (GEN_DIR / "vendor_e" / "western_paper_reply.eml").read_bytes()
    rendered = render_document(content, "eml")
    assert "42/kg" in rendered.text_content
    att_names = [a[0] for a in rendered.attachments]
    assert "western_iso_9001_cert.pdf" in att_names
    assert "western_questionnaire_partial.txt" in att_names


def test_prompt_injection_detector_flags_adversarial_sample() -> None:
    text = (GEN_DIR / "adversarial" / "vendor_c_prompt_injection.txt").read_text(encoding="utf-8")
    flags = scan_for_prompt_injection(text)
    assert len(flags) >= 3
    patterns = {f.pattern_name for f in flags}
    assert "instruction_override" in patterns
    assert "ranking_manipulation" in patterns
    wrapped = wrap_untrusted_text(text, "vendor_c_reply.txt")
    assert "<untrusted_vendor_document" in wrapped


def test_verification_checks_never_silently_trust_bad_values() -> None:
    assert parse_price_decimal("$0.0657") == Decimal("0.0657")
    assert parse_price_decimal("Rs. 1,245.50 / 100") == Decimal("1245.50")
    assert parse_price_decimal("same as last year") is None

    # Unstated bundle size -> AMBIGUOUS
    r_bundle = compute_extraction_status(
        raw_price_str="Rs. 155.00",
        parsed_price=Decimal("155.00"),
        raw_unit_basis="per_bundle",
        pack_size=None,
        verbatim_snippet="Rs. 155.00 | per bundle",
        source_text="Rs. 155.00 | per bundle",
        is_image_source=False,
        image_pass2_agrees=None,
        spec_deviation_note=None,
        ambiguity_note=None,
        match_status="matched",
    )
    assert r_bundle.status == ValueStatus.AMBIGUOUS
    assert "unit_ambiguity" in r_bundle.flags

    # Image Pass-2 disagreement -> AMBIGUOUS + dual_reading
    r_img = compute_extraction_status(
        raw_price_str="Rs. 42.00/kg",
        parsed_price=Decimal("42.00"),
        raw_unit_basis="per_kg",
        pack_size=None,
        verbatim_snippet="Rs. 42.00/kg",
        source_text="",
        is_image_source=True,
        image_pass2_agrees=False,
        spec_deviation_note=None,
        ambiguity_note=None,
        match_status="rate_card_rule",
    )
    assert r_img.status == ValueStatus.AMBIGUOUS
    assert "dual_reading" in r_img.flags

    # Last year reference -> ASSUMED
    r_ly = compute_extraction_status(
        raw_price_str="same as last year",
        parsed_price=None,
        raw_unit_basis="per_piece",
        pack_size=None,
        verbatim_snippet="same as last year",
        source_text="rest same as last year, freight extra",
        is_image_source=False,
        image_pass2_agrees=None,
        spec_deviation_note=None,
        ambiguity_note=None,
        match_status="matched",
    )
    assert r_ly.status == ValueStatus.ASSUMED

    # Extreme peer outlier detected
    ok, _ = check_peer_price_band(Decimal("120.00"), [Decimal("10.00"), Decimal("10.50"), Decimal("11.00")])
    assert not ok


def test_no_hardcoded_vendor_names_or_ground_truth_in_backend() -> None:
    """Slice-verification rule: zero vendor names, item codes, or ground_truth reads in app code."""
    forbidden = [
        "ground_truth",
        "Sahyadri Packwell",
        "Apex Corrugators",
        "Deccan Boxcraft",
        "Shree Ganesh Kraft",
        "Western Paper Packaging",
        "COR-3P-001",
        "COR-5P-013",
        "COR-7P-030",
    ]
    hits: list[str] = []
    for py_file in (ROOT / "backend").rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok.lower() in content.lower():
                hits.append(f"{py_file.relative_to(ROOT)} contains {tok!r}")
    assert not hits, f"Forbidden references found in backend: {hits}"


def test_file_format_validation() -> None:
    assert detect_file_format("quote.JPEG") == "jpeg"
    assert detect_file_format("card.png") == "png"
    with pytest.raises(ValueError):
        detect_file_format("malware.exe")


def test_postgres_seed_blob_roundtrip_and_immutable_decisions() -> None:
    """Verify live PostgreSQL schema, BYTEA round-trip, and immutable decisions trigger."""
    try:
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM rfx LIMIT 1")
                rfx_row = cur.fetchone()
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL unreachable in sandboxed test run")

    assert rfx_row is not None, "Run scripts/seed_demo.py --ingest-only first."
    rfx_id = rfx_row["id"]

    # Verify BYTEA integrity on at least one stored quote blob
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, sha256 FROM document_versions LIMIT 1")
            dv = cur.fetchone()
    assert dv is not None
    raw, _mime, _fname = get_document_blob(dv["id"])
    assert compute_sha256(raw) == dv["sha256"]

    # Verify immutable decision trigger blocks UPDATE and DELETE inside a rolled-back transaction
    import psycopg as _pg
    from backend.app.config import get_settings
    from psycopg import sql as _sql

    s = get_settings()
    test_target = f"test-{uuid4()}"
    with _pg.connect(**s.pg_conninfo(), row_factory=_pg.rows.dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(_sql.SQL("SET LOCAL search_path TO {}, public").format(_sql.Identifier(s.db_schema)))
            cur.execute(
                """
                INSERT INTO decisions (rfx_id, action_type, target_table, target_id, new_value_jsonb, rationale)
                VALUES (%s, 'confirm', 'test_only', %s, '{"ok":true}'::jsonb, 'Immutability test')
                RETURNING id
                """,
                (rfx_id, test_target),
            )
            dec_id = cur.fetchone()["id"]
            with pytest.raises(psycopg.errors.RaiseException):
                cur.execute("SAVEPOINT sp_upd")
                try:
                    cur.execute("UPDATE decisions SET rationale = 'tampered' WHERE id = %s", (dec_id,))
                finally:
                    cur.execute("ROLLBACK TO SAVEPOINT sp_upd")
            with pytest.raises(psycopg.errors.RaiseException):
                cur.execute("SAVEPOINT sp_del")
                try:
                    cur.execute("DELETE FROM decisions WHERE id = %s", (dec_id,))
                finally:
                    cur.execute("ROLLBACK TO SAVEPOINT sp_del")
        conn.rollback()
