"""FastAPI routes for the PostgreSQL-backed 2-worker background job queue."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from backend.app.services.job_queue import (
    JobConflictError,
    JobSummary,
    QueueSnapshot,
    cancel_job,
    get_job,
    get_queue_snapshot,
    get_registered_job_types,
    retry_job,
)

router = APIRouter(prefix="/api/jobs", tags=["worker-queue"])


@router.get("", response_model=QueueSnapshot, summary="Inspect the 2 workers, queue counts, and pending/recent jobs")
def list_jobs_endpoint(
    rfx_id: UUID | None = Query(None),
    status: str | None = Query(None, description="queued | running | succeeded | failed | cancelled"),
    job_type: str | None = Query(None),
    limit: int = Query(40, ge=1, le=150),
) -> QueueSnapshot:
    return get_queue_snapshot(rfx_id=rfx_id, status=status, job_type=job_type, limit=limit)


@router.get("/workers", summary="Lightweight live status of the 2 workers and queue depth")
def workers_status_endpoint(rfx_id: UUID | None = Query(None)) -> dict[str, Any]:
    snap = get_queue_snapshot(rfx_id=rfx_id, limit=1)
    return {
        "enabled": snap.enabled,
        "concurrency": snap.concurrency,
        "workers": [w.model_dump() for w in snap.workers],
        "counts": snap.counts,
        "job_types": get_registered_job_types(),
    }


@router.get("/{job_id}", response_model=JobSummary, summary="Fetch one background job status and queue position")
def get_job_endpoint(job_id: UUID) -> JobSummary:
    try:
        return get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{job_id}/cancel", response_model=JobSummary, summary="Cancel a queued job (409 if already running or finished)")
def cancel_job_endpoint(job_id: UUID) -> JobSummary:
    try:
        return cancel_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{job_id}/retry", response_model=JobSummary, summary="Re-queue a failed or cancelled job")
def retry_job_endpoint(job_id: UUID) -> JobSummary:
    try:
        return retry_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
