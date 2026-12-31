"""Durable PostgreSQL-backed worker & queue system (default: 2 workers).

Uses `FOR UPDATE SKIP LOCKED` for atomic multi-worker job claiming with zero
external broker dependencies (no Redis/Celery). Database connections are held
only during short claim/heartbeat/finish transactions — never during OpenAI or
document-parsing execution — so remote pooled PostgreSQL stays healthy.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.config import get_settings
from backend.app.db.connection import get_conn

logger = logging.getLogger(__name__)

JobHandler = Callable[[dict[str, Any], UUID | None], dict[str, Any]]
JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]

_HANDLERS: dict[str, JobHandler] = {}
_WAKE_EVENT = threading.Event()


class JobSummary(BaseModel):
    """Serialized view of one background job."""

    id: str
    rfx_id: str | None = None
    rfx_number: int | None = None
    display_ref: str | None = None
    job_type: str
    status: JobStatus
    priority: int
    queue_position: int | None = None
    worker_id: str | None = None
    attempt_count: int
    max_attempts: int
    idempotency_key: str | None = None
    requested_by: str
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_message: str | None = None
    queued_at: str
    started_at: str | None = None
    heartbeat_at: str | None = None
    completed_at: str | None = None


class WorkerStatus(BaseModel):
    """Live telemetry for one worker thread."""

    worker_id: str
    state: Literal["idle", "busy", "stopped"]
    current_job_id: str | None = None
    current_job_type: str | None = None
    current_rfx_id: str | None = None
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    jobs_completed: int = 0
    jobs_failed: int = 0


class QueueSnapshot(BaseModel):
    """Combined snapshot of workers, queue counts, and jobs."""

    enabled: bool
    concurrency: int
    workers: list[WorkerStatus]
    counts: dict[str, int]
    jobs: list[JobSummary] = Field(default_factory=list)


class JobConflictError(Exception):
    """Raised when cancel/retry cannot run for the job's current state."""


class JobCancelledByStateError(Exception):
    """Raised by handlers when target entity (e.g. RFx) was soft-deleted while queued."""


def register_job_handler(job_type: str, handler: JobHandler) -> None:
    """Register a deterministic callable for a named job type."""
    if not job_type or not job_type.strip():
        raise ValueError("job_type must be non-empty")
    _HANDLERS[job_type.strip()] = handler


def get_registered_job_types() -> list[str]:
    """Return sorted list of registered handler keys."""
    return sorted(_HANDLERS.keys())


def signal_workers() -> None:
    """Wake idle worker threads immediately after a new job is enqueued."""
    _WAKE_EVENT.set()


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)


def _row_to_summary(row: dict[str, Any], *, queue_position: int | None = None) -> JobSummary:
    rfx_num = int(row["rfx_number"]) if row.get("rfx_number") is not None else None
    return JobSummary(
        id=str(row["id"]),
        rfx_id=str(row["rfx_id"]) if row.get("rfx_id") else None,
        rfx_number=rfx_num,
        display_ref=f"RFx #{rfx_num}" if rfx_num is not None else None,
        job_type=str(row["job_type"]),
        status=row["status"],
        priority=int(row["priority"]),
        queue_position=queue_position,
        worker_id=row.get("worker_id"),
        attempt_count=int(row["attempt_count"]),
        max_attempts=int(row["max_attempts"]),
        idempotency_key=row.get("idempotency_key"),
        requested_by=str(row.get("requested_by") or "buyer"),
        payload=row.get("payload_jsonb") or {},
        result=row.get("result_jsonb"),
        error_message=row.get("error_message"),
        queued_at=_iso(row["queued_at"]) or "",
        started_at=_iso(row.get("started_at")),
        heartbeat_at=_iso(row.get("heartbeat_at")),
        completed_at=_iso(row.get("completed_at")),
    )


def _compute_queue_position(cur: Any, job_id: UUID) -> int | None:
    cur.execute(
        """
        WITH ranked AS (
            SELECT id, ROW_NUMBER() OVER (ORDER BY priority ASC, queued_at ASC, id ASC) AS pos
            FROM background_jobs
            WHERE status = 'queued' AND deleted_at IS NULL
        )
        SELECT pos FROM ranked WHERE id = %s
        """,
        (job_id,),
    )
    r = cur.fetchone()
    return int(r["pos"]) if r else None


