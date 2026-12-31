"""Immutable document ingestion, SHA-256 deduplication, and PostgreSQL BYTEA storage."""

from __future__ import annotations

import hashlib
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from backend.app.db.connection import get_conn

ALLOWED_FORMATS = {"xlsx", "pdf", "docx", "jpg", "jpeg", "png", "eml", "txt", "csv"}


@dataclass(frozen=True)
class IngestedDocument:
    """Result returned after persisting an immutable document version."""

    document_id: UUID
    document_version_id: UUID
    version_num: int
    file_format: str
    sha256: str
    is_duplicate: bool
    duplicate_of_version_id: UUID | None
    byte_size: int


def detect_file_format(filename: str) -> str:
    """Extract and validate supported file format extension."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ALLOWED_FORMATS:
        raise ValueError(f"Unsupported file format '.{ext}'. Allowed: {sorted(ALLOWED_FORMATS)}")
    return ext


def compute_sha256(content: bytes) -> str:
    """Compute hex SHA-256 checksum for immutable deduplication and integrity."""
    return hashlib.sha256(content).hexdigest()


def ingest_document(
    *,
    rfx_id: UUID,
    vendor_id: UUID | None,
    logical_name: str,
    doc_kind: str,
    original_filename: str,
    content: bytes,
    mime_type: str | None = None,
    email_id: UUID | None = None,
    cert_type: str | None = None,
    uploaded_by: str = "buyer",
) -> IngestedDocument:
    """Store an immutable document binary in PostgreSQL (document_blobs BYTEA).

    Never overwrites a previous version. Identical SHA-256 within the same RFx/vendor
    is stored as a linked duplicate flag rather than silently double-counted.
    """
    file_format = detect_file_format(original_filename)
    sha = compute_sha256(content)
    mime = mime_type or mimetypes.guess_type(original_filename)[0] or "application/octet-stream"
    byte_size = len(content)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Check for existing logical document
            if vendor_id is not None:
                cur.execute(
                    """
                    SELECT id, current_version_num FROM documents
                    WHERE rfx_id = %s AND vendor_id = %s AND logical_name = %s
                    """,
                    (rfx_id, vendor_id, logical_name),
                )
            else:
                cur.execute(
                    """
                    SELECT id, current_version_num FROM documents
                    WHERE rfx_id = %s AND vendor_id IS NULL AND logical_name = %s
                    """,
                    (rfx_id, logical_name),
                )
            existing_doc = cur.fetchone()
            if existing_doc:
                doc_id = existing_doc["id"]
                next_ver = int(existing_doc["current_version_num"]) + 1
            else:
                cur.execute(
                    """
                    INSERT INTO documents (rfx_id, vendor_id, logical_name, doc_kind, cert_type, current_version_num)
                    VALUES (%s, %s, %s, %s, %s, 0)
                    RETURNING id
                    """,
                    (rfx_id, vendor_id, logical_name, doc_kind, cert_type),
                )
                doc_id = cur.fetchone()["id"]
                next_ver = 1

            # Check duplicate SHA-256 within same RFx and vendor
            if vendor_id is not None:
                cur.execute(
                    """
                    SELECT dv.id FROM document_versions dv
                    JOIN documents d ON d.id = dv.document_id
                    WHERE d.rfx_id = %s AND d.vendor_id = %s AND dv.sha256 = %s
                      AND dv.deleted_at IS NULL AND d.deleted_at IS NULL
                    ORDER BY dv.uploaded_at ASC LIMIT 1
                    """,
                    (rfx_id, vendor_id, sha),
                )
            else:
                cur.execute(
                    """
                    SELECT dv.id FROM document_versions dv
                    JOIN documents d ON d.id = dv.document_id
                    WHERE d.rfx_id = %s AND d.vendor_id IS NULL AND dv.sha256 = %s
                      AND dv.deleted_at IS NULL AND d.deleted_at IS NULL
                    ORDER BY dv.uploaded_at ASC LIMIT 1
                    """,
                    (rfx_id, sha),
                )
            dup_row = cur.fetchone()
            dup_of = dup_row["id"] if dup_row else None

            cur.execute(
                """
                INSERT INTO document_versions (
                    document_id, email_id, version_num, original_filename,
                    file_format, mime_type, sha256, byte_size,
                    is_duplicate_of_version_id, uploaded_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (doc_id, email_id, next_ver, original_filename, file_format, mime, sha, byte_size, dup_of, uploaded_by),
            )
            ver_id = cur.fetchone()["id"]

            cur.execute(
                "INSERT INTO document_blobs (document_version_id, content) VALUES (%s, %s)",
                (ver_id, content),
            )
            cur.execute(
                "UPDATE documents SET current_version_num = %s WHERE id = %s",
                (next_ver, doc_id),
            )

    return IngestedDocument(
        document_id=doc_id,
        document_version_id=ver_id,
        version_num=next_ver,
        file_format=file_format,
        sha256=sha,
        is_duplicate=dup_of is not None,
        duplicate_of_version_id=dup_of,
        byte_size=byte_size,
    )


def get_document_blob(document_version_id: UUID) -> tuple[bytes, str, str]:
    """Fetch (content_bytes, mime_type, original_filename) for a stored document version."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT b.content, dv.mime_type, dv.original_filename
                FROM document_versions dv
                JOIN document_blobs b ON b.document_version_id = dv.id
                JOIN documents d ON d.id = dv.document_id
                JOIN rfx r ON r.id = d.rfx_id
                WHERE dv.id = %s
                  AND dv.deleted_at IS NULL
                  AND d.deleted_at IS NULL
                  AND r.deleted_at IS NULL
                """,
                (document_version_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Document version {document_version_id} not found.")
            return bytes(row["content"]), row["mime_type"], row["original_filename"]
