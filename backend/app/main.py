"""FastAPI application entrypoint (Phase 2 backend foundation)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.analyst import router as analyst_router
from backend.app.api.comparison import router as comparison_router
from backend.app.api.copilot_and_comms import router as copilot_comms_router
from backend.app.api.intelligence import router as intelligence_router
from backend.app.api.issues_and_award import router as issues_award_router
from backend.app.api.mcp_qgen import router as mcp_qgen_router
from backend.app.api.org import router as org_router
from backend.app.api.revisions import router as revisions_router
from backend.app.api.rfx_lifecycle import router as rfx_lifecycle_router
from backend.app.api.sharing import router as sharing_router
from backend.app.api.sudo import router as sudo_router
from backend.app.api.vendors import router as vendors_router
from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import apply_schema
from backend.app.services.extraction_service import (
    extract_certificate_metadata,
    extract_questionnaire_document,
    extract_quote_document,
)
from backend.app.services.ingest_service import get_document_blob, ingest_document
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx
from backend.app.tools.openai_client import resolve_models


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure DB_SCHEMA exists and migrations are applied on startup."""
    apply_schema()
    yield


app = FastAPI(title="Kill the Quote Spreadsheet API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(rfx_lifecycle_router)
app.include_router(org_router)
app.include_router(vendors_router)
app.include_router(intelligence_router)
app.include_router(comparison_router)
app.include_router(issues_award_router)
app.include_router(revisions_router)
app.include_router(sharing_router)
app.include_router(sudo_router)
app.include_router(analyst_router)
app.include_router(copilot_comms_router)
app.include_router(mcp_qgen_router)


@app.get("/api/health")
def health() -> dict[str, object]:
    """Check API and PostgreSQL schema connectivity."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_schema() AS schema_name, COUNT(*) AS tables FROM information_schema.tables WHERE table_schema = current_schema()")
            info = cur.fetchone()
    return {"status": "ok", "db_schema": info["schema_name"], "table_count": info["tables"]}


@app.get("/api/models")
def models_status() -> dict[str, object]:
    """Validate and return resolved live OpenAI model assignments."""
    try:
        sel = resolve_models()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"OpenAI model validation failed: {exc}") from exc
    return {
        "provider": "openai",
        "available_models_count": sel.available_count,
        "roles": {
            "extract": sel.extract,
            "vision": sel.vision,
            "verify": sel.verify,
            "copilot": sel.copilot,
            "analyst": sel.analyst,
        },
    }


@app.get("/api/documents/{document_version_id}/blob")
def download_document_blob(document_version_id: UUID) -> Response:
    """Serve immutable original binary stored in PostgreSQL document_blobs."""
    try:
        content, mime, filename = get_document_blob(document_version_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=mime,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.post("/api/documents/upload")
async def upload_and_extract(
    rfx_id: UUID = Form(...),
    vendor_id: UUID = Form(...),
    doc_kind: str = Form("quote"),
    logical_name: str | None = Form(None),
    run_extraction: bool = Form(True),
    file: UploadFile = File(...),
) -> dict[str, object]:
    """Ingest a vendor document into PostgreSQL BYTEA and optionally run real OpenAI extraction."""
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    raw = await file.read()
    fname = file.filename or "upload.bin"
    try:
        ing = ingest_document(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            logical_name=logical_name or f"{doc_kind}:{fname}",
            doc_kind=doc_kind,
            original_filename=fname,
            content=raw,
            mime_type=file.content_type,
            uploaded_by="evaluator",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    extraction_result: dict[str, object] | None = None
    if run_extraction and not ing.is_duplicate:
        if doc_kind == "quote":
            extraction_result = extract_quote_document(
                rfx_id=rfx_id,
                vendor_id=vendor_id,
                document_version_id=ing.document_version_id,
                file_format=ing.file_format,
            )
        elif doc_kind in ("certificate", "test_report"):
            extraction_result = extract_certificate_metadata(
                rfx_id=rfx_id,
                document_id=ing.document_id,
                document_version_id=ing.document_version_id,
                file_format=ing.file_format,
            )
        elif doc_kind == "questionnaire":
            extraction_result = extract_questionnaire_document(
                rfx_id=rfx_id,
                vendor_id=vendor_id,
                document_version_id=ing.document_version_id,
                file_format=ing.file_format,
            )
    return {
        "document_id": str(ing.document_id),
        "document_version_id": str(ing.document_version_id),
        "version_num": ing.version_num,
        "sha256": ing.sha256,
        "is_duplicate": ing.is_duplicate,
        "extraction": extraction_result,
    }
