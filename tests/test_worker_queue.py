"""Tests for the PostgreSQL-backed 2-worker queue system, API routes, and bulk decisions."""

from __future__ import annotations

import threading
import time
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.db.connection import get_conn
from backend.app.db.migrate import apply_schema
from backend.app.main import app
from backend.app.services import job_queue as jq
from backend.app.services.job_handlers import register_default_handlers


@pytest.fixture()
def temp_schema(monkeypatch):
    """Create an isolated PostgreSQL schema per test and drop it cleanly afterward."""
    schema = f"test_wq_{uuid4().hex[:10]}"
    settings = get_settings()
    monkeypatch.setattr(settings, "db_schema", schema)
    monkeypatch.setattr(settings, "worker_enabled", False)
    apply_schema()
    register_default_handlers()
    try:
        yield schema
    finally:
        with psycopg.connect(**settings.pg_conninfo(), autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_two_workers_enforce_concurrency_and_queue_pending(temp_schema):
    """With 2 workers and 5 jobs, max simultaneous running == 2 and extra jobs wait in queue."""
    active_lock = threading.Lock()
    active_now = 0
    max_active = 0
    seen_ids: list[str] = []

    def slow_handler(payload: dict[str, Any], _rfx_id):
        nonlocal active_now, max_active
        with active_lock:
            active_now += 1
            if active_now > max_active:
                max_active = active_now
            seen_ids.append(payload["tag"])
        time.sleep(0.35)
        with active_lock:
            active_now -= 1
        return {"ok": True, "tag": payload["tag"]}

    jq.register_job_handler("test_slow_queue", slow_handler)

    enqueued = []
    for i in range(5):
        job, replay = jq.enqueue_job("test_slow_queue", {"tag": f"task-{i}"}, priority=100)
        assert replay is False
        assert job.status == "queued"
        assert job.queue_position == i + 1
        enqueued.append(job)

    # Confirm idempotency key prevents duplicate enqueue
    dup, replay = jq.enqueue_job("test_slow_queue", {"tag": "dup"}, idempotency_key="idem-1")
    dup2, replay2 = jq.enqueue_job("test_slow_queue", {"tag": "dup"}, idempotency_key="idem-1")
    assert replay is False
    assert replay2 is True
    assert dup.id == dup2.id

    pool = jq.WorkerPool(concurrency=2, poll_interval_seconds=0.1, stale_lease_seconds=60)
    pool.start()
    try:
        deadline = time.time() + 15.0
        while time.time() < deadline:
            counts, _ = jq.list_jobs(status=None, limit=20)
            if counts["succeeded"] == 6:
                break
            time.sleep(0.1)
    finally:
        pool.stop()

    counts, jobs = jq.list_jobs(limit=20)
    assert counts["succeeded"] == 6
    assert counts["queued"] == 0
    assert counts["running"] == 0
    assert max_active == 2, f"Expected exactly 2 concurrent workers max, saw {max_active}"
    workers_used = {j.worker_id for j in jobs}
    assert workers_used == {"worker-1", "worker-2"}


def test_cancel_retry_and_stale_lease_recovery(temp_schema):
    """Cancel works on queued jobs only, retry re-queues failures, and stale running jobs recover."""
    should_fail = {"flag": True}

    def flaky_handler(_payload: dict[str, Any], _rfx_id):
        if should_fail["flag"]:
            raise RuntimeError("transient error")
        return {"recovered": True}

    jq.register_job_handler("test_flaky", flaky_handler)

    # 1. Cancel queued job
    j_cancel, _ = jq.enqueue_job("test_flaky", {})
    cancelled = jq.cancel_job(jq.UUID(j_cancel.id))
    assert cancelled.status == "cancelled"

    # 2. Failed job + retry
    j_fail, _ = jq.enqueue_job("test_flaky", {}, max_attempts=1)
    pool = jq.WorkerPool(concurrency=1, poll_interval_seconds=0.1)
    pool.start()
    try:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            cur = jq.get_job(jq.UUID(j_fail.id))
            if cur.status == "failed":
                break
            time.sleep(0.1)
    finally:
        pool.stop()

    failed = jq.get_job(jq.UUID(j_fail.id))
    assert failed.status == "failed"
    assert "transient error" in (failed.error_message or "")

    should_fail["flag"] = False
    retried = jq.retry_job(jq.UUID(j_fail.id))
    assert retried.status == "queued"

    pool2 = jq.WorkerPool(concurrency=1, poll_interval_seconds=0.1)
    pool2.start()
    try:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            cur = jq.get_job(jq.UUID(j_fail.id))
            if cur.status == "succeeded":
                break
            time.sleep(0.1)
    finally:
        pool2.stop()
    assert jq.get_job(jq.UUID(j_fail.id)).status == "succeeded"

    # 3. Stale lease recovery
    j_stale, _ = jq.enqueue_job("test_flaky", {}, max_attempts=2)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE background_jobs
                SET status = 'running', worker_id = 'dead-worker',
                    attempt_count = 1, heartbeat_at = NOW() - INTERVAL '10 minutes'
                WHERE id = %s
                """,
                (j_stale.id,),
            )
    rec = jq.recover_stale_jobs(stale_lease_seconds=60)
    assert rec["requeued"] == 1
    assert jq.get_job(jq.UUID(j_stale.id)).status == "queued"


def test_jobs_api_and_bulk_decision_auto_queue(temp_schema):
    """Verify /api/jobs endpoints and HTTP 202 auto-queue when >10 bulk decisions are submitted."""
    with TestClient(app) as client:
        r_workers = client.get("/api/jobs/workers")
        assert r_workers.status_code == 200
        body = r_workers.json()
        assert body["concurrency"] == 2
        assert len(body["workers"]) == 2

        # Create active RFx
        r_rfx = client.post("/api/rfx", json={"title": "Queue Test RFx"})
        assert r_rfx.status_code == 201
        rfx_id = r_rfx.json()["id"]

        # >10 bulk decisions automatically queue with HTTP 202
        decisions = [
            {"kind": "issues", "item_id": str(uuid4()), "action": "confirm", "rationale": "ok"}
            for _ in range(12)
        ]
        r_bulk = client.post(f"/api/rfx/{rfx_id}/agent/bulk-decide", json={"decisions": decisions})
        assert r_bulk.status_code == 202
        jb = r_bulk.json()
        assert jb["queued"] is True
        assert jb["queue_position"] == 1

        # Verify job appears in GET /api/jobs
        r_list = client.get(f"/api/jobs?rfx_id={rfx_id}")
        assert r_list.status_code == 200
        assert r_list.json()["counts"]["queued"] == 1

        # Cancel queued job via API
        r_cancel = client.post(f"/api/jobs/{jb['job_id']}/cancel")
        assert r_cancel.status_code == 200
        assert r_cancel.json()["status"] == "cancelled"

        # Cancelling again returns 409
        r_cancel2 = client.post(f"/api/jobs/{jb['job_id']}/cancel")
        assert r_cancel2.status_code == 409

        # Retry cancelled job returns queued
        r_retry = client.post(f"/api/jobs/{jb['job_id']}/retry")
        assert r_retry.status_code == 200
        assert r_retry.json()["status"] == "queued"

        # Decision-items endpoint works across all 4 kinds
        for kind in ("issues", "price_confirmations", "unanswered_questions", "pending_revisions"):
            r_di = client.get(f"/api/rfx/{rfx_id}/agent/decision-items?kind={kind}")
            assert r_di.status_code == 200
            assert r_di.json()["kind"] == kind

        # Review summary exposes summary_actions for bulk interactive UX
        r_sum = client.get(f"/api/rfx/{rfx_id}/agent/review-summary")
        assert r_sum.status_code == 200
        assert len(r_sum.json()["summary_actions"]) == 3
