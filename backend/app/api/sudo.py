"""Hidden internal `/sudo` operations API (not linked in normal buyer navigation).

Executes real, idempotent, RFx-isolated backend operations:
- Full deterministic recalculation + issue sync + award scenario refresh
- Persisted execution history in `sudo_execution_logs` + immutable `audit_events`
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.services.award_service import build_award_memo
from backend.app.services.issue_service import sync_issues_from_state
from backend.app.services.job_queue import enqueue_job
from backend.app.services.recalc_service import run_recalculation
from backend.app.services.rfx_lifecycle_service import format_display_ref
from backend.app.services.sudo_seller_service import (
    SellerConflictError,
    SellerNotFoundError,
    check_seller_modification_with_ai,
    create_or_link_vendor,
    list_global_vendors,
    modify_vendor_with_optional_quote,
)

router = APIRouter(prefix="/api/sudo", tags=["sudo-operations"])


class SudoTriggerRequest(BaseModel):
    action_type: str = Field(
        "full_reprocess",
        description="full_reprocess | recalc_and_sync_issues | refresh_award_memo",
    )
    confirmed: bool = Field(..., description="Must be explicitly true to execute.")
    note: str = Field("", max_length=400)


class SudoVendorCreateRequest(BaseModel):
    vendor_code: str = Field(..., min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=2, max_length=200)
    city: str = Field("", max_length=120)
    state: str = Field("", max_length=120)
    contact_name: str = Field("", max_length=150)
    email: str = Field("", max_length=200)
    gstin: str = Field("", max_length=32)
    notes: str = Field("", max_length=500)
    link_existing_if_code_exists: bool = False
    confirmed: bool = Field(..., description="Must be explicitly true to execute.")


class SudoVendorModifyRequest(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    city: str | None = Field(None, max_length=120)
    state: str | None = Field(None, max_length=120)
    contact_name: str | None = Field(None, max_length=150)
    email: str | None = Field(None, max_length=200)
    gstin: str | None = Field(None, max_length=32)
    notes: str | None = Field(None, max_length=500)
    note: str = Field("", max_length=400)
    confirmed: bool = Field(..., description="Must be explicitly true to execute.")


def _derive_workflow_status(row: dict[str, Any]) -> str:
    """Derive honest RFx status strictly from persisted DB counts."""
    if row["deleted_at"] is not None:
        return "Deleted"
    if row["status"] == "closed":
        return "Archived"
    if int(row["pending_revisions"]) > 0 or int(row["open_material_issues"]) > 0:
        return "Issues Pending"
    if int(row["norm_count"]) > 0:
        return "Comparison Ready"
    if int(row["responses_received"]) > 0:
        return "Responses Received"
    if int(row["invites_sent"]) > 0:
        return "Awaiting Responses"
    if row["status"] == "approved":
        return "Approved"
    if int(row["line_count"]) > 0:
        return "Ready for Approval"
    return "Draft"


@router.get("/rfx", summary="Search active RFx records for /sudo operations")
def sudo_list_rfx(search: str | None = Query(None)) -> list[dict[str, Any]]:
    conds = ["r.deleted_at IS NULL"]
    params: list[Any] = []
    if search and search.strip():
        q = search.strip()
        num_q = q.lower().replace("rfx", "").replace("#", "").strip()
        if num_q.isdigit():
            conds.append("(r.rfx_number = %s OR r.title ILIKE %s OR r.buyer_company ILIKE %s)")
            params.extend([int(num_q), f"%{q}%", f"%{q}%"])
        else:
            conds.append("(r.title ILIKE %s OR r.buyer_company ILIKE %s OR CAST(r.rfx_number AS TEXT) ILIKE %s)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT r.id, r.rfx_number, r.title, r.category, r.buyer_company, r.status, r.deleted_at,
                       (SELECT COUNT(*) FROM rfx_line_items l WHERE l.rfx_id = r.id AND l.active = TRUE AND l.deleted_at IS NULL) AS line_count,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL) AS vendor_count,
                       (SELECT COUNT(*) FROM emails e WHERE e.rfx_id = r.id AND e.email_type = 'rfx_invite' AND e.deleted_at IS NULL) AS invites_sent,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL AND rv.response_status IN ('received','partial','clarified')) AS responses_received,
                       (SELECT COUNT(*) FROM normalized_values nv WHERE nv.rfx_id = r.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL) AS norm_count,
                       (SELECT COUNT(*) FROM issues i WHERE i.rfx_id = r.id AND i.status = 'open' AND i.severity IN ('blocker','material') AND i.deleted_at IS NULL) AS open_material_issues,
                       (SELECT COUNT(*) FROM quotation_revisions qr WHERE qr.rfx_id = r.id AND qr.status = 'pending_review' AND qr.deleted_at IS NULL) AS pending_revisions
                FROM rfx r
                WHERE {' AND '.join(conds)}
                ORDER BY r.rfx_number DESC
                """,
                params,
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                out.append({
                    "id": str(d["id"]),
                    "rfx_number": int(d["rfx_number"]),
                    "display_ref": format_display_ref(int(d["rfx_number"])),
                    "title": d["title"],
                    "category": d["category"],
                    "buyer_company": d["buyer_company"],
                    "status": d["status"],
                    "derived_status": _derive_workflow_status(d),
                    "line_count": int(d["line_count"]),
                    "vendor_count": int(d["vendor_count"]),
                    "invites_sent": int(d["invites_sent"]),
                    "responses_received": int(d["responses_received"]),
                    "open_material_issues": int(d["open_material_issues"]),
                    "pending_revisions": int(d["pending_revisions"]),
                })
            return out


