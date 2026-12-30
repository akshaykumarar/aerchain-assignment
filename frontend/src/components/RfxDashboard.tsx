import { useState } from "react";
import { ArchiveRestore, ArrowRight, Plus, Search, ShieldAlert, Trash2 } from "lucide-react";
import { createRfx, restoreRfx, softDeleteRfx, type RfxSummary } from "../api/client";

interface RfxDashboardProps {
  mode: "active" | "deleted";
  activeItems: RfxSummary[];
  deletedItems: RfxSummary[];
  loading: boolean;
  error: string | null;
  search: string;
  onSearchChange: (q: string) => void;
  onOpenRfx: (id: string) => void;
  onSwitchMode: (mode: "active" | "deleted") => void;
  onChanged: (message?: string) => Promise<void>;
}

function formatDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }
  return `idem-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export function RfxDashboard({
  mode,
  activeItems,
  deletedItems,
  loading,
  error,
  search,
  onSearchChange,
  onOpenRfx,
  onSwitchMode,
  onChanged,
}: RfxDashboardProps) {
  const [deleteTarget, setDeleteTarget] = useState<RfxSummary | null>(null);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteReason, setDeleteReason] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [restoreTarget, setRestoreTarget] = useState<RfxSummary | null>(null);
  const [restoreReason, setRestoreReason] = useState("");
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCompany, setNewCompany] = useState("");
  const [newCategory, setNewCategory] = useState("Corrugated Packaging");
  const [newBuyerState, setNewBuyerState] = useState("Maharashtra");
  const [newBuyerCountry, setNewBuyerCountry] = useState("IN");
  const [seedDefaults, setSeedDefaults] = useState(true);
  const [createKey, setCreateKey] = useState(() => generateIdempotencyKey());
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const items = mode === "active" ? activeItems : deletedItems;

  const handleConfirmDelete = async () => {
    if (!deleteTarget || !deletePassword) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      const res = await softDeleteRfx(deleteTarget.id, {
        password: deletePassword,
        reason: deleteReason.trim(),
      });
      setDeleteTarget(null);
      setDeletePassword("");
      setDeleteReason("");
      await onChanged(`${res.display_ref} moved to Deleted RFx. Its ID will never be reused.`);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : "Deletion failed");
    } finally {
      setDeleting(false);
    }
  };

  const handleConfirmRestore = async () => {
    if (!restoreTarget) return;
    setRestoring(true);
    setRestoreError(null);
    try {
      const res = await restoreRfx(restoreTarget.id, restoreReason.trim());
      setRestoreTarget(null);
      setRestoreReason("");
      await onChanged(`${res.display_ref} restored with its original ID, documents, and decisions.`);
      onSwitchMode("active");
    } catch (e) {
      setRestoreError(e instanceof Error ? e.message : "Restoration failed");
    } finally {
      setRestoring(false);
    }
  };

  const handleCreate = async () => {
    if (newTitle.trim().length < 2 || newCompany.trim().length < 2) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await createRfx({
        title: newTitle.trim(),
        buyer_company: newCompany.trim(),
        category: newCategory.trim() || "Corrugated Packaging",
        buyer_state: newBuyerState.trim(),
        buyer_country: newBuyerCountry.trim() || "IN",
        seed_default_questionnaire: seedDefaults,
        idempotency_key: createKey,
      });
      setCreateOpen(false);
      setNewTitle("");
      setNewCompany("");
      setCreateKey(generateIdempotencyKey());
      await onChanged(`${created.display_ref} created.`);
    } catch (e) {
      setCreateError(e instanceof Error ? e.message : "Creation failed");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div>
      {/* Toolbar */}
      <div className="toolbar" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
          <div className="toggle-rail" role="tablist" aria-label="RFx dashboard view">
            <button
              className={`toggle-pill ${mode === "active" ? "active" : ""}`}
              onClick={() => onSwitchMode("active")}
            >
              Active RFx ({activeItems.length})
            </button>
            <button
              className={`toggle-pill ${mode === "deleted" ? "active" : ""}`}
              onClick={() => onSwitchMode("deleted")}
            >
              Deleted RFx ({deletedItems.length})
            </button>
          </div>
          <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
            <Search size={13} style={{ position: "absolute", left: 10, color: "var(--body-muted)" }} />
            <input
              type="text"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search RFx #1343, title, company…"
              style={{
                padding: "7px 10px 7px 30px",
                border: "1px solid var(--hairline-strong)",
                borderRadius: 4,
                fontSize: 12.5,
                minWidth: 250,
              }}
            />
          </div>
        </div>
        {mode === "active" && (
          <button
            className="btn-primary"
            onClick={() => {
              setCreateError(null);
              setCreateKey(generateIdempotencyKey());
              setCreateOpen(true);
            }}
          >
            <Plus size={13} /> New RFx
          </button>
        )}
      </div>

      {mode === "deleted" && (
        <div
          className="section-card"
          style={{
            marginBottom: 16,
            background: "#fff6e0",
            borderColor: "#f59e0b",
            display: "flex",
            gap: 10,
            alignItems: "flex-start",
          }}
        >
          <ShieldAlert size={18} color="#9a3412" style={{ flexShrink: 0, marginTop: 2 }} />
          <div style={{ fontSize: 12.5, color: "#78350f" }}>
            <strong>Soft-Deleted Recovery View.</strong> Records shown here are excluded from active dashboards, calculations, comparisons, exports, and analyst queries. Documents and audit history remain preserved, and deleted RFx IDs are never reused. Restoring preserves the original RFx ID and only restores child rows from that deletion event.
          </div>
        </div>
      )}

      {loading && <div className="section-card mono">Loading RFx records from PostgreSQL…</div>}
      {error && <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>}

      {!loading && !error && items.length === 0 && (
        <div className="section-card" style={{ textAlign: "center", padding: "36px 20px", color: "var(--body-muted)" }}>
          <div className="eyebrow" style={{ marginBottom: 6 }}>
            {mode === "active" ? "No Active RFx Records" : "No Deleted RFx Records"}
          </div>
          <div style={{ fontSize: 13 }}>
            {mode === "active"
              ? "Create a new RFx or adjust your search filter."
              : "Soft-deleted RFx records will appear here for explicit recovery."}
          </div>
        </div>
      )}

      {!loading && items.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))",
            gap: 14,
          }}
        >
          {items.map((item) => {
            const isActive = mode === "active";
            return (
            <div
              key={item.id}
              className={`section-card ${isActive ? "rfx-card-clickable" : ""}`}
              role={isActive ? "button" : undefined}
              tabIndex={isActive ? 0 : undefined}
              aria-label={isActive ? `Open ${item.display_ref} — ${item.title}` : undefined}
              onClick={isActive ? () => onOpenRfx(item.id) : undefined}
              onKeyDown={
                isActive
                  ? (e) => {
                      if (e.target !== e.currentTarget) return;
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onOpenRfx(item.id);
                      }
                    }
                  : undefined
              }
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 12,
                borderColor: mode === "deleted" ? "#f59e0b" : "var(--hairline-strong)",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                <div>
                  <div
                    className="mono"
                    style={{
                      display: "inline-block",
                      fontSize: 11.5,
                      fontWeight: 600,
                      padding: "2px 8px",
                      borderRadius: 4,
                      background: mode === "deleted" ? "#fff6e0" : "#010120",
                      color: mode === "deleted" ? "#9a3412" : "#c8f6f9",
                      letterSpacing: "0.03em",
                    }}
                  >
                    {item.display_ref}
                  </div>
                  <h3 style={{ margin: "8px 0 0", fontSize: 16, fontWeight: 500, lineHeight: 1.3 }}>
                    {item.title}
                  </h3>
                  <div style={{ fontSize: 12.5, color: "var(--body-muted)", marginTop: 4 }}>
                    {item.buyer_company} · {item.category || "Corrugated Packaging"}
                  </div>
                </div>
                <span
                  className="status-pill"
                  style={{
                    background: mode === "deleted" ? "#fee2e2" : item.status === "approved" ? "#e4fbf7" : "#f3f4f6",
                    color: mode === "deleted" ? "#991b1b" : item.status === "approved" ? "#065f46" : "#374151",
                  }}
                >
                  {mode === "deleted" ? "Deleted" : item.status.toUpperCase()}
                </span>
              </div>

              <div
                className="mono"
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(3, 1fr)",
                  gap: 8,
                  padding: "10px 0",
                  borderTop: "1px solid var(--hairline)",
                  borderBottom: "1px solid var(--hairline)",
                  fontSize: 11,
                }}
              >
                <div>
                  <div style={{ color: "var(--body-muted)" }}>Lines</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{item.line_count ?? 0}</div>
                </div>
                <div>
                  <div style={{ color: "var(--body-muted)" }}>Vendors</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>{item.vendor_count ?? 0}</div>
                </div>
                <div>
                  <div style={{ color: "var(--body-muted)" }}>FX (USD→INR)</div>
                  <div style={{ fontWeight: 600, marginTop: 2 }}>₹{Number(item.fx_rate_usd_inr).toFixed(2)}</div>
                </div>
              </div>

              {mode === "active" ? (
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "auto", gap: 8 }}>
                  <span className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                    {item.open_issues_count ?? 0} open issues
                  </span>
                  <div style={{ display: "flex", gap: 8 }}>
                    <button
                      type="button"
                      className="btn-outline"
                      style={{ color: "#991b1b", borderColor: "#fecaca" }}
                      onClick={(e) => {
                        e.stopPropagation();
                        setDeleteTarget(item);
                        setDeletePassword("");
                        setDeleteReason("");
                        setDeleteError(null);
                      }}
                      onKeyDown={(e) => e.stopPropagation()}
                    >
                      <Trash2 size={12} /> Delete
                    </button>
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpenRfx(item.id);
                      }}
                      onKeyDown={(e) => e.stopPropagation()}
                    >
                      Open <ArrowRight size={12} />
                    </button>
                  </div>
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: "auto" }}>
                  <div className="mono" style={{ fontSize: 11, color: "var(--body-muted)" }}>
                    Deleted: {formatDate(item.deleted_at)} {item.deleted_by ? `by ${item.deleted_by}` : ""}
                  </div>
                  {item.delete_reason && (
                    <div style={{ fontSize: 12, color: "#78350f", background: "#fff6e0", padding: "6px 8px", borderRadius: 4 }}>
                      Reason: {item.delete_reason}
                    </div>
                  )}
                  <button
                    className="btn-primary"
                    style={{ alignSelf: "flex-end" }}
                    onClick={() => {
                      setRestoreTarget(item);
                      setRestoreReason("");
                      setRestoreError(null);
                    }}
                  >
                    <ArchiveRestore size={12} /> Restore {item.display_ref}
                  </button>
                </div>
              )}
            </div>
          );
          })}
        </div>
      )}

      {/* Password-Gated Soft Delete Confirmation Modal */}
      {deleteTarget && (
        <div className="drawer-scrim" onClick={() => !deleting && setDeleteTarget(null)}>
          <div
            className="section-card"
            style={{ width: 460, maxWidth: "92vw", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="eyebrow" style={{ color: "#991b1b" }}>Confirm Soft Deletion</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 18, fontWeight: 500 }}>
              Delete {deleteTarget.display_ref}
            </h3>
            <p style={{ fontSize: 13, margin: "0 0 12px", color: "var(--body-muted)" }}>
              <strong>{deleteTarget.title}</strong> ({deleteTarget.display_ref}) will be soft-deleted and hidden from the active dashboard, calculations, comparisons, and analyst queries. All documents, history, and decisions are preserved. <strong>{deleteTarget.display_ref}</strong> will never be reused.
            </p>
            <div style={{ display: "grid", gap: 10 }}>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Deletion password</span>
                <input
                  type="password"
                  autoComplete="off"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  placeholder="Enter deletion password"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Reason (optional, saved to audit log)</span>
                <input
                  type="text"
                  value={deleteReason}
                  onChange={(e) => setDeleteReason(e.target.value)}
                  placeholder="e.g. Superseded or cancelled procurement event"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              {deleteError && (
                <div style={{ fontSize: 12, color: "#991b1b", background: "#fee2e2", padding: "6px 8px", borderRadius: 4 }}>
                  {deleteError}
                </div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
                <button className="btn-outline" disabled={deleting} onClick={() => setDeleteTarget(null)}>
                  Cancel
                </button>
                <button
                  className="btn-primary"
                  style={{ background: "#991b1b", borderColor: "#991b1b" }}
                  disabled={deleting || deletePassword.length === 0}
                  onClick={() => void handleConfirmDelete()}
                >
                  {deleting ? "Deleting…" : `Confirm Delete ${deleteTarget.display_ref}`}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Restore Confirmation Modal */}
      {restoreTarget && (
        <div className="drawer-scrim" onClick={() => !restoring && setRestoreTarget(null)}>
          <div
            className="section-card"
            style={{ width: 440, maxWidth: "92vw", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="eyebrow" style={{ color: "#065f46" }}>Confirm Recovery</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 18, fontWeight: 500 }}>
              Restore {restoreTarget.display_ref}
            </h3>
            <p style={{ fontSize: 13, margin: "0 0 12px", color: "var(--body-muted)" }}>
              Restore <strong>{restoreTarget.title}</strong> with its original reference (<strong>{restoreTarget.display_ref}</strong>), documents, binaries, decisions, and history? Records deleted independently prior to this RFx deletion will remain deleted.
            </p>
            <div style={{ display: "grid", gap: 10 }}>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Restoration note (optional)</span>
                <input
                  type="text"
                  value={restoreReason}
                  onChange={(e) => setRestoreReason(e.target.value)}
                  placeholder="e.g. Reopened for audit review"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              {restoreError && (
                <div style={{ fontSize: 12, color: "#991b1b", background: "#fee2e2", padding: "6px 8px", borderRadius: 4 }}>
                  {restoreError}
                </div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
                <button className="btn-outline" disabled={restoring} onClick={() => setRestoreTarget(null)}>
                  Cancel
                </button>
                <button
                  className="btn-primary"
                  disabled={restoring}
                  onClick={() => void handleConfirmRestore()}
                >
                  {restoring ? "Restoring…" : `Restore ${restoreTarget.display_ref}`}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Create New RFx Modal (idempotent) */}
      {createOpen && (
        <div className="drawer-scrim" onClick={() => !creating && setCreateOpen(false)}>
          <div
            className="section-card"
            style={{ width: 440, maxWidth: "92vw", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Create RFx</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 18, fontWeight: 500 }}>New Procurement Event</h3>
            <p style={{ fontSize: 12.5, margin: "0 0 12px", color: "var(--body-muted)" }}>
              PostgreSQL will automatically assign the next sequential RFx ID.
            </p>
            <div style={{ display: "grid", gap: 10 }}>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>RFx title</span>
                <input
                  type="text"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="e.g. Corrugated Packaging Q3"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Buyer company</span>
                <input
                  type="text"
                  value={newCompany}
                  onChange={(e) => setNewCompany(e.target.value)}
                  placeholder="e.g. Sahyadri Foods Pvt Ltd"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Category</span>
                <input
                  type="text"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 110px", gap: 8 }}>
                <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                  <span style={{ fontWeight: 500 }}>Buyer state (for tolls)</span>
                  <input
                    type="text"
                    value={newBuyerState}
                    onChange={(e) => setNewBuyerState(e.target.value)}
                    placeholder="Maharashtra"
                    style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                  />
                </label>
                <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                  <span style={{ fontWeight: 500 }}>Country</span>
                  <input
                    type="text"
                    value={newBuyerCountry}
                    onChange={(e) => setNewBuyerCountry(e.target.value)}
                    style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                  />
                </label>
              </div>
              <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, padding: "4px 0" }}>
                <input
                  type="checkbox"
                  checked={seedDefaults}
                  onChange={(e) => setSeedDefaults(e.target.checked)}
                />
                <span>Pre-load standard org questionnaire (10 editable questions)</span>
              </label>
              {createError && (
                <div style={{ fontSize: 12, color: "#991b1b", background: "#fee2e2", padding: "6px 8px", borderRadius: 4 }}>
                  {createError}
                </div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
                <button className="btn-outline" disabled={creating} onClick={() => setCreateOpen(false)}>
                  Cancel
                </button>
                <button
                  className="btn-primary"
                  disabled={creating || newTitle.trim().length < 2 || newCompany.trim().length < 2}
                  onClick={() => void handleCreate()}
                >
                  {creating ? "Creating…" : "Create RFx"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
