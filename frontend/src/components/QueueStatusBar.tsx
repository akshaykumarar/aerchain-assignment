import { useCallback, useEffect, useState } from "react";
import { Activity, CheckCircle2, Clock, RefreshCw, RotateCcw, X, XCircle } from "lucide-react";
import { InlineSpinner } from "./LoadingState";

export interface WorkerStatus {
  worker_id: string;
  state: "idle" | "busy" | "stopped";
  current_job_id: string | null;
  current_job_type: string | null;
  current_rfx_id: string | null;
  started_at: string | null;
  last_heartbeat_at: string | null;
  jobs_completed: number;
  jobs_failed: number;
}

export interface JobSummary {
  id: string;
  rfx_id: string | null;
  rfx_number: number | null;
  display_ref: string | null;
  job_type: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  priority: number;
  queue_position: number | null;
  worker_id: string | null;
  attempt_count: number;
  max_attempts: number;
  requested_by: string;
  error_message: string | null;
  queued_at: string;
  started_at: string | null;
  completed_at: string | null;
  payload: Record<string, unknown>;
}

export interface QueueSnapshot {
  enabled: boolean;
  concurrency: number;
  workers: WorkerStatus[];
  counts: Record<string, number>;
  jobs: JobSummary[];
}

export function QueueStatusBar({ rfxId }: { rfxId?: string | null }) {
  const [open, setOpen] = useState(false);
  const [snap, setSnap] = useState<QueueSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const qs = rfxId && !open ? `?rfx_id=${encodeURIComponent(rfxId)}&limit=15` : "?limit=40";
      const res = await fetch(`/api/jobs${qs}`);
      if (!res.ok) {
        setError(res.status === 404 ? "Restart :8000 for /api/jobs" : `Queue API (${res.status})`);
        return;
      }
      const data: QueueSnapshot = await res.json();
      setSnap(data);
      setError(null);
    } catch {
      setError("Queue offline");
    }
  }, [rfxId, open]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const hasActive = Boolean(snap && ((snap.counts.queued || 0) > 0 || (snap.counts.running || 0) > 0));
    const ms = open || hasActive ? 3000 : 12000;
    const id = window.setInterval(() => {
      void load();
    }, ms);
    return () => window.clearInterval(id);
  }, [load, open, snap]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const handleCancel = async (jobId: string) => {
    setBusyJobId(jobId);
    try {
      const res = await fetch(`/api/jobs/${jobId}/cancel`, { method: "POST" });
      if (!res.ok) {
        const d = await res.json().catch(() => null);
        setError(d?.detail || `Cancel failed (${res.status})`);
      }
      await load();
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRetry = async (jobId: string) => {
    setBusyJobId(jobId);
    try {
      const res = await fetch(`/api/jobs/${jobId}/retry`, { method: "POST" });
      if (!res.ok) {
        const d = await res.json().catch(() => null);
        setError(d?.detail || `Retry failed (${res.status})`);
      }
      await load();
    } finally {
      setBusyJobId(null);
    }
  };

  const busyCount = snap ? snap.workers.filter((w) => w.state === "busy").length : 0;
  const queuedCount = snap?.counts.queued || 0;
  const failedCount = snap?.counts.failed || 0;
  const totalWorkers = snap?.concurrency ?? 2;

  return (
    <>
      <button
        type="button"
        className="badge-dark"
        onClick={() => {
          setOpen(true);
          void load();
        }}
        title="Inspect background workers and pending task queue"
        style={{
          cursor: "pointer",
          display: "inline-flex",
          alignItems: "center",
          gap: 5,
          color: failedCount > 0 ? "#fca5a5" : queuedCount > 0 || busyCount > 0 ? "#fcd34d" : "#c8f6f9",
        }}
      >
        {busyCount > 0 ? <InlineSpinner size={10} /> : <Activity size={11} />}
        <span>
          W:{busyCount}/{totalWorkers} · Q:{queuedCount}
        </span>
      </button>

      {open && (
        <div className="drawer-scrim" style={{ zIndex: 95 }} onClick={() => setOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Workers & Pending Task Queue"
            onClick={(e) => e.stopPropagation()}
            style={{
              position: "fixed",
              top: 0,
              right: 0,
              bottom: 0,
              width: "min(520px, 95vw)",
              background: "#ffffff",
              borderLeft: "1px solid var(--hairline-strong)",
              display: "flex",
              flexDirection: "column",
              boxShadow: "var(--shadow-float)",
            }}
          >
            <div className="drawer-header" style={{ padding: "14px 16px" }}>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9" }}>PostgreSQL Queue</div>
                <h3 style={{ margin: "3px 0 0", fontSize: 16, fontWeight: 500, color: "#ffffff" }}>
                  Workers ({totalWorkers}) &amp; Task Queue
                </h3>
              </div>
              <div style={{ display: "flex", gap: 6 }}>
                <button type="button" className="btn-ghost-dark" style={{ padding: "5px 8px" }} onClick={() => void load()} title="Refresh queue">
                  <RefreshCw size={12} />
                </button>
                <button type="button" className="btn-ghost-dark" style={{ padding: "5px 9px" }} onClick={() => setOpen(false)}>
                  <X size={13} /> Close
                </button>
              </div>
            </div>

            <div style={{ padding: 16, overflowY: "auto", display: "grid", gap: 14 }}>
              {error && (
                <div style={{ padding: "8px 10px", background: "#fee2e2", color: "#991b1b", borderRadius: 4, fontSize: 12 }}>
                  {error}
                </div>
              )}

              {/* 2 Workers Status Strip */}
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
                {(snap?.workers || []).map((w) => {
                  const isBusy = w.state === "busy";
                  return (
                    <div
                      key={w.worker_id}
                      className="section-card"
                      style={{
                        padding: 12,
                        borderLeft: `3px solid ${isBusy ? "#f59e0b" : w.state === "idle" ? "#10b981" : "#94a3b8"}`,
                        background: isBusy ? "#fffbeb" : "#f8fafc",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>{w.worker_id}</span>
                        <span className={`status-pill ${isBusy ? "assumed" : w.state === "idle" ? "buyer_confirmed" : "missing"}`} style={{ fontSize: 9.5, padding: "1px 6px" }}>
                          {isBusy ? "Busy" : w.state === "idle" ? "Idle" : "Stopped"}
                        </span>
                      </div>
                      <div style={{ fontSize: 11.5, color: "var(--body-muted)", marginTop: 6 }}>
                        {isBusy ? (
                          <span>Running <strong>{w.current_job_type?.replace(/_/g, " ")}</strong></span>
                        ) : (
                          <span>Ready for next queued task</span>
                        )}
                      </div>
                      <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 6 }}>
                        Done: {w.jobs_completed} · Failed: {w.jobs_failed}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Counts Summary */}
              {snap && (
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <span className="status-pill derived">Queued: {snap.counts.queued || 0}</span>
                  <span className="status-pill assumed">Running: {snap.counts.running || 0}</span>
                  <span className="status-pill buyer_confirmed">Succeeded: {snap.counts.succeeded || 0}</span>
                  <span className="status-pill ambiguous">Failed: {snap.counts.failed || 0}</span>
                  <span className="status-pill missing">Cancelled: {snap.counts.cancelled || 0}</span>
                </div>
              )}

              {/* Jobs List */}
              <div style={{ display: "grid", gap: 8 }}>
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>
                  Queue &amp; Recent Tasks ({snap?.jobs.length || 0})
                </div>
                {(!snap || snap.jobs.length === 0) ? (
                  <div className="section-card" style={{ padding: 14, fontSize: 12, color: "var(--body-muted)", textAlign: "center" }}>
                    Queue is empty. Uploads, re-ingests, large bulk decisions (&gt;10 items), and background triggers appear here.
                  </div>
                ) : (
                  snap.jobs.map((job) => {
                    const stPill =
                      job.status === "succeeded" ? "buyer_confirmed"
                        : job.status === "failed" ? "ambiguous"
                          : job.status === "running" ? "assumed"
                            : job.status === "queued" ? "derived"
                              : "missing";
                    return (
                      <div key={job.id} className="section-card" style={{ padding: "10px 12px", display: "grid", gap: 5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                            <span className={`status-pill ${stPill}`} style={{ fontSize: 9.5, padding: "1px 6px" }}>
                              {job.status === "queued" && <Clock size={10} />}
                              {job.status === "running" && <InlineSpinner size={9} />}
                              {job.status === "succeeded" && <CheckCircle2 size={10} />}
                              {job.status === "failed" && <XCircle size={10} />}
                              {job.status}{job.queue_position ? ` #${job.queue_position}` : ""}
                            </span>
                            <span style={{ fontSize: 12, fontWeight: 500 }}>
                              {job.job_type.replace(/_/g, " ")}
                            </span>
                            {job.display_ref && (
                              <span className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                                {job.display_ref}
                              </span>
                            )}
                          </div>
                          <div style={{ display: "flex", gap: 4 }}>
                            {job.status === "queued" && (
                              <button
                                type="button"
                                className="btn-outline"
                                style={{ padding: "2px 7px", fontSize: 10 }}
                                disabled={busyJobId === job.id}
                                onClick={() => void handleCancel(job.id)}
                              >
                                Cancel
                              </button>
                            )}
                            {(job.status === "failed" || job.status === "cancelled") && (
                              <button
                                type="button"
                                className="btn-outline"
                                style={{ padding: "2px 7px", fontSize: 10 }}
                                disabled={busyJobId === job.id}
                                onClick={() => void handleRetry(job.id)}
                              >
                                <RotateCcw size={10} /> Retry
                              </button>
                            )}
                          </div>
                        </div>
                        <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                          {job.worker_id ? `Worker: ${job.worker_id}` : "Waiting in queue"} · Attempt {job.attempt_count}/{job.max_attempts} · Queued {new Date(job.queued_at).toLocaleTimeString()}
                        </div>
                        {job.error_message && (
                          <div style={{ fontSize: 11, color: "#991b1b", background: "#fef2f2", padding: "5px 8px", borderRadius: 4 }}>
                            {job.error_message}
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
