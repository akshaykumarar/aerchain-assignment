import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Mail, RefreshCw, ShieldAlert, History } from "lucide-react";
import { fetchDecisions, fetchIssues, resolveIssue, syncIssues } from "../api/client";
import { InlineSpinner, LoadingBanner, SkeletonGrid, SkeletonTable } from "./LoadingState";
import type { DecisionLogItem, IssueItem, IssuesResponse } from "../types/phase4";

function formatInrCompact(val: string | null): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return val;
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  if (abs >= 10000000) return `${sign}₹${(abs / 10000000).toFixed(2)} Cr`;
  if (abs >= 100000) return `${sign}₹${(abs / 100000).toFixed(2)} L`;
  return `${sign}₹${abs.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export function IssuesView({
  rfxId,
  onMutated,
  onOpenSuppliers,
}: {
  rfxId: string;
  onMutated: () => Promise<void>;
  onOpenSuppliers?: () => void;
}) {
  const [data, setData] = useState<IssuesResponse | null>(null);
  const [decisions, setDecisions] = useState<DecisionLogItem[]>([]);
  const [subTab, setSubTab] = useState<"queue" | "log">("queue");
  const [sevFilter, setSevFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("open");
  const [selected, setSelected] = useState<IssueItem | null>(null);
  const [actionType, setActionType] = useState<string>("confirm");
  const [overrideType, setOverrideType] = useState<string>("pack_size");
  const [overrideValue, setOverrideValue] = useState<string>("");
  const [rationale, setRationale] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [draftResult, setDraftResult] = useState<{ subject: string; body_text: string } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = async (initial = false) => {
    if (initial) setLoading(true);
    try {
      const [iss, decs] = await Promise.all([fetchIssues(rfxId), fetchDecisions(rfxId)]);
      setData(iss);
      setDecisions(decs);
      if (!selected && iss.issues.length > 0) setSelected(iss.issues[0]);
      else if (selected) {
        const updated = iss.issues.find((x) => x.id === selected.id) || iss.issues[0] || null;
        setSelected(updated);
      }
    } finally {
      if (initial) setLoading(false);
    }
  };

  useEffect(() => {
    setSelected(null);
    void loadAll(true);
  }, [rfxId]);

  const filtered = useMemo(() => {
    if (!data) return [];
    return data.issues.filter((i) => {
      if (sevFilter !== "all" && i.severity !== sevFilter) return false;
      if (statusFilter === "open" && i.status !== "open") return false;
      if (statusFilter === "resolved" && i.status === "open") return false;
      return true;
    });
  }, [data, sevFilter, statusFilter]);

  const handleSelect = (item: IssueItem) => {
    setSelected(item);
    setDraftResult(null);
    setMsg(null);
    setRationale("");
    setOverrideValue("");
    if (item.issue_type === "unit_ambiguity") {
      setActionType("set_assumption");
      setOverrideType("pack_size");
    } else if (item.issue_type === "freight_unknown") {
      setActionType("set_assumption");
      setOverrideType("freight_per_piece_inr");
    } else if (item.issue_type === "ambiguous_spec") {
      setActionType("confirm");
    } else {
      setActionType("draft_clarification");
    }
  };

  const handleResolve = async () => {
    if (!selected || rationale.trim().length < 3) {
      setMsg("Please enter a short rationale (logged immutably).");
      return;
    }
    setBusy(true);
    setMsg(null);
    setDraftResult(null);
    try {
      const needsOverride = actionType === "correct" || actionType === "set_assumption";
      const res = await resolveIssue(rfxId, selected.id, {
        action_type: actionType,
        rationale: rationale.trim(),
        override_type: needsOverride ? overrideType : null,
        override_value: needsOverride && overrideValue ? overrideValue : null,
        send_stub_email: actionType === "draft_clarification",
      });
      if (res.draft_email) setDraftResult(res.draft_email);
      setMsg(`Logged immutable decision (${res.decision_id.slice(0, 8)}…) · status → ${res.issue_status}.`);
      setRationale("");
      await loadAll();
      await onMutated();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Resolution failed");
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) {
    return (
      <div style={{ display: "grid", gap: 14 }}>
        <LoadingBanner label="Loading Issues & Decision Log" detail="Fetching open discrepancies ranked by ₹ at stake and immutable audit history…" />
        <SkeletonGrid count={4} minWidth={200} />
        <SkeletonTable rows={6} cols={5} />
      </div>
    );
  }

  return (
    <div>
      {data && (
        <div className="kpi-grid">
          <div className="kpi-tile mint">
            <div className="eyebrow">Open Exposure (Blocker + Material)</div>
            <div className="kpi-value mono">{formatInrCompact(data.kpis.inr_at_stake)}</div>
            <div className="kpi-meta">Ranked by estimated ₹ at stake</div>
          </div>
          <div className="kpi-tile">
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Open Blockers</div>
            <div className="kpi-value mono" style={{ color: "#991b1b" }}>{data.kpis.open_blockers}</div>
            <div className="kpi-meta">Trigger PROVISIONAL award gate</div>
          </div>
          <div className="kpi-tile">
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Open Material Issues</div>
            <div className="kpi-value mono">{data.kpis.open_material}</div>
            <div className="kpi-meta">Freight, missing lines, FX, discounts, RSC</div>
          </div>
          <div className="kpi-tile">
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Immutable Decisions</div>
            <div className="kpi-value mono">{decisions.length}</div>
            <div className="kpi-meta">PostgreSQL trigger-protected audit log</div>
          </div>
        </div>
      )}

      <div className="toolbar">
        <div className="toggle-rail">
          <button className={`toggle-pill ${subTab === "queue" ? "active" : ""}`} onClick={() => setSubTab("queue")}>
            Issues Queue ({filtered.length})
          </button>
          <button className={`toggle-pill ${subTab === "log" ? "active" : ""}`} onClick={() => setSubTab("log")}>
            <History size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} />
            Decision Log ({decisions.length})
          </button>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {subTab === "queue" && (
            <>
              <select className="btn-outline" value={sevFilter} onChange={(e) => setSevFilter(e.target.value)}>
                <option value="all">All Severities</option>
                <option value="blocker">Blocker</option>
                <option value="material">Material</option>
                <option value="info">Info</option>
              </select>
              <select className="btn-outline" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="open">Open Only</option>
                <option value="resolved">Resolved Only</option>
                <option value="all">All Statuses</option>
              </select>
            </>
          )}
          <button
            className="btn-outline"
            disabled={syncing}
            onClick={async () => {
              setSyncing(true);
              try {
                await syncIssues(rfxId);
                await loadAll();
              } finally {
                setSyncing(false);
              }
            }}
          >
            {syncing ? <InlineSpinner size={12} /> : <RefreshCw size={12} />} {syncing ? "Refreshing…" : "Refresh Queue"}
          </button>
        </div>
      </div>

      {subTab === "queue" ? (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(340px, 1.05fr) minmax(360px, 1fr)", gap: 14, alignItems: "start" }}>
          <div className="section-card" style={{ padding: 0, maxHeight: "68vh", overflowY: "auto" }}>
            {filtered.length === 0 && (
              <div style={{ padding: 20, color: "var(--body-muted)" }}>No issues match the selected filters.</div>
            )}
            {filtered.map((item) => {
              const isActive = selected?.id === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => handleSelect(item)}
                  style={{
                    width: "100%",
                    textAlign: "left",
                    border: "none",
                    borderBottom: "1px solid var(--hairline)",
                    borderLeft: isActive ? "3px solid #000000" : "3px solid transparent",
                    background: isActive ? "#f4f4f5" : "#ffffff",
                    padding: "12px 14px",
                    cursor: "pointer",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <span className={`status-pill ${item.severity === "blocker" ? "missing" : item.severity === "material" ? "ambiguous" : "stated"}`}>
                      {item.severity === "blocker" && <ShieldAlert size={10} />}
                      {item.severity}
                    </span>
                    <span className="mono" style={{ fontSize: 12, fontWeight: 500 }}>
                      {item.inr_impact && Number(item.inr_impact) > 0 ? formatInrCompact(item.inr_impact) : "—"}
                    </span>
                  </div>
                  <div style={{ fontWeight: 500, fontSize: 13, marginTop: 6 }}>{item.title}</div>
                  <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 3 }}>
                    {item.issue_type} · status: {item.status}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="section-card" style={{ position: "sticky", top: 72 }}>
            {!selected ? (
              <div style={{ color: "var(--body-muted)" }}>Select an issue on the left to review and resolve.</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span className="eyebrow" style={{ color: "var(--body-muted)" }}>
                      {selected.vendor_name || "RFx Level"} {selected.line_number ? `· Line #${selected.line_number}` : ""}
                    </span>
                    <span className={`status-pill ${selected.severity === "blocker" ? "missing" : selected.severity === "material" ? "ambiguous" : "stated"}`}>
                      {selected.severity}
                    </span>
                  </div>
                  <h3 style={{ margin: "6px 0", fontSize: 17, fontWeight: 500 }}>{selected.title}</h3>
                  <p style={{ margin: 0, fontSize: 13, color: "#27272a" }}>{selected.description}</p>
                  <div className="mono" style={{ fontSize: 11, color: "#854d0e", background: "#fff6e0", padding: "6px 8px", borderRadius: 4, marginTop: 8 }}>
                    INR at stake: <strong>{selected.inr_impact ? formatInrCompact(selected.inr_impact) : "Unquantified"}</strong> · {selected.impact_basis}
                  </div>
                </div>

                <div style={{ borderTop: "1px solid var(--hairline)", paddingTop: 12 }}>
                  <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Buyer Resolution Action</div>
                  <div className="toggle-rail" style={{ flexWrap: "wrap", width: "100%" }}>
                    {[
                      ["confirm", "Confirm"],
                      ["correct", "Correct"],
                      ["set_assumption", "Assume"],
                      ["draft_clarification", "Clarify Email"],
                      ["dismiss", "Dismiss"],
                    ].map(([val, lbl]) => (
                      <button
                        key={val}
                        className={`toggle-pill ${actionType === val ? "active" : ""}`}
                        onClick={() => setActionType(val)}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>

                  {(actionType === "correct" || actionType === "set_assumption") && (
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
                      <select className="btn-outline" value={overrideType} onChange={(e) => setOverrideType(e.target.value)}>
                        <option value="pack_size">Pieces per bundle/pack</option>
                        <option value="freight_per_piece_inr">Freight (INR / pc)</option>
                        <option value="unit_price_inr_pc">Unit Price (INR / pc)</option>
                        <option value="weight_kg">Box Weight (kg / pc)</option>
                        <option value="spec_accepted">Accept alternate spec</option>
                      </select>
                      <input
                        type="number"
                        step="0.01"
                        placeholder="Numeric value"
                        value={overrideValue}
                        onChange={(e) => setOverrideValue(e.target.value)}
                        style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 10px", fontFamily: "var(--font-mono)", fontSize: 12 }}
                      />
                    </div>
                  )}

                  <textarea
                    rows={3}
                    placeholder="Required audit rationale (stored immutably in PostgreSQL decisions)…"
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    style={{
                      width: "100%",
                      marginTop: 10,
                      border: "1px solid var(--hairline-strong)",
                      borderRadius: 4,
                      padding: 8,
                      fontFamily: "var(--font-sans)",
                      fontSize: 13,
                    }}
                  />
                  <button className="btn-primary" style={{ marginTop: 10 }} disabled={busy} onClick={handleResolve}>
                    {busy ? <InlineSpinner size={12} /> : actionType === "draft_clarification" ? <Mail size={12} /> : <CheckCircle2 size={12} />}
                    {busy ? "Processing…" : actionType === "draft_clarification" ? "Draft Clarification Email (OpenAI)" : "Record Decision & Recalculate"}
                  </button>
                  {msg && <div className="mono" style={{ fontSize: 11, marginTop: 8, color: "#065f46" }}>{msg}</div>}
                  {draftResult && (
                    <div className="section-card" style={{ marginTop: 10, background: "#f8fafc" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <div className="eyebrow" style={{ color: "#2e2689" }}>Saved to Stubbed Outbox · Subject: {draftResult.subject}</div>
                        {onOpenSuppliers && (
                          <button type="button" className="btn-outline" style={{ fontSize: 11, padding: "3px 8px" }} onClick={onOpenSuppliers}>
                            <Mail size={11} /> Open Outbox / Send Follow-Up
                          </button>
                        )}
                      </div>
                      <pre style={{ whiteSpace: "pre-wrap", fontSize: 12, fontFamily: "var(--font-sans)", margin: "8px 0 0" }}>
                        {draftResult.body_text}
                      </pre>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="grid-shell" style={{ overflowX: "auto" }}>
          <table className="comp-grid" style={{ tableLayout: "fixed", width: "100%", minWidth: 820 }}>
            <thead>
              <tr>
                <th style={{ width: 145 }}>Timestamp</th>
                <th style={{ width: 135 }}>Action</th>
                <th style={{ width: 190 }}>Issue / Target</th>
                <th style={{ width: 210 }}>Old → New</th>
                <th>Rationale</th>
              </tr>
            </thead>
            <tbody>
              {decisions.length === 0 && (
                <tr><td colSpan={5} style={{ padding: 20, color: "var(--body-muted)" }}>No buyer decisions recorded yet.</td></tr>
              )}
              {decisions.map((d) => (
                <tr key={d.id}>
                  <td className="mono" style={{ fontSize: 11 }}>{new Date(d.created_at).toLocaleString()}</td>
                  <td><span className="status-pill buyer_confirmed">{d.action_type}</span></td>
                  <td style={{ overflowWrap: "anywhere" }}>{d.issue_title || d.target_table}</td>
                  <td className="mono" style={{ fontSize: 10.5, overflowWrap: "anywhere" }}>
                    {JSON.stringify(d.previous_value)} → {JSON.stringify(d.new_value)}
                  </td>
                  <td style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{d.rationale}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