def enqueue_job(
    job_type: str,
    payload: dict[str, Any] | None = None,
    *,
    rfx_id: UUID | None = None,
    priority: int = 100,
    idempotency_key: str | None = None,
    max_attempts: int = 2,
    requested_by: str = "buyer",
) -> tuple[JobSummary, bool]:
    """Persist a job into `background_jobs` with status='queued' and wake a worker.

    Returns `(job_summary, is_idempotent_replay)`.
    """
    if job_type not in _HANDLERS:
        raise ValueError(f"Unknown job_type {job_type!r}. Registered: {', '.join(get_registered_job_types())}")
    clean_idem = (idempotency_key or "").strip() or None
    clean_payload = payload or {}

    with get_conn() as conn:
        with conn.cursor() as cur:
            if clean_idem:
                cur.execute(
                    """
                    SELECT j.*, r.rfx_number
                    FROM background_jobs j
                    LEFT JOIN rfx r ON r.id = j.rfx_id
                    WHERE j.idempotency_key = %s AND j.deleted_at IS NULL
                    """,
                    (clean_idem,),
                )
                existing = cur.fetchone()
                if existing:
                    pos = _compute_queue_position(cur, existing["id"]) if existing["status"] == "queued" else None
                    return _row_to_summary(existing, queue_position=pos), True

            cur.execute(
                """
                INSERT INTO background_jobs (
                    rfx_id, job_type, status, priority, payload_jsonb,
                    max_attempts, idempotency_key, requested_by
                )
                VALUES (%s, %s, 'queued', %s, %s::jsonb, %s, %s, %s)
                RETURNING *
                """,
                (rfx_id, job_type, priority, json.dumps(clean_payload, default=str), max(1, max_attempts), clean_idem, requested_by),
            )
            row = cur.fetchone()
            rfx_num = None
            if rfx_id is not None:
                cur.execute("SELECT rfx_number FROM rfx WHERE id = %s", (rfx_id,))
                rr = cur.fetchone()
                rfx_num = rr["rfx_number"] if rr else None
            row["rfx_number"] = rfx_num
            pos = _compute_queue_position(cur, row["id"])

    signal_workers()
    return _row_to_summary(row, queue_position=pos), False


