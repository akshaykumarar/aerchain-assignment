"""FastAPI routes for the NL Analyst and result-bound XLSX/CSV/PDF exports."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from backend.app.db.connection import get_conn
from backend.app.services.agent_activity_service import (
    build_rfx_pending_checklist,
    build_rfx_review_summary,
    list_rfx_activity,
)
from backend.app.services.analyst_service import ask_analyst, create_or_get_session, execute_agent_action
from backend.app.services.bulk_decision_service import apply_bulk_decisions, list_decision_items
from backend.app.services.export_service import export_query_result
from backend.app.services.job_queue import enqueue_job
from backend.app.services.rfx_lifecycle_service import RfxNotFoundError, ensure_active_rfx

router = APIRouter(tags=["analyst"])


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2)


@router.get("/api/rfx/{rfx_id}/analyst/sessions")
def list_sessions(rfx_id: UUID) -> list[dict[str, Any]]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, rfx_id, title, created_at FROM analyst_sessions WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY created_at DESC",
                (rfx_id,),
            )
            return [{**dict(r), "id": str(r["id"]), "rfx_id": str(r["rfx_id"]), "created_at": r["created_at"].isoformat()} for r in cur.fetchall()]


@router.post("/api/rfx/{rfx_id}/analyst/sessions")
def new_session(rfx_id: UUID) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return create_or_get_session(rfx_id)


@router.get("/api/analyst/sessions/{session_id}/messages")
def get_messages(session_id: UUID) -> list[dict[str, Any]]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.id FROM analyst_sessions s
                JOIN rfx r ON r.id = s.rfx_id AND r.deleted_at IS NULL
                WHERE s.id = %s AND s.deleted_at IS NULL
                """,
                (session_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Analyst session not found")
            cur.execute(
                "SELECT * FROM analyst_messages WHERE session_id = %s AND deleted_at IS NULL ORDER BY created_at ASC",
                (session_id,),
            )
            msgs = list(cur.fetchall())
            out = []
            for m in msgs:
                tables = []
                for qr_id in (m["query_result_ids_jsonb"] or []):
                    cur.execute(
                        "SELECT id, tool_name, query_or_params_jsonb, columns_jsonb, rows_jsonb FROM query_results WHERE id = %s AND deleted_at IS NULL",
                        (qr_id,),
                    )
                    qr = cur.fetchone()
                    if qr:
                        tables.append({
                            "query_result_id": str(qr["id"]),
                            "title": (qr["query_or_params_jsonb"] or {}).get("title") or qr["tool_name"],
                            "columns": qr["columns_jsonb"],
                            "rows": qr["rows_jsonb"],
                        })
                basis_obj = m["basis_jsonb"] or {}
                out.append({
                    "id": str(m["id"]),
                    "role": m["role"],
                    "content": m["content"],
                    "tool_calls": m["tool_calls_jsonb"] or [],
                    "charts": m["chart_specs_jsonb"] or [],
                    "tables": tables,
                    "basis": basis_obj,
                    "needs_clarification": bool(basis_obj.get("needs_clarification", False)),
                    "follow_up_questions": basis_obj.get("follow_up_questions") or [],
                    "proposed_actions": basis_obj.get("proposed_actions") or [],
                    "interactive_prompts": basis_obj.get("interactive_prompts") or [],
                    "ui_directives": basis_obj.get("ui_directives") or [],
                    "verified_numbers": m["verified_numbers_jsonb"] or {},
                    "created_at": m["created_at"].isoformat(),
                })
            return out


@router.post("/api/analyst/sessions/{session_id}/ask")
def ask_endpoint(session_id: UUID, body: AskRequest) -> dict[str, Any]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.rfx_id FROM analyst_sessions s
                JOIN rfx r ON r.id = s.rfx_id AND r.deleted_at IS NULL
                WHERE s.id = %s AND s.deleted_at IS NULL
                """,
                (session_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Analyst session not found")
    try:
        return ask_analyst(session_id, body.question)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ExecuteAgentActionRequest(BaseModel):
    action_kind: str = Field(..., description="Any registered RFx agent skill action kind")
    target_id: UUID | None = None
    action: str | None = None
    rationale: str = Field("", max_length=600)
    payload: dict[str, Any] = Field(default_factory=dict)


@router.get("/api/rfx/{rfx_id}/agent/activity", summary="Unified live RFx activity stream for the Agent Sidebar")
def get_agent_activity(rfx_id: UUID, after: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return list_rfx_activity(rfx_id, after=after, limit=limit)


@router.get("/api/rfx/{rfx_id}/agent/checklist", summary="Live deterministic Pending Actions Checklist for the Agent Sidebar")
def get_agent_checklist(rfx_id: UUID) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return build_rfx_pending_checklist(rfx_id)


@router.get("/api/rfx/{rfx_id}/agent/review-summary", summary="Grouped high-volume review summary with actionable pointers & deep links")
def get_agent_review_summary(rfx_id: UUID) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return build_rfx_review_summary(rfx_id)


@router.get("/api/rfx/{rfx_id}/agent/decision-items", summary="List filterable decision items (supports 50+ line items/questions/issues)")
def get_agent_decision_items(
    rfx_id: UUID,
    kind: str = Query("issues", description="issues | price_confirmations | unanswered_questions | pending_revisions"),
    vendor_code: str | None = Query(None),
    issue_type: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        return list_decision_items(
            rfx_id,
            kind=kind,
            vendor_code=vendor_code,
            issue_type=issue_type,
            search=search,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class BulkDecisionItem(BaseModel):
    kind: str = Field("issues", description="issues | price_confirmations | unanswered_questions | pending_revisions")
    item_id: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    rationale: str = Field("", max_length=600)
    override_type: str | None = None
    override_value: str | float | int | None = None
    override_text: str | None = None


class BulkDecisionRequest(BaseModel):
    decisions: list[BulkDecisionItem] = Field(..., min_length=1, max_length=500)
    actor: str = Field("buyer", max_length=120)
    async_job: bool | None = Field(None, description="Auto-queues on 2-worker pool when batch > 10 items unless explicitly false.")


@router.post("/api/rfx/{rfx_id}/agent/bulk-decide", summary="Apply bulk buyer decisions with one consolidated recalc (auto-queues >10 items)")
def post_agent_bulk_decide(rfx_id: UUID, body: BulkDecisionRequest, response: Response) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    raw_items = [d.model_dump() for d in body.decisions]
    should_queue = body.async_job if body.async_job is not None else len(raw_items) > 10
    if should_queue:
        job, _replayed = enqueue_job(
            "bulk_decision_apply",
            {"decisions": raw_items, "actor": body.actor, "count": len(raw_items)},
            rfx_id=rfx_id,
            requested_by=body.actor,
        )
        response.status_code = 202
        return {
            "queued": True,
            "count": len(raw_items),
            "job_id": job.id,
            "job_status": job.status,
            "queue_position": job.queue_position,
        }
    return apply_bulk_decisions(rfx_id, raw_items, actor=body.actor)


@router.post("/api/rfx/{rfx_id}/agent/execute-action", summary="Execute a buyer-confirmed action proposed by the Procurement Agent")
def post_execute_agent_action(rfx_id: UUID, body: ExecuteAgentActionRequest) -> dict[str, Any]:
    try:
        ensure_active_rfx(rfx_id)
    except RfxNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        return execute_agent_action(
            rfx_id=rfx_id,
            action_kind=body.action_kind,
            target_id=body.target_id,
            action=body.action,
            rationale=body.rationale,
            payload=body.payload,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/analyst/exports/{query_result_id}")
def download_export(query_result_id: UUID, fmt: str = "xlsx") -> Response:
    try:
        data, media_type, filename = export_query_result(query_result_id, fmt)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
