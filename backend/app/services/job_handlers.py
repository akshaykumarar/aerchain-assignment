"""Registered background job handlers delegating cleanly to existing domain services."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.services.award_service import build_award_memo
from backend.app.services.bulk_decision_service import apply_bulk_decisions
from backend.app.services.comms_service import generate_vendor_rfx_emails, reingest_document_version
from backend.app.services.extraction_service import (
    extract_certificate_metadata,
    extract_questionnaire_document,
    extract_quote_document,
)
from backend.app.services.issue_service import sync_issues_from_state
from backend.app.services.job_queue import JobCancelledByStateError, register_job_handler
from backend.app.services.qgenerator_mcp_service import QGenGenerateRequest, QGeneratorMcpService
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx


def _require_active_or_cancel(rfx_id: UUID | None) -> UUID:
    if rfx_id is None:
        raise ValueError("rfx_id is required for this job")
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise JobCancelledByStateError(f"RFx {rfx_id} was archived or deleted while queued.") from exc
    return rfx_id


def _handle_document_extract(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Run extraction + recalc + issue sync on an already-stored document version."""
    rid = _require_active_or_cancel(rfx_id)
    doc_version_id = UUID(str(payload["document_version_id"]))
    vendor_id = UUID(str(payload["vendor_id"]))
    doc_id = UUID(str(payload["document_id"])) if payload.get("document_id") else None
    doc_kind = str(payload.get("doc_kind") or "quote")
    file_format = str(payload.get("file_format") or "")
    if not file_format or doc_id is None:
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT document_id, file_format FROM document_versions WHERE id = %s",
                    (doc_version_id,),
                )
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"Document version {doc_version_id} not found")
                doc_id = row["document_id"]
                file_format = row["file_format"]

    if doc_kind == "quote":
        res = extract_quote_document(
            rfx_id=rid,
            vendor_id=vendor_id,
            document_version_id=doc_version_id,
            file_format=file_format,
        )
    elif doc_kind in ("certificate", "test_report"):
        res = extract_certificate_metadata(
            rfx_id=rid,
            document_id=doc_id,
            document_version_id=doc_version_id,
            file_format=file_format,
        )
    elif doc_kind == "questionnaire":
        res = extract_questionnaire_document(
            rfx_id=rid,
            vendor_id=vendor_id,
            document_version_id=doc_version_id,
            file_format=file_format,
        )
    else:
        return {"skipped": True, "reason": f"No extractor for doc_kind={doc_kind}"}

    if payload.get("run_recalc", True):
        run_recalculation(rid, trigger_reason=f"worker_extract:{doc_kind}")
        sync_issues_from_state(rid)
    return {"document_version_id": str(doc_version_id), "doc_kind": doc_kind, "extraction": res}


