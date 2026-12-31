import { useEffect, useState } from "react";
import { Check, CheckSquare, FileDiff, Mail, X } from "lucide-react";
import { InlineSpinner, LoadingBanner, SkeletonCard } from "./LoadingState";

interface DiffRow {
  line_item_id: string;
  line_number: number;
  item_code: string;
  description: string;
  annual_qty: string;
  change_type: "added" | "removed" | "modified_price" | "unchanged" | "missing" | "ambiguous";
  previous_raw: string | null;
  previous_unit_inr: string | null;
  previous_status: string;
  previous_evidence: string | null;
  new_raw: string | null;
  new_unit_inr: string | null;
  new_status: string;
  new_evidence: string | null;
  abs_diff_inr: string | null;
  pct_diff: string | null;
  line_inr_impact: string | null;
}

interface RevisionItem {
  id: string;
  vendor_code: string;
  vendor_name: string;
  prev_version_num: number | null;
  prev_filename: string | null;
  new_version_num: number | null;
  new_filename: string | null;
  revision_kind: string;
  status: string;
  summary: Record<string, number>;
  diff: DiffRow[];
  total_comparable_impact_inr: string | null;
  review_note: string;
  created_at: string;
}

export function RevisionReviewView({ rfxId, onMutated }: { rfxId: string; onMutated: () => Promise<void> }) {
  const [revisions, setRevisions] = useState<RevisionItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checkedLines, setCheckedLines] = useState<string[]>([]);
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async (initial = false) => {
    if (initial) setLoading(true);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/revisions`);
      if (res.ok) {
        const items: RevisionItem[] = await res.json();
        setRevisions(items);
        if (items.length > 0 && (!selectedId || !items.some((r) => r.id === selectedId))) {
          setSelectedId(items[0].id);
        }
      }
    } finally {
      if (initial) setLoading(false);
    }
  };

  useEffect(() => {
    void load(true);
  }, [rfxId]);

  const active = revisions.find((r) => r.id === selectedId) || null;
  const isPending = active && (active.status === "pending_review" || active.status === "clarification_requested");

  const toggleLine = (lid: string) => {
    setCheckedLines((prev) => (prev.includes(lid) ? prev.filter((x) => x !== lid) : [...prev, lid]));
  };

  const handleDecision = async (action: "accept" | "reject" | "partial_accept" | "clarify") => {
    if (!active) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/revisions/${active.id}/decide`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          rationale: rationale.trim() || `Buyer selected ${action}`,
          selected_line_item_ids: action === "partial_accept" ? checkedLines : [],
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Decision failed (${res.status})`);
      setMessage(
        action === "accept"
          ? "Revised quotation accepted. Previous version preserved as superseded; active comparisons recalculated."
          : action === "reject"
            ? "Revision rejected. Existing accepted quotation remains active."
            : action === "partial_accept"
              ? `Accepted ${checkedLines.length} selected change(s); unchanged lines preserved with original evidence.`
              : `Clarification draft saved to simulated outbox: ${data.draft_email?.subject || "Draft created"}.`
      );
      setRationale("");
      setCheckedLines([]);
      await load();
      await onMutated();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to apply revision decision");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="section-card" style={{ background: "#fff6e0", borderColor: "#f59e0b" }}>
        <div className="eyebrow" style={{ color: "#9a3412" }}>Immutable Quotation Revision Control</div>
        <div style={{ fontSize: 13, color: "#78350f", marginTop: 2 }}>
          Revised quotations and partial amendments never overwrite accepted quotes automatically. Both versions stay preserved side-by-side until explicit buyer approval.
        </div>
      </div>

      {message && <div className="section-card" style={{ background: "#e4fbf7", color: "#065f46", fontSize: 12.5 }}>{message}</div>}
      {error && <div className="section-card" style={{ background: "#fee2e2", color: "#991b1b", fontSize: 12.5 }}>{error}</div>}

      {loading ? (
        <div style={{ display: "grid", gap: 12 }}>
          <LoadingBanner label="Loading Quotation Revisions" detail="Checking pending re-quotes and side-by-side Decimal diffs…" />
          <SkeletonCard rows={4} />
        </div>
      ) : revisions.length === 0 ? (
        <div className="section-card" style={{ textAlign: "center", padding: "32px 16px", color: "var(--body-muted)" }}>
          <FileDiff size={24} style={{ marginBottom: 6 }} />
          <div style={{ fontSize: 13.5, fontWeight: 500 }}>No quotation revisions pending or recorded yet.</div>
          <div style={{ fontSize: 12, marginTop: 4 }}>Upload a revised quotation or partial amendment under Comms (Stubbed) to review diffs here before approval.</div>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 14 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {revisions.map((r) => (
              <button
                key={r.id}
                className={r.id === selectedId ? "btn-primary" : "btn-outline"}
                onClick={() => {
                  setSelectedId(r.id);
                  setCheckedLines([]);
                }}
              >
                Vendor {r.vendor_code} · v{r.prev_version_num ?? "?"}→v{r.new_version_num ?? "?"} ({r.status.replace(/_/g, " ")})
              </button>
            ))}
          </div>

          {active && (
            <div className="section-card" style={{ display: "grid", gap: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
                <div>
                  <div className="eyebrow" style={{ color: "var(--body-muted)" }}>
                    {active.revision_kind.replace(/_/g, " ").toUpperCase()} · Vendor {active.vendor_code} — {active.vendor_name}
                  </div>
                  <div className="mono" style={{ fontSize: 12, marginTop: 4 }}>
                    Prev Accepted: <strong>v{active.prev_version_num ?? "?"}</strong> ({active.prev_filename || "accepted"}) →
                    New Pending: <strong>v{active.new_version_num ?? "?"}</strong> ({active.new_filename || "submission"})
                  </div>
                </div>
                <div className="mono" style={{ fontSize: 12, textAlign: "right" }}>
                  <div>Comparable Impact: <strong>₹{Number(active.total_comparable_impact_inr || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong></div>
                  <div style={{ color: "var(--body-muted)", fontSize: 11 }}>
                    {active.summary.modified_price ?? 0} modified · {active.summary.added ?? 0} added · {active.summary.removed ?? 0} removed · {active.summary.duplicate_lines_flagged ?? 0} dup lines
                  </div>
                </div>
              </div>

              {isPending && (
                <div style={{ display: "grid", gap: 8, background: "#f8fafc", padding: 10, borderRadius: 4, border: "1px solid var(--hairline)" }}>
                  <input
                    type="text"
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    placeholder="Decision rationale (recorded in immutable decision log)"
                    style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
                  />
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <button className="btn-primary" disabled={busy} onClick={() => void handleDecision("accept")}>
                      <Check size={12} /> Accept Revised Quotation
                    </button>
                    <button className="btn-outline" disabled={busy || checkedLines.length === 0} onClick={() => void handleDecision("partial_accept")}>
                      <CheckSquare size={12} /> Accept Selected Changes ({checkedLines.length})
                    </button>
                    <button className="btn-outline" disabled={busy} onClick={() => void handleDecision("clarify")}>
                      <Mail size={12} /> Request Clarification
                    </button>
                    <button className="btn-outline" style={{ color: "#991b1b", borderColor: "#fecaca" }} disabled={busy} onClick={() => void handleDecision("reject")}>
                      <X size={12} /> Keep Existing Quotation
                    </button>
                  </div>
                </div>
              )}

              <div style={{ overflowX: "auto" }}>
                <table className="comp-grid" style={{ fontSize: 11.5 }}>
                  <thead>
                    <tr>
                      {isPending && <th style={{ width: 34 }}>Pick</th>}
                      <th>Line</th>
                      <th>Change</th>
                      <th>Previous Accepted</th>
                      <th>New Proposed</th>
                      <th>Diff (INR / %)</th>
                      <th>Annual Impact</th>
                    </tr>
                  </thead>
                  <tbody>
                    {active.diff.filter((d) => d.change_type !== "unchanged").map((d) => (
                      <tr key={d.line_item_id}>
                        {isPending && (
                          <td>
                            <input
                              type="checkbox"
                              checked={checkedLines.includes(d.line_item_id)}
                              onChange={() => toggleLine(d.line_item_id)}
                            />
                          </td>
                        )}
                        <td>
                          <span className="mono">#{d.line_number}</span> {d.description}
                        </td>
                        <td>
                          <span
                            className="status-pill"
                            style={{
                              background: d.change_type === "modified_price" ? "#fff6e0" : d.change_type === "added" ? "#e4fbf7" : "#fee2e2",
                              color: d.change_type === "modified_price" ? "#9a3412" : d.change_type === "added" ? "#065f46" : "#991b1b",
                            }}
                          >
                            {d.change_type.replace("_", " ")}
                          </span>
                        </td>
                        <td className="mono">
                          <div>{d.previous_unit_inr ? `₹${d.previous_unit_inr}` : "—"} ({d.previous_raw || "none"})</div>
                          {d.previous_evidence && <div style={{ fontSize: 9.5, color: "var(--body-muted)" }}>{d.previous_evidence.slice(0, 70)}</div>}
                        </td>
                        <td className="mono">
                          <div>{d.new_unit_inr ? `₹${d.new_unit_inr}` : "—"} ({d.new_raw || "none"})</div>
                          {d.new_evidence && <div style={{ fontSize: 9.5, color: "var(--body-muted)" }}>{d.new_evidence.slice(0, 70)}</div>}
                        </td>
                        <td className="mono">
                          {d.abs_diff_inr ? `${Number(d.abs_diff_inr) > 0 ? "+" : ""}₹${d.abs_diff_inr} (${d.pct_diff}%)` : "—"}
                        </td>
                        <td className="mono">
                          {d.line_inr_impact ? `₹${Number(d.line_inr_impact).toLocaleString("en-IN")}` : "—"}
                        </td>
                      </tr>
                    ))}
                    {active.diff.filter((d) => d.change_type !== "unchanged").length === 0 && (
                      <tr><td colSpan={isPending ? 7 : 6} style={{ color: "var(--body-muted)" }}>All matched line prices are unchanged between versions.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
