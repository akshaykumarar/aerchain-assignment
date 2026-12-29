import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Play, Search, ShieldAlert, Upload } from "lucide-react";

interface SudoRfxItem {
  id: string;
  rfx_number: number;
  display_ref: string;
  title: string;
  category: string;
  buyer_company: string;
  status: string;
  derived_status: string;
  line_count: number;
  vendor_count: number;
  invites_sent: number;
  responses_received: number;
  open_material_issues: number;
  pending_revisions: number;
}

interface SudoVendor {
  id: string;
  vendor_code: string;
  name: string;
  response_status: string;
  qualification_status: string;
}

interface SudoExecutionLog {
  id: string;
  action_type: string;
  idempotency_key: string | null;
  status: string;
  result: Record<string, unknown>;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

interface ToastMsg {
  id: number;
  kind: "success" | "warning" | "error";
  text: string;
}

function makeKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `sudo-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function SudoPage() {
  const [search, setSearch] = useState("");
  const [rfxItems, setRfxItems] = useState<SudoRfxItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [vendors, setVendors] = useState<SudoVendor[]>([]);
  const [executions, setExecutions] = useState<SudoExecutionLog[]>([]);
  const [actionType, setActionType] = useState("full_reprocess");
  const [note, setNote] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [triggerKey, setTriggerKey] = useState(() => makeKey());
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);

  // Seller response ingestion via /sudo
  const [vendorId, setVendorId] = useState("");
  const [subject, setSubject] = useState("Revised Quotation Submission");
  const [bodyText, setBodyText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [ingesting, setIngesting] = useState(false);

  const [toasts, setToasts] = useState<ToastMsg[]>([]);

  const pushToast = useCallback((kind: ToastMsg["kind"], text: string) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev, { id, kind, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5500);
  }, []);

  const loadRfxList = useCallback(async (q: string) => {
    const qs = q.trim() ? `?search=${encodeURIComponent(q.trim())}` : "";
    const res = await fetch(`/api/sudo/rfx${qs}`);
    if (!res.ok) throw new Error(`Failed to load active RFx list (${res.status})`);
    const list: SudoRfxItem[] = await res.json();
    setRfxItems(list);
    return list;
  }, []);

  const loadSelectedDetails = useCallback(async (rfxId: string) => {
    const [vRes, eRes] = await Promise.all([
      fetch(`/api/sudo/rfx/${rfxId}/vendors`),
      fetch(`/api/sudo/rfx/${rfxId}/executions`),
    ]);
    if (vRes.ok) {
      const vs: SudoVendor[] = await vRes.json();
      setVendors(vs);
      if (vs.length > 0) setVendorId((prev) => (vs.some((v) => v.id === prev) ? prev : vs[0].id));
    }
    if (eRes.ok) {
      setExecutions(await eRes.json());
    }
  }, []);

  useEffect(() => {
    loadRfxList(search)
      .then((list) => {
        if (list.length > 0 && !selectedId) {
          setSelectedId(list[0].id);
        }
      })
      .catch((e) => pushToast("error", e instanceof Error ? e.message : "Failed to load RFx list"));
  }, [search, loadRfxList, pushToast, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    loadSelectedDetails(selectedId)
      .then(() => {
        const found = rfxItems.find((r) => r.id === selectedId);
        if (found) pushToast("success", `Loaded ${found.display_ref} (${found.derived_status}).`);
      })
      .catch((e) => pushToast("error", e instanceof Error ? e.message : "Failed to load RFx details"));
  }, [selectedId, loadSelectedDetails]);

  const selected = rfxItems.find((r) => r.id === selectedId) || null;

  const handleConfirmTrigger = async () => {
    if (!selected) return;
    setBusy(true);
    setLastError(null);
    setLastResult(null);
    try {
      const res = await fetch(`/api/sudo/rfx/${selected.id}/trigger`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": triggerKey,
        },
        body: JSON.stringify({ action_type: actionType, confirmed: true, note }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Trigger failed (${res.status})`);
      setConfirmOpen(false);
      setNote("");
      setTriggerKey(makeKey());
      setLastResult(JSON.stringify(data.result, null, 2));
      pushToast(
        data.idempotent_replay ? "warning" : "success",
        data.idempotent_replay
          ? `Idempotent replay detected for ${data.display_ref}; duplicate execution prevented.`
          : `${data.display_ref} · ${data.action_type} completed and persisted.`
      );
      await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id)]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Trigger failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleIngestResponse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !vendorId || (!file && !bodyText.trim())) {
      pushToast("warning", "Select a vendor and attach a file or enter message text.");
      return;
    }
    setIngesting(true);
    setLastError(null);
    try {
      const fd = new FormData();
      fd.append("vendor_id", vendorId);
      fd.append("subject", subject);
      fd.append("body_text", bodyText);
      fd.append("doc_kind", "quote");
      fd.append("run_extraction", "true");
      if (file) fd.append("file", file);
      const res = await fetch(`/api/rfx/${selected.id}/emails/reply-upload`, { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Ingestion failed (${res.status})`);
      setFile(null);
      setBodyText("");
      setLastResult(JSON.stringify(data, null, 2));
      if (data.is_duplicate) {
        pushToast("warning", `Duplicate submission detected for ${selected.display_ref}; linked without creating a duplicate.`);
      } else if (data.revision_id) {
        pushToast("success", `Revised quotation queued as Pending Buyer Review for ${selected.display_ref} (accepted quote preserved).`);
      } else {
        pushToast("success", `Seller response ingested for ${selected.display_ref} (v${data.version_num}).`);
      }
      await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id)]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Ingestion failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setIngesting(false);
    }
  };

  return (
    <div style={{ minHeight: "100vh", background: "#f8fafc" }}>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-mark">
            <span className="eyebrow" style={{ color: "#fbbf24" }}>INTERNAL OPS</span>
            <span>/sudo Operations Console</span>
          </div>
          <span className="badge-dark" style={{ color: "#fde68a" }}>Not Linked in Buyer Navigation</span>
        </div>
      </header>

      <main className="container" style={{ display: "grid", gap: 16 }}>
        <div className="section-card" style={{ display: "grid", gap: 12 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Active RFx Selector (RFx-Isolated)</div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <div style={{ position: "relative", minWidth: 260 }}>
              <Search size={13} style={{ position: "absolute", left: 10, top: 10, color: "var(--body-muted)" }} />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search RFx #1343 or title…"
                style={{ width: "100%", padding: "7px 10px 7px 30px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
              />
            </div>
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              style={{ flex: 1, minWidth: 280, padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#fff" }}
            >
              {rfxItems.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.display_ref} — {r.title} [{r.derived_status}]
                </option>
              ))}
            </select>
          </div>
          {selected && (
            <div className="mono" style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 11.5, paddingTop: 6, borderTop: "1px solid var(--hairline)" }}>
              <span><strong>{selected.display_ref}</strong></span>
              <span>Category: {selected.category}</span>
              <span>Status: <strong>{selected.derived_status}</strong></span>
              <span>Lines: {selected.line_count}</span>
              <span>Vendors: {selected.vendor_count}</span>
              <span>Responses: {selected.responses_received}</span>
              <span>Open Material Issues: {selected.open_material_issues}</span>
              <span>Pending Revisions: {selected.pending_revisions}</span>
            </div>
          )}
        </div>

        {selected && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16 }}>
            <div className="section-card" style={{ display: "grid", gap: 10 }}>
              <div className="eyebrow" style={{ color: "#9a3412" }}>Sudo Trigger (Real Backend Processing)</div>
              <select value={actionType} onChange={(e) => setActionType(e.target.value)} style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#fff" }}>
                <option value="full_reprocess">Full Reprocess (Recalc + Issue Sync + Award Refresh)</option>
                <option value="recalc_and_sync_issues">Recalculate Normalized Grid &amp; Sync Issues</option>
                <option value="refresh_award_memo">Refresh Award Scenarios &amp; Memo</option>
              </select>
              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Operator note (recorded in audit log)"
                style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
              />
              <button
                className="btn-primary"
                onClick={() => {
                  setTriggerKey(makeKey());
                  setConfirmOpen(true);
                }}
              >
                <Play size={12} /> Trigger Operation on {selected.display_ref}
              </button>
            </div>

            <form className="section-card" onSubmit={(e) => void handleIngestResponse(e)} style={{ display: "grid", gap: 10 }}>
              <div className="eyebrow" style={{ color: "#2e2689" }}>Ingest Seller Response / Revision (Non-Destructive)</div>
              <select value={vendorId} onChange={(e) => setVendorId(e.target.value)} style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#fff" }}>
                {vendors.map((v) => (
                  <option key={v.id} value={v.id}>
                    Vendor {v.vendor_code} — {v.name}
                  </option>
                ))}
              </select>
              <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <textarea
                rows={2}
                value={bodyText}
                onChange={(e) => setBodyText(e.target.value)}
                placeholder='Optional partial update text, e.g. "The price for line 12 is revised from ₹42 to ₹39 per piece."'
                style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5, fontFamily: "inherit" }}
              />
              <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} style={{ fontSize: 12 }} />
              <button className="btn-primary" type="submit" disabled={ingesting}>
                <Upload size={12} /> {ingesting ? "Ingesting…" : "Ingest Seller Submission"}
              </button>
            </form>
          </div>
        )}

        {lastError && (
          <div className="section-card" style={{ background: "#fee2e2", color: "#991b1b", fontSize: 12.5 }}>
            <strong>Error:</strong> {lastError}
          </div>
        )}

        {lastResult && (
          <div className="section-card">
            <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 6 }}>Latest Execution Output</div>
            <pre className="mono" style={{ fontSize: 11, maxHeight: 240, overflow: "auto", margin: 0, background: "#f8fafc", padding: 10, borderRadius: 4 }}>{lastResult}</pre>
          </div>
        )}

        <div className="section-card" style={{ overflowX: "auto" }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Persisted Execution History ({executions.length})</div>
          <table className="comp-grid" style={{ fontSize: 12 }}>
            <thead>
              <tr>
                <th>Time (UTC)</th>
                <th>Action</th>
                <th>Status</th>
                <th>Idempotency Key</th>
                <th>Error</th>
              </tr>
            </thead>
            <tbody>
              {executions.length === 0 && (
                <tr><td colSpan={5} style={{ color: "var(--body-muted)" }}>No /sudo executions recorded yet for this RFx.</td></tr>
              )}
              {executions.map((ex) => (
                <tr key={ex.id}>
                  <td className="mono">{ex.started_at.slice(0, 19).replace("T", " ")}</td>
                  <td className="mono">{ex.action_type}</td>
                  <td>
                    <span className="status-pill" style={{ background: ex.status === "succeeded" ? "#e4fbf7" : "#fee2e2", color: ex.status === "succeeded" ? "#065f46" : "#991b1b" }}>
                      {ex.status}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: 10.5 }}>{ex.idempotency_key || "—"}</td>
                  <td style={{ color: "#991b1b" }}>{ex.error_message || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </main>

      {confirmOpen && selected && (
        <div className="drawer-scrim" onClick={() => !busy && setConfirmOpen(false)}>
          <div className="section-card" style={{ width: 440, maxWidth: "92vw", margin: "auto", background: "#fff", boxShadow: "var(--shadow-float)" }} onClick={(e) => e.stopPropagation()}>
            <div className="eyebrow" style={{ color: "#9a3412" }}>Confirm /sudo Execution</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 17, fontWeight: 500 }}>
              Run {actionType} on {selected.display_ref}?
            </h3>
            <p style={{ fontSize: 12.5, color: "var(--body-muted)", margin: "0 0 12px" }}>
              This runs strictly on <strong>{selected.display_ref} — {selected.title}</strong> and persists execution results &amp; audit trail in PostgreSQL.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button className="btn-outline" disabled={busy} onClick={() => setConfirmOpen(false)}>Cancel</button>
              <button className="btn-primary" disabled={busy} onClick={() => void handleConfirmTrigger()}>
                {busy ? "Running…" : "Confirm Execute"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Backend-confirmed toast stack */}
      <div style={{ position: "fixed", right: 20, bottom: 20, display: "grid", gap: 8, zIndex: 100 }}>
        {toasts.map((t) => (
          <div
            key={t.id}
            style={{
              minWidth: 280,
              maxWidth: 420,
              padding: "10px 14px",
              borderRadius: 4,
              background: t.kind === "success" ? "#010120" : t.kind === "warning" ? "#fff6e0" : "#fee2e2",
              color: t.kind === "success" ? "#c8f6f9" : t.kind === "warning" ? "#9a3412" : "#991b1b",
              border: `1px solid ${t.kind === "success" ? "#313641" : t.kind === "warning" ? "#f59e0b" : "#ef4444"}`,
              boxShadow: "var(--shadow-float)",
              fontSize: 12.5,
              display: "flex",
              gap: 8,
              alignItems: "center",
            }}
          >
            {t.kind === "success" ? <CheckCircle2 size={14} /> : <ShieldAlert size={14} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