def _handle_document_reingest(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Re-ingest an immutable document version with full email-body reconciliation."""
    rid = _require_active_or_cancel(rfx_id)
    doc_version_id = UUID(str(payload["document_version_id"]))
    actor = str(payload.get("actor") or "buyer")
    return reingest_document_version(rid, doc_version_id, actor=actor)


def _handle_rfx_recalc_sync(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Run deterministic recalculation, issue sync, and optional TCO recompute."""
    rid = _require_active_or_cancel(rfx_id)
    reason = str(payload.get("trigger_reason") or "worker_recalc")
    recalc = run_recalculation(rid, trigger_reason=reason)
    issues = sync_issues_from_state(rid)
    out: dict[str, Any] = {"recalc": recalc, "issues": issues}
    if payload.get("recompute_tco"):
        from backend.app.services.tco_service import recompute_rfx_tco
        tco_res = recompute_rfx_tco(rid)
        out["tco"] = {
            "updated_cells": tco_res.get("updated_cells", 0),
            "flip_thresholds_count": len(tco_res.get("flip_thresholds", [])),
        }
    return out


def _handle_sudo_trigger(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Execute an idempotent /sudo trigger and update sudo_execution_logs + audit_events."""
    rid = _require_active_or_cancel(rfx_id)
    exec_id = UUID(str(payload["execution_id"]))
    action_type = str(payload["action_type"])
    note = str(payload.get("note") or "")
    idem = payload.get("idempotency_key")
    rfx_num = int(payload["rfx_number"])

    result_payload: dict[str, Any] = {}
    status_final = "succeeded"
    err_msg: str | None = None
    try:
        if action_type in ("full_reprocess", "recalc_and_sync_issues"):
            result_payload["recalc"] = run_recalculation(rid, trigger_reason=f"sudo:{action_type}")
            result_payload["issues"] = sync_issues_from_state(rid)
        if action_type in ("full_reprocess", "recompute_tco"):
            from backend.app.services.tco_service import recompute_rfx_tco
            tco_res = recompute_rfx_tco(rid)
            result_payload["tco"] = {
                "updated_cells": tco_res.get("updated_cells", 0),
                "flip_thresholds_count": len(tco_res.get("flip_thresholds", [])),
            }
        if action_type == "resolve_relative_rules":
            from backend.app.services.relative_rule_engine import resolve_rfx_relative_rules_preview
            resolved = resolve_rfx_relative_rules_preview(rid)
            result_payload["relative_rules"] = {
                "resolved_count": len(resolved),
                "ambiguous_count": sum(1 for r in resolved if r.get("status") == "ambiguous"),
                "missing_anchor_count": sum(1 for r in resolved if r.get("status") == "missing"),
            }
        if action_type == "reset_default_questionnaire":
            from backend.app.services.questionnaire_service import reset_rfx_questions_to_defaults
            qs = reset_rfx_questions_to_defaults(rid, actor="operator")
            result_payload["questionnaire"] = {"reset_count": len(qs)}
        if action_type in ("full_reprocess", "refresh_award_memo"):
            memo = build_award_memo(rid)
            rec = memo["recommended_scenario"]
            result_payload["award"] = {
                "is_provisional": memo["is_provisional"],
                "recommended_name": rec["name"],
                "total_cost_inr": rec["total_cost_inr"],
                "covered_lines": rec["covered_lines"],
                "total_lines": rec["total_lines"],
            }
    except Exception as exc:
        status_final = "failed"
        err_msg = str(exc)

    completed_at = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sudo_execution_logs
                SET status = %s, result_jsonb = %s::jsonb, error_message = %s, completed_at = %s
                WHERE id = %s
                """,
                (status_final, json.dumps(result_payload, default=str), err_msg, completed_at, exec_id),
            )
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'sudo_execution', %s, 'sudo_triggered', 'operator', %s, %s::jsonb)
                """,
                (
                    rid, rfx_num, exec_id,
                    note.strip() or f"Sudo action {action_type}",
                    json.dumps({"action_type": action_type, "status": status_final, "idempotency_key": idem}),
                ),
            )
    if status_final == "failed":
        raise RuntimeError(err_msg or f"Sudo action {action_type} failed")
    return {"execution_id": str(exec_id), "action_type": action_type, "result": result_payload}


def _handle_invite_emails_generate(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Generate stubbed Outbox invitation emails for linked vendors."""
    rid = _require_active_or_cancel(rfx_id)
    created = generate_vendor_rfx_emails(rid, force=bool(payload.get("force", False)))
    return {"created_count": len(created), "emails": created, "is_stubbed": True}


def _handle_qgen_generate_package(payload: dict[str, Any], _rfx_id: UUID | None) -> dict[str, Any]:
    """Run Streamlit QGenerator MCP package generation."""
    req = QGenGenerateRequest.model_validate(payload["request"])
    return QGeneratorMcpService().generate_vendor_package(req).model_dump(mode="json")


def _handle_bulk_decision_apply(payload: dict[str, Any], rfx_id: UUID | None) -> dict[str, Any]:
    """Apply a batch of buyer decisions (e.g. 50+ line items) with one consolidated recalc."""
    rid = _require_active_or_cancel(rfx_id)
    decisions = list(payload.get("decisions") or [])
    actor = str(payload.get("actor") or "buyer")
    return apply_bulk_decisions(rid, decisions, actor=actor)


def register_default_handlers() -> None:
    """Register all application background job handlers (idempotent)."""
    register_job_handler("document_extract", _handle_document_extract)
    register_job_handler("document_reingest", _handle_document_reingest)
    register_job_handler("rfx_recalc_sync", _handle_rfx_recalc_sync)
    register_job_handler("sudo_trigger", _handle_sudo_trigger)
    register_job_handler("invite_emails_generate", _handle_invite_emails_generate)
    register_job_handler("qgen_generate_package", _handle_qgen_generate_package)
    register_job_handler("bulk_decision_apply", _handle_bulk_decision_apply)