def claim_next_job(worker_id: str) -> dict[str, Any] | None:
    """Atomically claim the highest-priority oldest queued job via FOR UPDATE SKIP LOCKED."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'running',
                    worker_id = %s,
                    started_at = NOW(),
                    heartbeat_at = NOW(),
                    attempt_count = attempt_count + 1,
                    error_message = NULL
                WHERE id = (
                    SELECT id
                    FROM background_jobs
                    WHERE status = 'queued' AND deleted_at IS NULL
                    ORDER BY priority ASC, queued_at ASC, id ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING *
                """,
                (worker_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None


def touch_job_heartbeat(job_id: UUID, worker_id: str) -> None:
    """Refresh `heartbeat_at` so long-running jobs are not recovered as stale."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE background_jobs SET heartbeat_at = NOW() WHERE id = %s AND worker_id = %s AND status = 'running'",
                (job_id, worker_id),
            )


def finish_job(
    job_id: UUID,
    *,
    status: Literal["succeeded", "failed", "cancelled"],
    result: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> None:
    """Persist final job outcome and release worker slot."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE background_jobs
                SET status = %s,
                    result_jsonb = %s::jsonb,
                    error_message = %s,
                    completed_at = NOW(),
                    heartbeat_at = NOW()
                WHERE id = %s
                """,
                (
                    status,
                    json.dumps(result, default=str) if result is not None else None,
                    (error_message or "")[:2000] if error_message else None,
                    job_id,
                ),
            )


def recover_stale_jobs(stale_lease_seconds: int | None = None) -> dict[str, int]:
    """Recover jobs stuck in `running` beyond the heartbeat lease window.

    Jobs with remaining attempts return to `queued`; exhausted jobs are marked `failed`.
    """
    lease = stale_lease_seconds if stale_lease_seconds is not None else get_settings().worker_stale_lease_seconds
    requeued = 0
    failed = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'queued',
                    worker_id = NULL,
                    heartbeat_at = NULL,
                    error_message = 'Recovered after stale worker lease'
                WHERE status = 'running'
                  AND deleted_at IS NULL
                  AND COALESCE(heartbeat_at, started_at, queued_at) < NOW() - make_interval(secs => %s)
                  AND attempt_count < max_attempts
                RETURNING id
                """,
                (lease,),
            )
            requeued = len(cur.fetchall())
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'failed',
                    completed_at = NOW(),
                    error_message = 'Worker lease expired after max attempts'
                WHERE status = 'running'
                  AND deleted_at IS NULL
                  AND COALESCE(heartbeat_at, started_at, queued_at) < NOW() - make_interval(secs => %s)
                  AND attempt_count >= max_attempts
                RETURNING id
                """,
                (lease,),
            )
            failed = len(cur.fetchall())
    if requeued > 0:
        signal_workers()
    return {"requeued": requeued, "failed": failed}


def get_job(job_id: UUID) -> JobSummary:
    """Fetch a single job summary with live queue position if queued."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT j.*, r.rfx_number
                FROM background_jobs j
                LEFT JOIN rfx r ON r.id = j.rfx_id
                WHERE j.id = %s AND j.deleted_at IS NULL
                """,
                (job_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Job {job_id} not found")
            pos = _compute_queue_position(cur, job_id) if row["status"] == "queued" else None
            return _row_to_summary(row, queue_position=pos)


def list_jobs(
    *,
    rfx_id: UUID | None = None,
    status: str | None = None,
    job_type: str | None = None,
    limit: int = 40,
) -> tuple[dict[str, int], list[JobSummary]]:
    """Return global queue counts and filtered job list with 1-based queue positions."""
    cap = max(1, min(limit, 150))
    where = ["j.deleted_at IS NULL"]
    params: list[Any] = []
    if rfx_id is not None:
        where.append("j.rfx_id = %s")
        params.append(rfx_id)
    if status and status.strip():
        where.append("j.status = %s")
        params.append(status.strip())
    if job_type and job_type.strip():
        where.append("j.job_type = %s")
        params.append(job_type.strip())

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            counts_where = "deleted_at IS NULL"
            counts_params: list[Any] = []
            if rfx_id is not None:
                counts_where += " AND rfx_id = %s"
                counts_params.append(rfx_id)
            cur.execute(
                f"SELECT status, COUNT(*) AS cnt FROM background_jobs WHERE {counts_where} GROUP BY status",
                counts_params,
            )
            counts = {"queued": 0, "running": 0, "succeeded": 0, "failed": 0, "cancelled": 0}
            for r in cur.fetchall():
                counts[str(r["status"])] = int(r["cnt"])

            cur.execute(
                """
                SELECT id, ROW_NUMBER() OVER (ORDER BY priority ASC, queued_at ASC, id ASC) AS pos
                FROM background_jobs
                WHERE status = 'queued' AND deleted_at IS NULL
                """
            )
            pos_map = {r["id"]: int(r["pos"]) for r in cur.fetchall()}

            cur.execute(
                f"""
                SELECT j.*, r.rfx_number
                FROM background_jobs j
                LEFT JOIN rfx r ON r.id = j.rfx_id
                WHERE {' AND '.join(where)}
                ORDER BY
                    CASE j.status WHEN 'running' THEN 1 WHEN 'queued' THEN 2 ELSE 3 END,
                    CASE WHEN j.status = 'queued' THEN j.priority ELSE 0 END ASC,
                    CASE WHEN j.status = 'queued' THEN j.queued_at END ASC,
                    j.queued_at DESC
                LIMIT %s
                """,
                [*params, cap],
            )
            items = [
                _row_to_summary(r, queue_position=pos_map.get(r["id"]) if r["status"] == "queued" else None)
                for r in cur.fetchall()
            ]
    return counts, items


def cancel_job(job_id: UUID) -> JobSummary:
    """Cancel a job strictly while it is still `queued`."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM background_jobs WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (job_id,))
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Job {job_id} not found")
            if row["status"] != "queued":
                raise JobConflictError(f"Cannot cancel job in state '{row['status']}'. Only queued jobs can be cancelled.")
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'cancelled', completed_at = NOW(), error_message = 'Cancelled by user'
                WHERE id = %s
                """,
                (job_id,),
            )
    return get_job(job_id)


def retry_job(job_id: UUID) -> JobSummary:
    """Re-queue a `failed` or `cancelled` job cleanly."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, max_attempts, attempt_count FROM background_jobs WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (job_id,))
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Job {job_id} not found")
            if row["status"] not in ("failed", "cancelled"):
                raise JobConflictError(f"Cannot retry job in state '{row['status']}'. Only failed or cancelled jobs can be retried.")
            new_max = max(int(row["max_attempts"]), int(row["attempt_count"]) + 1)
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'queued',
                    worker_id = NULL,
                    error_message = NULL,
                    result_jsonb = NULL,
                    started_at = NULL,
                    heartbeat_at = NULL,
                    completed_at = NULL,
                    queued_at = NOW(),
                    max_attempts = %s
                WHERE id = %s
                """,
                (new_max, job_id),
            )
    signal_workers()
    return get_job(job_id)


@dataclass
class _WorkerRuntime:
    worker_id: str
    state: Literal["idle", "busy", "stopped"] = "stopped"
    current_job_id: str | None = None
    current_job_type: str | None = None
    current_rfx_id: str | None = None
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    jobs_completed: int = 0
    jobs_failed: int = 0
    thread: threading.Thread | None = field(default=None, repr=False)


class WorkerPool:
    """Manages N (default: 2) daemon worker threads draining the PostgreSQL queue."""

    def __init__(self, concurrency: int = 2, poll_interval_seconds: float = 2.0, stale_lease_seconds: int = 300) -> None:
        self.concurrency = max(1, concurrency)
        self.poll_interval_seconds = max(0.1, poll_interval_seconds)
        self.stale_lease_seconds = max(30, stale_lease_seconds)
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._workers: list[_WorkerRuntime] = [
            _WorkerRuntime(worker_id=f"worker-{i + 1}") for i in range(self.concurrency)
        ]
        self._started = False

    def start(self) -> None:
        """Recover stale jobs and spawn all worker threads."""
        if self._started:
            return
        self._stop_event.clear()
        try:
            rec = recover_stale_jobs(self.stale_lease_seconds)
            if rec["requeued"] or rec["failed"]:
                logger.info("Recovered stale background jobs: %s", rec)
        except Exception as exc:
            logger.warning("Could not recover stale jobs on startup: %s", exc)

        self._started = True
        for rt in self._workers:
            rt.state = "idle"
            t = threading.Thread(target=self._run_loop, args=(rt,), name=rt.worker_id, daemon=True)
            rt.thread = t
            t.start()
        logger.info("Started background WorkerPool with %d worker(s)", self.concurrency)

    def stop(self, timeout: float = 5.0) -> None:
        """Signal all workers to stop and join threads gracefully."""
        if not self._started:
            return
        self._stop_event.set()
        _WAKE_EVENT.set()
        for rt in self._workers:
            if rt.thread is not None:
                rt.thread.join(timeout=timeout)
            with self._lock:
                rt.state = "stopped"
                rt.current_job_id = None
                rt.current_job_type = None
                rt.current_rfx_id = None
        self._started = False
        logger.info("Stopped background WorkerPool")

    def snapshot_workers(self) -> list[WorkerStatus]:
        """Return thread-safe live telemetry for each worker."""
        with self._lock:
            return [
                WorkerStatus(
                    worker_id=rt.worker_id,
                    state=rt.state,
                    current_job_id=rt.current_job_id,
                    current_job_type=rt.current_job_type,
                    current_rfx_id=rt.current_rfx_id,
                    started_at=rt.started_at,
                    last_heartbeat_at=rt.last_heartbeat_at,
                    jobs_completed=rt.jobs_completed,
                    jobs_failed=rt.jobs_failed,
                )
                for rt in self._workers
            ]

    def _run_heartbeat(self, job_id: UUID, rt: _WorkerRuntime, stop_hb: threading.Event) -> None:
        while not stop_hb.wait(30.0):
            try:
                touch_job_heartbeat(job_id, rt.worker_id)
                with self._lock:
                    rt.last_heartbeat_at = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                logger.warning("Heartbeat failed for job %s on %s: %s", job_id, rt.worker_id, exc)

    def _run_loop(self, rt: _WorkerRuntime) -> None:
        last_recovery = time.monotonic()
        while not self._stop_event.is_set():
            if rt.worker_id == "worker-1" and (time.monotonic() - last_recovery) >= 60.0:
                last_recovery = time.monotonic()
                try:
                    recover_stale_jobs(self.stale_lease_seconds)
                except Exception as exc:
                    logger.warning("Periodic stale-job recovery error: %s", exc)

            try:
                job = claim_next_job(rt.worker_id)
            except Exception as exc:
                logger.warning("Worker %s failed to claim job: %s", rt.worker_id, exc)
                self._stop_event.wait(self.poll_interval_seconds)
                continue

            if job is None:
                _WAKE_EVENT.wait(self.poll_interval_seconds)
                _WAKE_EVENT.clear()
                continue

            job_id: UUID = job["id"]
            job_type = str(job["job_type"])
            rfx_id: UUID | None = job.get("rfx_id")
            payload: dict[str, Any] = job.get("payload_jsonb") or {}
            now_iso = datetime.now(timezone.utc).isoformat()

            with self._lock:
                rt.state = "busy"
                rt.current_job_id = str(job_id)
                rt.current_job_type = job_type
                rt.current_rfx_id = str(rfx_id) if rfx_id else None
                rt.started_at = now_iso
                rt.last_heartbeat_at = now_iso

            stop_hb = threading.Event()
            hb_thread = threading.Thread(target=self._run_heartbeat, args=(job_id, rt, stop_hb), daemon=True)
            hb_thread.start()

            handler = _HANDLERS.get(job_type)
            try:
                if handler is None:
                    raise ValueError(f"No handler registered for job_type={job_type!r}")
                result = handler(payload, rfx_id)
                finish_job(job_id, status="succeeded", result=result)
                with self._lock:
                    rt.jobs_completed += 1
            except JobCancelledByStateError as exc:
                finish_job(job_id, status="cancelled", error_message=str(exc))
            except Exception as exc:
                logger.exception("Job %s (%s) failed on %s", job_id, job_type, rt.worker_id)
                finish_job(job_id, status="failed", error_message=str(exc))
                with self._lock:
                    rt.jobs_failed += 1
            finally:
                stop_hb.set()
                hb_thread.join(timeout=1.0)
                with self._lock:
                    rt.state = "idle"
                    rt.current_job_id = None
                    rt.current_job_type = None
                    rt.current_rfx_id = None
                    rt.started_at = None
                    rt.last_heartbeat_at = datetime.now(timezone.utc).isoformat()


_pool_instance: WorkerPool | None = None


def get_worker_pool() -> WorkerPool:
    """Return process-wide singleton WorkerPool configured from Settings."""
    global _pool_instance
    if _pool_instance is None:
        settings = get_settings()
        _pool_instance = WorkerPool(
            concurrency=settings.worker_concurrency,
            poll_interval_seconds=settings.worker_poll_interval_seconds,
            stale_lease_seconds=settings.worker_stale_lease_seconds,
        )
    return _pool_instance


def get_queue_snapshot(*, rfx_id: UUID | None = None, status: str | None = None, job_type: str | None = None, limit: int = 40) -> QueueSnapshot:
    """Return combined live worker status + PostgreSQL queue counts & job list."""
    settings = get_settings()
    pool = get_worker_pool()
    counts, jobs = list_jobs(rfx_id=rfx_id, status=status, job_type=job_type, limit=limit)
    return QueueSnapshot(
        enabled=settings.worker_enabled,
        concurrency=settings.worker_concurrency,
        workers=pool.snapshot_workers(),
        counts=counts,
        jobs=jobs,
    )