@router.get("/vendors", summary="List all active global vendors for /sudo linking and lookup")
def sudo_list_all_vendors(search: str | None = Query(None)) -> list[dict[str, Any]]:
    return list_global_vendors(search=search)


@router.get("/rfx/{rfx_id}/vendors", summary="List vendors linked to an active RFx for /sudo")
def sudo_list_vendors(rfx_id: UUID) -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Active RFx not found")
            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, v.city, v.state, v.contact_name, v.email, v.gstin, v.notes,
                       rv.response_status, rv.qualification_status
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            return [{**dict(r), "id": str(r["id"])} for r in cur.fetchall()]


@router.post("/rfx/{rfx_id}/vendors", summary="Create a new seller or link an existing seller to an active RFx")
def sudo_create_or_link_vendor(
    rfx_id: UUID,
    body: SudoVendorCreateRequest,
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirmed=true) is required.")
    idem = (idempotency_key_header or "").strip() or None
    try:
        return create_or_link_vendor(
            rfx_id=rfx_id,
            vendor_code=body.vendor_code,
            name=body.name,
            city=body.city,
            state=body.state,
            contact_name=body.contact_name,
            email=body.email,
            gstin=body.gstin,
            notes=body.notes,
            link_existing_if_code_exists=body.link_existing_if_code_exists,
            idempotency_key=idem,
        )
    except SellerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SellerConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/rfx/{rfx_id}/vendors/{vendor_id}/ai-check",
    summary="Run AI-assisted check on seller edits or resent quote before applying changes",
)
async def sudo_vendor_ai_check(
    rfx_id: UUID,
    vendor_id: UUID,
    name: str | None = Form(None),
    city: str | None = Form(None),
    state: str | None = Form(None),
    contact_name: str | None = Form(None),
    email: str | None = Form(None),
    gstin: str | None = Form(None),
    notes: str | None = Form(None),
    subject: str = Form(""),
    body_text: str = Form(""),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    raw = await file.read() if file is not None else None
    fname = file.filename if file is not None else None
    proposed = {
        "name": name,
        "city": city,
        "state": state,
        "contact_name": contact_name,
        "email": email,
        "gstin": gstin,
        "notes": notes,
    }
    try:
        return check_seller_modification_with_ai(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            proposed_updates=proposed,
            subject=subject,
            body_text=body_text,
            filename=fname,
            file_bytes=raw,
        )
    except SellerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch(
    "/rfx/{rfx_id}/vendors/{vendor_id}",
    summary="Modify an existing seller profile (JSON, audit-logged)",
)
def sudo_modify_vendor(
    rfx_id: UUID,
    vendor_id: UUID,
    body: SudoVendorModifyRequest,
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirmed=true) is required.")
    idem = (idempotency_key_header or "").strip() or None
    try:
        return modify_vendor_with_optional_quote(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            proposed_updates=body.model_dump(exclude={"note", "confirmed"}, exclude_none=True),
            note=body.note,
            idempotency_key=idem,
        )
    except SellerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SellerConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/rfx/{rfx_id}/vendors/{vendor_id}/smart-modify",
    summary="Modify an existing seller and optionally ingest a resent quote as a NEW version",
)
async def sudo_smart_modify_vendor(
    rfx_id: UUID,
    vendor_id: UUID,
    confirmed: bool = Form(...),
    name: str | None = Form(None),
    city: str | None = Form(None),
    state: str | None = Form(None),
    contact_name: str | None = Form(None),
    email: str | None = Form(None),
    gstin: str | None = Form(None),
    notes: str | None = Form(None),
    note: str = Form(""),
    subject: str = Form(""),
    body_text: str = Form(""),
    doc_kind: str = Form("quote"),
    run_extraction: bool = Form(True),
    file: UploadFile | None = File(None),
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirmed=true) is required.")
    idem = (idempotency_key_header or "").strip() or None
    raw = await file.read() if file is not None else None
    fname = file.filename if file is not None else None
    mime = file.content_type if file is not None else None
    proposed = {
        "name": name,
        "city": city,
        "state": state,
        "contact_name": contact_name,
        "email": email,
        "gstin": gstin,
        "notes": notes,
    }
    try:
        return modify_vendor_with_optional_quote(
            rfx_id=rfx_id,
            vendor_id=vendor_id,
            proposed_updates={k: v for k, v in proposed.items() if v is not None},
            subject=subject,
            body_text=body_text,
            filename=fname,
            file_bytes=raw,
            mime_type=mime,
            doc_kind=doc_kind,
            run_extraction=run_extraction,
            note=note,
            idempotency_key=idem,
        )
    except SellerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SellerConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/rfx/{rfx_id}/trigger", summary="Execute an idempotent operational trigger on one active RFx")
