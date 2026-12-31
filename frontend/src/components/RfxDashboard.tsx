import { useState } from "react";
import { Archive, ArchiveRestore, ArrowRight, MapPin, Plus, Search, ShieldAlert, Sparkles } from "lucide-react";
import { restoreRfx, softDeleteRfx, type RfxSummary } from "../api/client";
import { CreateRfxWizard } from "./CreateRfxWizard";
import { SkeletonGrid } from "./LoadingState";
import { RandomRfxModal } from "./RandomRfxModal";

interface RfxDashboardProps {
  mode: "active" | "archived";
  activeItems: RfxSummary[];
  archivedItems: RfxSummary[];
  loading: boolean;
  error: string | null;
  search: string;
  onSearchChange: (q: string) => void;
  onOpenRfx: (id: string) => void;
  onCreatedRfx: (created: RfxSummary) => Promise<void>;
  onSwitchMode: (mode: "active" | "archived") => void;
  onChanged: (message?: string) => Promise<void>;
}

function formatDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

export function RfxDashboard({
  mode,
  activeItems,
  archivedItems,
  loading,
  error,
  search,
  onSearchChange,
  onOpenRfx,
  onCreatedRfx,
  onSwitchMode,
  onChanged,
}: RfxDashboardProps) {
  const [archiveTarget, setArchiveTarget] = useState<RfxSummary | null>(null);
  const [archivePassword, setArchivePassword] = useState("");
  const [archiveReason, setArchiveReason] = useState("");
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const [archiving, setArchiving] = useState(false);

  const [restoreTarget, setRestoreTarget] = useState<RfxSummary | null>(null);
  const [restoreReason, setRestoreReason] = useState("");
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [randomOpen, setRandomOpen] = useState(false);
  const [randomInitialOfficeId, setRandomInitialOfficeId] = useState<string | undefined>(undefined);

  const items = mode === "active" ? activeItems : archivedItems;

  const handleConfirmArchive = async () => {
    if (!archiveTarget || !archivePassword) return;
    setArchiving(true);
    setArchiveError(null);
    try {
      const res = await softDeleteRfx(archiveTarget.id, {
        password: archivePassword,
        reason: archiveReason.trim(),
      });
      setArchiveTarget(null);
      setArchivePassword("");
      setArchiveReason("");
      await onChanged(`${res.display_ref} moved to Archived RFx. Its ID will never be reused.`);
    } catch (e) {
      setArchiveError(e instanceof Error ? e.message : "Archive failed");
    } finally {
      setArchiving(false);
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

  return (
    <div>
      {/* Clean single-row toolbar — redundant Active/Archived body tabs removed (handled in top nav) */}
      <div className="toolbar" style={{ marginBottom: 16 }}>
        <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
          <Search size={13} style={{ position: "absolute", left: 10, color: "var(--body-muted)" }} />
          <input
            type="text"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder={mode === "active" ? "Search active RFx #1343, title, office…" : "Search archived RFx…"}
            style={{
              padding: "7px 10px 7px 30px",
              border: "1px solid var(--hairline-strong)",
              borderRadius: 4,
              fontSize: 12.5,
              minWidth: 290,
            }}
          />
        </div>
        {mode === "active" && (
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button
              className="btn-outline"
              style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
              onClick={() => {
                setRandomInitialOfficeId(undefined);
                setRandomOpen(true);
              }}
            >
              <Sparkles size={13} /> Generate Random RFx
            </button>
            <button className="btn-primary" onClick={() => setCreateOpen(true)}>
              <Plus size={13} /> New RFx
            </button>
          </div>
        )}
      </div>

      {mode === "archived" && (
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
            <strong>Archived RFx Recovery Console.</strong> Archived records are hidden from active dashboards, calculations, comparisons, exports, and analyst queries. All documents, versions, and audit history remain preserved, and archived RFx IDs are never reused. Restoring returns the RFx with its original ID.
          </div>
        </div>
      )}

      {loading && <SkeletonGrid count={3} minWidth={340} />}
      {error && <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>}

      {!loading && !error && items.length === 0 && (
        <div className="section-card" style={{ textAlign: "center", padding: "36px 20px", color: "var(--body-muted)" }}>
          <div className="eyebrow" style={{ marginBottom: 6 }}>
            {mode === "active" ? "No Active RFx Records" : "No Archived RFx Records"}
          </div>
          <div style={{ fontSize: 13 }}>
            {mode === "active"
              ? "Click “New RFx” to pick a delivery office and launch a sourcing event."
              : "Archived RFx events will appear here for explicit recovery."}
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
          {items.map((rfx) => {
            const isActive = mode === "active";
            const deliverLabel = rfx.buyer_state
              ? `${rfx.delivery_location ? `${rfx.delivery_location.split(",")[0]} · ` : ""}${rfx.buyer_state}`
              : rfx.buyer_company;
            return (
              <div
                key={rfx.id}
                role={isActive ? "button" : undefined}
                tabIndex={isActive ? 0 : undefined}
                onClick={() => {
                  if (isActive) onOpenRfx(rfx.id);
                }}
                onKeyDown={(e) => {
                  if (isActive && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    onOpenRfx(rfx.id);
                  }
                }}
                className="section-card"
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                  cursor: isActive ? "pointer" : "default",
                  borderColor: isActive ? "var(--hairline)" : "#fcd34d",
                  background: isActive ? "#ffffff" : "#fffdf5",
                  transition: "border-color 0.15s ease, box-shadow 0.15s ease",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                  <div>
                    <div className="eyebrow" style={{ color: isActive ? "#2e2689" : "#9a3412" }}>
                      {rfx.display_ref} · {rfx.category || "Procurement"}
                    </div>
                    <h3 style={{ margin: "4px 0 2px", fontSize: 16.5, fontWeight: 500, letterSpacing: "-0.01em" }}>
                      {rfx.title}
                    </h3>
                    <div style={{ fontSize: 12, color: "var(--body-muted)", display: "flex", alignItems: "center", gap: 4 }}>
                      <MapPin size={11} /> {deliverLabel}
                    </div>
                  </div>
                  <span
                    className="mono"
                    style={{
                      fontSize: 10,
                      padding: "2px 6px",
                      borderRadius: 3,
                      background: !isActive ? "#fef3c7" : rfx.status === "awarded" ? "#dcfce7" : "#e4fbf7",
                      color: !isActive ? "#92400e" : rfx.status === "awarded" ? "#166534" : "#065f46",
                      border: rfx.status === "awarded" && isActive ? "1px solid #86efac" : "1px solid transparent",
                      fontWeight: rfx.status === "awarded" ? 600 : 500,
                      textTransform: "uppercase",
                      flexShrink: 0,
                    }}
                  >
                    {isActive ? rfx.status : "archived"}
                  </span>
                </div>

                <div className="mono" style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 11, color: "var(--body-muted)" }}>
                  <span>{rfx.line_count ?? 0} lines</span>
                  <span>{rfx.vendor_count ?? 0} suppliers</span>
                  <span>{rfx.open_issues_count ?? 0} open issues</span>
                </div>

                {!isActive && (
                  <div className="mono" style={{ fontSize: 10.5, color: "#78350f", background: "#fef3c7", padding: "6px 8px", borderRadius: 4 }}>
                    Archived {formatDate(rfx.deleted_at)}
                    {rfx.delete_reason ? ` · Reason: ${rfx.delete_reason}` : ""}
                  </div>
                )}

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "auto", paddingTop: 8, borderTop: "1px solid var(--hairline)" }}>
                  {isActive ? (
                    <>
                      <button
                        type="button"
                        className="btn-outline"
                        style={{ padding: "5px 9px", fontSize: 11.5, color: "#9a3412", display: "inline-flex", alignItems: "center", gap: 4 }}
                        onClick={(e) => {
                          e.stopPropagation();
                          setArchiveError(null);
                          setArchivePassword("");
                          setArchiveReason("");
                          setArchiveTarget(rfx);
                        }}
                      >
                        <Archive size={12} /> Archive
                      </button>
                      <button
                        type="button"
                        className="btn-primary"
                        style={{ padding: "5px 12px", fontSize: 12, display: "inline-flex", alignItems: "center", gap: 4 }}
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenRfx(rfx.id);
                        }}
                      >
                        Open <ArrowRight size={12} />
                      </button>
                    </>
                  ) : (
                    <>
                      <span className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>ID reserved forever</span>
                      <button
                        type="button"
                        className="btn-primary"
                        style={{ padding: "5px 12px", fontSize: 12, display: "inline-flex", alignItems: "center", gap: 4 }}
                        onClick={(e) => {
                          e.stopPropagation();
                          setRestoreError(null);
                          setRestoreReason("");
                          setRestoreTarget(rfx);
                        }}
                      >
                        <ArchiveRestore size={12} /> Restore
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Password-Gated Archive Confirmation Modal */}
      {archiveTarget && (
        <div className="drawer-scrim" onClick={() => !archiving && setArchiveTarget(null)}>
          <div
            className="section-card"
            style={{ width: 460, maxWidth: "92vw", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="eyebrow" style={{ color: "#9a3412" }}>Confirm Archive</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 18, fontWeight: 500 }}>
              Archive {archiveTarget.display_ref}
            </h3>
            <p style={{ fontSize: 13, margin: "0 0 12px", color: "var(--body-muted)" }}>
              <strong>{archiveTarget.title}</strong> ({archiveTarget.display_ref}) will be archived and hidden from active dashboards, calculations, comparisons, and analyst queries. All documents, history, and decisions remain preserved and can be restored anytime from <strong>Archived RFx</strong>. <strong>{archiveTarget.display_ref}</strong> will never be reused.
            </p>
            <div style={{ display: "grid", gap: 10 }}>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Archive password</span>
                <input
                  type="password"
                  autoComplete="off"
                  value={archivePassword}
                  onChange={(e) => setArchivePassword(e.target.value)}
                  placeholder="Enter archive password"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
                <span style={{ fontWeight: 500 }}>Reason (optional, saved to audit log)</span>
                <input
                  type="text"
                  value={archiveReason}
                  onChange={(e) => setArchiveReason(e.target.value)}
                  placeholder="e.g. Superseded or completed sourcing cycle"
                  style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                />
              </label>
              {archiveError && (
                <div style={{ fontSize: 12, color: "#991b1b", background: "#fee2e2", padding: "6px 8px", borderRadius: 4 }}>
                  {archiveError}
                </div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
                <button className="btn-outline" disabled={archiving} onClick={() => setArchiveTarget(null)}>
                  Cancel
                </button>
                <button
                  className="btn-primary"
                  style={{ background: "#9a3412", borderColor: "#9a3412" }}
                  disabled={archiving || archivePassword.length === 0}
                  onClick={() => void handleConfirmArchive()}
                >
                  {archiving ? "Archiving…" : `Archive ${archiveTarget.display_ref}`}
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
              Restore <strong>{restoreTarget.title}</strong> with its original reference (<strong>{restoreTarget.display_ref}</strong>), documents, binaries, decisions, and history?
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
                <button className="btn-primary" disabled={restoring} onClick={() => void handleConfirmRestore()}>
                  {restoring ? "Restoring…" : `Restore ${restoreTarget.display_ref}`}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Guided Step-1 Create RFx Wizard (Delivery Office picker, zero dead buttons) */}
      {createOpen && (
        <CreateRfxWizard
          onClose={() => setCreateOpen(false)}
          onOpenRandomGenerator={(selectedOfficeId) => {
            setCreateOpen(false);
            setRandomInitialOfficeId(selectedOfficeId || undefined);
            setRandomOpen(true);
          }}
          onCreated={async (created) => {
            setCreateOpen(false);
            await onCreatedRfx(created);
          }}
        />
      )}

      {/* AI-Authored + Deterministic Decimal Random RFx Generator Modal */}
      {randomOpen && (
        <RandomRfxModal
          initialOfficeId={randomInitialOfficeId}
          onClose={() => setRandomOpen(false)}
          onCreated={async (created) => {
            setRandomOpen(false);
            await onCreatedRfx(created);
          }}
        />
      )}
    </div>
  );
}
