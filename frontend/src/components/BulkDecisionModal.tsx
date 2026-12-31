import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, MessageSquare, X } from "lucide-react";
import { InlineSpinner, LoadingBanner } from "./LoadingState";

export type DecisionKind = "issues" | "price_confirmations" | "unanswered_questions" | "pending_revisions";

export interface DecisionRow {
  item_id: string;
  kind: DecisionKind;
  vendor_id: string | null;
  vendor_code: string;
  line_item_id: string | null;
  line_number: number | null;
  item_code: string | null;
  title: string;
  detail: string;
  current_value: string;
  status: string;
  inr_impact: string | null;
  default_action: string;
  allowed_actions: string[];
  raw_numeric?: string;
}

interface RowDraft {
  action: string;
  overrideValue: string;
  note: string;
}

export function BulkDecisionModal({
  rfxId,
  initialKind = "issues",
  initialIssueType,
  onClose,
  onSubmitted,
  onSendToAi,
}: {
  rfxId: string;
  initialKind?: DecisionKind;
  initialIssueType?: string | null;
  onClose: () => void;
  onSubmitted: (msg: string, isQueued: boolean) => void;
  onSendToAi: (prompt: string) => void;
}) {
  const [kind, setKind] = useState<DecisionKind>(initialKind);
  const [vendorFilter, setVendorFilter] = useState("");
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState<DecisionRow[]>([]);
  const [vendors, setVendors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [drafts, setDrafts] = useState<Record<string, RowDraft>>({});
  const [bulkAction, setBulkAction] = useState("confirm");
  const [bulkValue, setBulkValue] = useState("");
  const [bulkNote, setBulkNote] = useState("");
  const [aiFeedback, setAiFeedback] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadItems = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ kind, limit: "300" });
      if (vendorFilter) qs.set("vendor_code", vendorFilter);
      if (search.trim()) qs.set("search", search.trim());
      if (kind === "issues" && initialIssueType && kind === initialKind) {
        qs.set("issue_type", initialIssueType);
      }
      const res = await fetch(`/api/rfx/${rfxId}/agent/decision-items?${qs.toString()}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Failed to load items (${res.status})`);
      setRows(data.items || []);
      setVendors(data.vendors || []);
      setSelected({});
      setDrafts((prev) => {
        const next = { ...prev };
        for (const r of (data.items || []) as DecisionRow[]) {
          if (!next[r.item_id]) {
            next[r.item_id] = { action: r.default_action, overrideValue: r.raw_numeric || "", note: "" };
          }
        }
        return next;
      });
      setBulkAction(kind === "pending_revisions" ? "reject" : kind === "unanswered_questions" ? "draft_clarification" : "confirm");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load decision items");
    } finally {
      setLoading(false);
    }
  }, [rfxId, kind, vendorFilter, search, initialIssueType, initialKind]);

  useEffect(() => {
    void loadItems();
  }, [loadItems]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const selectedIds = useMemo(() => rows.filter((r) => selected[r.item_id]).map((r) => r.item_id), [rows, selected]);
  const allChecked = rows.length > 0 && selectedIds.length === rows.length;

  const applyToTargets = (ids: string[]) => {
    if (!ids.length) return;
    setDrafts((prev) => {
      const next = { ...prev };
      for (const id of ids) {
        next[id] = {
          action: bulkAction,
          overrideValue: bulkValue.trim() ? bulkValue.trim() : (next[id]?.overrideValue || ""),
          note: bulkNote.trim() ? bulkNote.trim() : (next[id]?.note || ""),
        };
      }
      return next;
    });
    setSelected((prev) => {
      const next = { ...prev };
      for (const id of ids) next[id] = true;
      return next;
    });
  };

  const handleSubmit = async () => {
    const targets = rows.filter((r) => selected[r.item_id]);
    if (!targets.length) {
      setError("Select at least one row to submit decisions.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const decisions = targets.map((r) => {
        const d = drafts[r.item_id] || { action: r.default_action, overrideValue: "", note: "" };
        return {
          kind: r.kind,
          item_id: r.item_id,
          action: d.action,
          rationale: d.note.trim() || bulkNote.trim() || `Bulk decision (${d.action})`,
          override_value: (d.action === "correct" || d.action === "set_assumption") && d.overrideValue.trim() ? d.overrideValue.trim() : null,
          override_text: (kind === "unanswered_questions" && (d.overrideValue.trim() || d.note.trim())) ? (d.overrideValue.trim() || d.note.trim()) : null,
        };
      });
      const res = await fetch(`/api/rfx/${rfxId}/agent/bulk-decide`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decisions }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Bulk submit failed (${res.status})`);
      if (data.queued) {
        onSubmitted(`Queued ${data.count} decision(s) on background workers (Queue #${data.queue_position ?? 1}).`, true);
      } else {
        onSubmitted(`Applied ${data.applied_count} decision(s)${data.error_count ? ` (${data.error_count} error)` : ""}${data.recalculated ? " · recalculated once" : ""}.`, false);
      }
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to submit decisions");
    } finally {
      setSubmitting(false);
    }
  };

  const handleAskAi = () => {
    const targets = rows.filter((r) => selected[r.item_id]);
    const instruction = aiFeedback.trim();
    if (!instruction) {
      setError("Type feedback or instructions to hand off to the AI Agent.");
      return;
    }
    const sample = (targets.length ? targets : rows).slice(0, 20).map((r) => `${r.item_code || r.title} (${r.vendor_code}: ${r.current_value})`).join("; ");
    const total = targets.length || rows.length;
    onSendToAi(
      `User decision/feedback for ${total} ${kind.replace(/_/g, " ")} item(s) [sample: ${sample}]:\n"${instruction}"\nPlease propose the exact actions (or ask for clarification) so I can confirm.`
    );
    onClose();
  };

  const actionOptions = kind === "pending_revisions"
    ? ["accept", "reject", "clarify", "ignore"]
    : kind === "unanswered_questions"
      ? ["confirm", "set_assumption", "draft_clarification", "dismiss"]
      : ["confirm", "correct", "set_assumption", "draft_clarification", "dismiss"];

  return (
    <div className="drawer-scrim" style={{ zIndex: 96, alignItems: "center", justifyContent: "center" }} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Bulk Decision Matrix"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(980px, 95vw)",
          maxHeight: "88vh",
          display: "flex",
          flexDirection: "column",
          background: "#ffffff",
          border: "1px solid var(--hairline-strong)",
          borderRadius: 4,
          overflow: "hidden",
          boxShadow: "var(--shadow-float)",
        }}
      >
        {/* Header */}
        <div className="drawer-header" style={{ padding: "14px 18px" }}>
          <div>
            <div className="eyebrow" style={{ color: "#c8f6f9" }}>Interactive Bulk &amp; Per-Item Decisions</div>
            <h3 style={{ margin: "3px 0 0", fontSize: 17, fontWeight: 500, color: "#ffffff" }}>
              Decide Items ({rows.length}) — {selectedIds.length} Selected
            </h3>
          </div>
          <button type="button" className="btn-ghost-dark" style={{ padding: "5px 9px" }} onClick={onClose}>
            <X size={13} /> Close
          </button>
        </div>

        {/* Kind Tabs + Search + Vendor */}
        <div style={{ padding: "10px 16px", borderBottom: "1px solid var(--hairline)", display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", background: "#f8fafc" }}>
          {([
            ["issues", "Open Issues"],
            ["price_confirmations", "Price Confirmations"],
            ["unanswered_questions", "Unanswered Questions"],
            ["pending_revisions", "Pending Revisions"],
          ] as [DecisionKind, string][]).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={`toggle-pill ${kind === k ? "active" : ""}`}
              onClick={() => setKind(k)}
            >
              {lbl}
            </button>
          ))}
          <div style={{ flex: 1 }} />
          <input
            type="text"
            placeholder="Search line / SKU / Q#…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ padding: "5px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12, width: 190 }}
          />
          <select
            className="btn-outline"
            value={vendorFilter}
            onChange={(e) => setVendorFilter(e.target.value)}
            style={{ textTransform: "none", fontSize: 11.5, padding: "5px 8px" }}
          >
            <option value="">All Vendors</option>
            {vendors.map((vc) => <option key={vc} value={vc}>Vendor {vc}</option>)}
          </select>
        </div>

        {/* Bulk Apply Bar */}
        <div style={{ padding: "8px 16px", borderBottom: "1px solid var(--hairline)", display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <span className="eyebrow" style={{ color: "var(--body-muted)" }}>Bulk Set:</span>
          <select
            className="btn-outline"
            value={bulkAction}
            onChange={(e) => setBulkAction(e.target.value)}
            style={{ textTransform: "none", fontSize: 11.5, padding: "4px 8px" }}
          >
            {actionOptions.map((a) => <option key={a} value={a}>{a.replace(/_/g, " ")}</option>)}
          </select>
          <input
            type="text"
            placeholder={kind === "unanswered_questions" ? "Answer / assumption text" : "Override price (optional)"}
            value={bulkValue}
            onChange={(e) => setBulkValue(e.target.value)}
            style={{ padding: "4px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 11.5, width: 170 }}
          />
          <input
            type="text"
            placeholder="Shared rationale / feedback note…"
            value={bulkNote}
            onChange={(e) => setBulkNote(e.target.value)}
            style={{ flex: 1, minWidth: 180, padding: "4px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 11.5 }}
          />
          <button type="button" className="btn-outline" style={{ fontSize: 10.5, padding: "4px 8px" }} disabled={!selectedIds.length} onClick={() => applyToTargets(selectedIds)}>
            Apply Selected ({selectedIds.length})
          </button>
          <button type="button" className="btn-outline" style={{ fontSize: 10.5, padding: "4px 8px" }} disabled={!rows.length} onClick={() => applyToTargets(rows.map((r) => r.item_id))}>
            Apply All ({rows.length})
          </button>
        </div>

        {error && (
          <div style={{ margin: "8px 16px 0", padding: "7px 10px", background: "#fee2e2", color: "#991b1b", borderRadius: 4, fontSize: 12 }}>
            {error}
          </div>
        )}

        {/* Scrollable Rows Table (built for 50+ items) */}
        <div style={{ flex: 1, overflow: "auto", padding: "8px 16px" }}>
          {loading ? (
            <LoadingBanner label="Loading decision items" detail="Reading live PostgreSQL records…" />
          ) : rows.length === 0 ? (
            <div style={{ padding: 24, textAlign: "center", fontSize: 12.5, color: "var(--body-muted)" }}>
              No matching items in this category.
            </div>
          ) : (
            <table className="comp-grid" style={{ fontSize: 11.5 }}>
              <thead>
                <tr>
                  <th style={{ width: 32 }}>
                    <input
                      type="checkbox"
                      checked={allChecked}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        const next: Record<string, boolean> = {};
                        if (checked) rows.forEach((r) => { next[r.item_id] = true; });
                        setSelected(next);
                      }}
                    />
                  </th>
                  <th>Item / Vendor</th>
                  <th>Current</th>
                  <th>INR Impact</th>
                  <th style={{ width: 150 }}>Decision</th>
                  <th style={{ width: 130 }}>{kind === "unanswered_questions" ? "Answer" : "Override ₹"}</th>
                  <th style={{ width: 180 }}>Note / Feedback</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const dr = drafts[r.item_id] || { action: r.default_action, overrideValue: r.raw_numeric || "", note: "" };
                  return (
                    <tr key={r.item_id} style={{ background: selected[r.item_id] ? "#f5f3ff" : undefined }}>
                      <td>
                        <input
                          type="checkbox"
                          checked={Boolean(selected[r.item_id])}
                          onChange={(e) => setSelected((prev) => ({ ...prev, [r.item_id]: e.target.checked }))}
                        />
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>{r.title}</div>
                        <div style={{ fontSize: 10.5, color: "var(--body-muted)", maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={r.detail}>
                          {r.detail}
                        </div>
                      </td>
                      <td className="mono">
                        {r.current_value}
                        <span className={`status-pill ${r.status === "blocker" || r.status === "ambiguous" ? "ambiguous" : r.status === "missing" || r.status === "material" ? "assumed" : "derived"}`} style={{ fontSize: 8.5, padding: "1px 4px", marginLeft: 4 }}>
                          {r.status}
                        </span>
                      </td>
                      <td className="mono">
                        {r.inr_impact && Number(r.inr_impact) > 0 ? `₹${Number(r.inr_impact).toLocaleString("en-IN")}` : "—"}
                      </td>
                      <td>
                        <select
                          className="btn-outline"
                          value={dr.action}
                          onChange={(e) => {
                            const val = e.target.value;
                            setSelected((prev) => ({ ...prev, [r.item_id]: true }));
                            setDrafts((prev) => ({ ...prev, [r.item_id]: { ...dr, action: val } }));
                          }}
                          style={{ textTransform: "none", fontSize: 11, padding: "3px 6px", width: "100%" }}
                        >
                          {r.allowed_actions.map((a) => (
                            <option key={a} value={a}>{a.replace(/_/g, " ")}</option>
                          ))}
                        </select>
                      </td>
                      <td>
                        <input
                          type="text"
                          value={dr.overrideValue}
                          disabled={r.kind === "pending_revisions"}
                          placeholder={kind === "unanswered_questions" ? "Text / value" : "e.g. 42.50"}
                          onChange={(e) => {
                            const val = e.target.value;
                            setSelected((prev) => ({ ...prev, [r.item_id]: true }));
                            setDrafts((prev) => ({ ...prev, [r.item_id]: { ...dr, overrideValue: val } }));
                          }}
                          style={{ width: "100%", padding: "3px 6px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 11 }}
                        />
                      </td>
                      <td>
                        <input
                          type="text"
                          value={dr.note}
                          placeholder="Reason / instruction"
                          onChange={(e) => {
                            const val = e.target.value;
                            setSelected((prev) => ({ ...prev, [r.item_id]: true }));
                            setDrafts((prev) => ({ ...prev, [r.item_id]: { ...dr, note: val } }));
                          }}
                          style={{ width: "100%", padding: "3px 6px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 11 }}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        {/* Footer: Direct Submit (auto-queues >10 items) + AI Feedback Redirect */}
        <div style={{ padding: "12px 16px", borderTop: "1px solid var(--hairline)", background: "#f8fafc", display: "grid", gap: 8 }}>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input
              type="text"
              value={aiFeedback}
              onChange={(e) => setAiFeedback(e.target.value)}
              placeholder="Or tell AI what to do instead (e.g. 'Ask vendor C for 3% off lines 1-20, mark rest as assumed at ₹45')…"
              style={{ flex: 1, padding: "6px 9px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12, background: "#ffffff" }}
            />
            <button type="button" className="btn-outline" onClick={handleAskAi}>
              <MessageSquare size={12} /> Ask AI with Feedback
            </button>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <span style={{ fontSize: 11, color: "var(--body-muted)" }}>
              {selectedIds.length > 10
                ? `${selectedIds.length} items will be queued onto the 2 background workers with one consolidated recalculation.`
                : "Logs every decision immutably and runs one consolidated recalculation."}
            </span>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="btn-outline" onClick={onClose}>Cancel</button>
              <button type="button" className="btn-primary" disabled={submitting || selectedIds.length === 0} onClick={() => void handleSubmit()}>
                {submitting ? <InlineSpinner size={12} /> : <Check size={12} />}
                Submit {selectedIds.length} Decision{selectedIds.length === 1 ? "" : "s"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
