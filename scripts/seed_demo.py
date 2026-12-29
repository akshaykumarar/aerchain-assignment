"""Seed PostgreSQL with baseline RFx, vendor binaries, and REAL OpenAI extractions.

Idempotent: skips documents already ingested with matching SHA-256 unless --force-extract is passed.
Usage:
  .venv/bin/python scripts/seed_demo.py
  .venv/bin/python scripts/seed_demo.py --ingest-only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.connection import get_conn
from backend.app.db.migrate import apply_schema
from backend.app.services.extraction_service import (
    extract_certificate_metadata,
    extract_questionnaire_document,
    extract_quote_document,
)
from backend.app.services.ingest_service import compute_sha256, ingest_document
from backend.app.services.renderers import render_eml
from backend.app.services.rfx_seed_loader import load_rfx_baseline
from backend.app.tools.openai_client import resolve_models

GEN_DIR = ROOT / "data" / "generated"


def _vendor_doc_manifest() -> list[tuple[str, str, str, Path]]:
    """Return (vendor_code, doc_kind, logical_name, file_path) for baseline 5-vendor packet."""
    vd_photo = next(
        (
            GEN_DIR / "vendor_d" / name
            for name in ("vendor_d_rate_card_photo.jpg", "vendor_d_rate_card_photo.jpeg", "vendor_d_rate_card_photo.png")
            if (GEN_DIR / "vendor_d" / name).exists()
        ),
        GEN_DIR / "vendor_d" / "rate_card_printable.pdf",
    )
    return [
        ("A", "quote", "vendor_a_quote", GEN_DIR / "vendor_a" / "sahyadri_packwell_quote.xlsx"),
        ("A", "certificate", "vendor_a_iso_9001", GEN_DIR / "vendor_a" / "sahyadri_iso_9001_cert.pdf"),
        ("A", "test_report", "vendor_a_ect_report", GEN_DIR / "vendor_a" / "sahyadri_ect_nabl_report.pdf"),
        ("A", "questionnaire", "vendor_a_questionnaire", GEN_DIR / "vendor_a" / "sahyadri_questionnaire_response.pdf"),

        ("B", "quote", "vendor_b_quote", GEN_DIR / "vendor_b" / "apex_corrugators_quote.pdf"),
        ("B", "certificate", "vendor_b_iso_9001", GEN_DIR / "vendor_b" / "apex_iso_9001_cert.pdf"),
        ("B", "questionnaire", "vendor_b_questionnaire", GEN_DIR / "vendor_b" / "apex_questionnaire_response.pdf"),

        ("C", "quote", "vendor_c_quote", GEN_DIR / "vendor_c" / "deccan_boxcraft_quote.docx"),
        ("C", "certificate", "vendor_c_iso_9001", GEN_DIR / "vendor_c" / "deccan_iso_9001_cert.pdf"),
        ("C", "test_report", "vendor_c_ect_report", GEN_DIR / "vendor_c" / "deccan_ect_nabl_report.pdf"),
        ("C", "certificate", "vendor_c_fsc", GEN_DIR / "vendor_c" / "deccan_fsc_cert_expired.pdf"),
        ("C", "questionnaire", "vendor_c_questionnaire", GEN_DIR / "vendor_c" / "deccan_questionnaire_response.pdf"),

        ("D", "quote", "vendor_d_rate_card", vd_photo),
        ("D", "certificate", "vendor_d_iso_9001", GEN_DIR / "vendor_d" / "ganesh_iso_9001_cert.pdf"),
        ("D", "test_report", "vendor_d_ect_report", GEN_DIR / "vendor_d" / "ganesh_ect_nabl_report.pdf"),
        ("D", "questionnaire", "vendor_d_questionnaire", GEN_DIR / "vendor_d" / "ganesh_questionnaire_response.pdf"),

        ("E", "quote", "vendor_e_email", GEN_DIR / "vendor_e" / "western_paper_reply.eml"),
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ingest-only", action="store_true", help="Seed DB & BYTEA blobs without calling OpenAI.")
    parser.add_argument("--force-extract", action="store_true", help="Re-run extraction even on duplicate checksums.")
    args = parser.parse_args()

    schema = apply_schema()
    print(f"[DB] Schema '{schema}' ready.")
    rfx_id, vendor_ids = load_rfx_baseline(GEN_DIR / "rfx")
    print(f"[DB] RFx seeded: id={rfx_id}, vendors={sorted(vendor_ids.keys())}")

    if not args.ingest_only:
        sel = resolve_models()
        print(f"[AI] Verified OpenAI models ({sel.available_count} available): {sel}")

    for vcode, doc_kind, logical_name, path in _vendor_doc_manifest():
        vid = vendor_ids[vcode]
        content = path.read_bytes()
        sha = compute_sha256(content)
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT d.id AS document_id, dv.id AS document_version_id, dv.version_num, dv.file_format
                    FROM document_versions dv
                    JOIN documents d ON d.id = dv.document_id
                    WHERE d.rfx_id = %s AND d.vendor_id = %s AND d.logical_name = %s AND dv.sha256 = %s
                    LIMIT 1
                    """,
                    (rfx_id, vid, logical_name, sha),
                )
                existing = cur.fetchone()
        if existing:
            doc_id = existing["document_id"]
            doc_ver_id = existing["document_version_id"]
            file_fmt = existing["file_format"]
            print(f"[SKIP]   {vcode} {doc_kind:13s} {path.name} (already seeded as v{existing['version_num']})")
            is_new = False
        else:
            ing = ingest_document(
                rfx_id=rfx_id,
                vendor_id=vid,
                logical_name=logical_name,
                doc_kind=doc_kind,
                original_filename=path.name,
                content=content,
                uploaded_by="seed",
            )
            doc_id = ing.document_id
            doc_ver_id = ing.document_version_id
            file_fmt = ing.file_format
            is_new = True
            print(f"[INGEST] {vcode} {doc_kind:13s} {path.name} -> v{ing.version_num} dup={ing.is_duplicate}")

        # Auto-ingest MIME attachments from Vendor E .eml
        att_items = []
        if path.suffix.lower() == ".eml":
            rendered_eml = render_eml(content)
            for fname, payload, mime in rendered_eml.attachments:
                kind = "questionnaire" if "questionnaire" in fname.lower() else "certificate"
                att_logical = f"vendor_{vcode.lower()}_att_{fname}"
                att_sha = compute_sha256(payload)
                with get_conn(read_only=True) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            SELECT d.id AS document_id, dv.id AS document_version_id, dv.version_num, dv.file_format
                            FROM document_versions dv
                            JOIN documents d ON d.id = dv.document_id
                            WHERE d.rfx_id = %s AND d.vendor_id = %s AND d.logical_name = %s AND dv.sha256 = %s
                            LIMIT 1
                            """,
                            (rfx_id, vid, att_logical, att_sha),
                        )
                        att_ex = cur.fetchone()
                if att_ex:
                    att_items.append((kind, att_ex["document_id"], att_ex["document_version_id"], att_ex["file_format"], False, fname))
                else:
                    att_ing = ingest_document(
                        rfx_id=rfx_id,
                        vendor_id=vid,
                        logical_name=att_logical,
                        doc_kind=kind,
                        original_filename=fname,
                        content=payload,
                        mime_type=mime,
                        uploaded_by="seed",
                    )
                    att_items.append((kind, att_ing.document_id, att_ing.document_version_id, att_ing.file_format, True, fname))
                    print(f"  [ATT] {kind:13s} {fname} -> v{att_ing.version_num} dup={att_ing.is_duplicate}")

        if args.ingest_only:
            continue
        if not is_new and not args.force_extract:
            continue

        if doc_kind == "quote":
            res = extract_quote_document(rfx_id=rfx_id, vendor_id=vid, document_version_id=doc_ver_id, file_format=file_fmt)
            print(f"  [EXTRACT] {res}")
        elif doc_kind in ("certificate", "test_report"):
            res = extract_certificate_metadata(rfx_id=rfx_id, document_id=doc_id, document_version_id=doc_ver_id, file_format=file_fmt)
            print(f"  [CERT] {res.get('status')}")
        elif doc_kind == "questionnaire":
            res = extract_questionnaire_document(rfx_id=rfx_id, vendor_id=vid, document_version_id=doc_ver_id, file_format=file_fmt)
            print(f"  [QUEST] {res}")

        for kind, a_doc_id, a_ver_id, a_fmt, a_is_new, _fname in att_items:
            if not a_is_new and not args.force_extract:
                continue
            if kind == "certificate":
                res = extract_certificate_metadata(rfx_id=rfx_id, document_id=a_doc_id, document_version_id=a_ver_id, file_format=a_fmt)
                print(f"  [ATT CERT] {res.get('status')}")
            elif kind == "questionnaire":
                res = extract_questionnaire_document(rfx_id=rfx_id, vendor_id=vid, document_version_id=a_ver_id, file_format=a_fmt)
                print(f"  [ATT QUEST] {res}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