def sudo_trigger(
    rfx_id: UUID,
    body: SudoTriggerRequest,
    response: Response,
    async_job: bool = Query(False),
    idempotency_key_header: str | None = Header(None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirmed=true) is required.")
    if body.action_type not in (
        "full_reprocess",
        "recalc_and_sync_issues",
        "refresh_award_memo",
        "recompute_tco",
        "resolve_relative_rules",
        "reset_default_questionnaire",
    ):
        raise HTTPException(status_code=400, detail=f"Unsupported action_type {body.action_type!r}.")

    idem = (idempotency_key_header or "").strip() or None

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, rfx_number, title FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise HTTPException(status_code=404, detail="Active RFx not found")
            rfx_num = int(rfx["rfx_number"])

            if idem:
                cur.execute(
                    "SELECT * FROM sudo_execution_logs WHERE idempotency_key = %s",
                    (idem,),
                )
                existing = cur.fetchone()
                if existing:
                    if existing["rfx_id"] != rfx_id:
                        raise HTTPException(status_code=409, detail="Idempotency-Key belongs to a different RFx.")
                    return {
                        "execution_id": str(existing["id"]),
                        "idempotent_replay": True,
                        "rfx_id": str(rfx_id),
                        "display_ref": format_display_ref(rfx_num),
                        "action_type": existing["action_type"],
                        "status": existing["status"],
                        "result": existing["result_jsonb"],
                        "error_message": existing["error_message"],
                        "started_at": existing["started_at"].isoformat(),
                        "completed_at": existing["completed_at"].isoformat() if existing["completed_at"] else None,
                    }

            exec_id = uuid4()
            cur.execute(
                """
                INSERT INTO sudo_execution_logs (id, rfx_id, action_type, idempotency_key, status, request_payload_jsonb, actor)
                VALUES (%s, %s, %s, %s, 'running', %s::jsonb, 'operator')
                """,
                (exec_id, rfx_id, body.action_type, idem, json.dumps(body.model_dump())),
            )

    if async_job:
        job, _replayed = enqueue_job(
            "sudo_trigger",
            {
                "execution_id": str(exec_id),
                "action_type": body.action_type,
                "note": body.note,
                "idempotency_key": idem,
                "rfx_number": rfx_num,
            },
            rfx_id=rfx_id,
            idempotency_key=f"sudo:{idem}" if idem else None,
            requested_by="operator",
        )
        response.status_code = 202
        return {
            "execution_id": str(exec_id),
            "queued": True,
            "job_id": job.id,
            "job_status": job.status,
            "queue_position": job.queue_position,
            "idempotent_replay": False,
            "rfx_id": str(rfx_id),
            "display_ref": format_display_ref(rfx_num),
            "action_type": body.action_type,
            "status": "queued",
        }

    result_payload: dict[str, Any] = {}
    status_final = "succeeded"
    err_msg: str | None = None
    try:
        if body.action_type in ("full_reprocess", "recalc_and_sync_issues"):
            result_payload["recalc"] = run_recalculation(rfx_id, trigger_reason=f"sudo:{body.action_type}")
            result_payload["issues"] = sync_issues_from_state(rfx_id)
        if body.action_type in ("full_reprocess", "recompute_tco"):
            from backend.app.services.tco_service import recompute_rfx_tco
            tco_res = recompute_rfx_tco(rfx_id)
            result_payload["tco"] = {
                "updated_cells": tco_res.get("updated_cells", 0),
                "flip_thresholds_count": len(tco_res.get("flip_thresholds", [])),
            }
        if body.action_type == "resolve_relative_rules":
            from backend.app.services.relative_rule_engine import resolve_rfx_relative_rules_preview
            resolved = resolve_rfx_relative_rules_preview(rfx_id)
            result_payload["relative_rules"] = {
                "resolved_count": len(resolved),
                "ambiguous_count": sum(1 for r in resolved if r.get("status") == "ambiguous"),
                "missing_anchor_count": sum(1 for r in resolved if r.get("status") == "missing"),
            }
        if body.action_type == "reset_default_questionnaire":
            from backend.app.services.questionnaire_service import reset_rfx_questions_to_defaults
            qs = reset_rfx_questions_to_defaults(rfx_id, actor="operator")
            result_payload["questionnaire"] = {"reset_count": len(qs)}
        if body.action_type in ("full_reprocess", "refresh_award_memo"):
            memo = build_award_memo(rfx_id)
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
                    rfx_id, rfx_num, exec_id,
                    body.note.strip() or f"Sudo action {body.action_type}",
                    json.dumps({"action_type": body.action_type, "status": status_final, "idempotency_key": idem}),
                ),
            )

    if status_final == "failed":
        raise HTTPException(status_code=500, detail=f"Sudo trigger failed: {err_msg}")

    return {
        "execution_id": str(exec_id),
        "idempotent_replay": False,
        "rfx_id": str(rfx_id),
        "display_ref": format_display_ref(rfx_num),
        "action_type": body.action_type,
        "status": status_final,
        "result": result_payload,
        "error_message": None,
        "completed_at": completed_at.isoformat(),
    }


@router.get("/rfx/{rfx_id}/executions", summary="List /sudo execution history for one RFx")
def sudo_executions(rfx_id: UUID) -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, rfx_id, action_type, idempotency_key, status, result_jsonb, error_message, actor, started_at, completed_at
                FROM sudo_execution_logs
                WHERE rfx_id = %s AND deleted_at IS NULL
                ORDER BY started_at DESC LIMIT 50
                """,
                (rfx_id,),
            )
            return [
                {
                    "id": str(r["id"]),
                    "rfx_id": str(r["rfx_id"]),
                    "action_type": r["action_type"],
                    "idempotency_key": r["idempotency_key"],
                    "status": r["status"],
                    "result": r["result_jsonb"] or {},
                    "error_message": r["error_message"],
                    "actor": r["actor"],
                    "started_at": r["started_at"].isoformat(),
                    "completed_at": r["completed_at"].isoformat() if r["completed_at"] else None,
                }
                for r in cur.fetchall()
            ]
