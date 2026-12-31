import { Download, FileText, X } from "lucide-react";
import type { CellEvidenceResponse } from "../types/comparison";
import { StatusBadge } from "./StatusBadge";
import { LoadingBanner, SkeletonCard } from "./LoadingState";

interface Props {
  loading: boolean;
  data: CellEvidenceResponse | null;
  error: string | null;
  onClose: () => void;
}

function formatInr(val: string | null): string {
  if (val === null || val === undefined) return "—";
  const num = Number(val);
  if (Number.isNaN(num)) return val;
  return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function EvidenceDrawer({ loading, data, error, onClose }: Props) {
  return (
    <div className="drawer-scrim" onClick={onClose} role="dialog" aria-modal="true" aria-label="Cell evidence and calculation drawer">
      <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-header">
          <div>
            <div className="eyebrow" style={{ color: "#bdbbff" }}>
              Evidence &amp; Audit Chain
            </div>
            <h2 style={{ margin: "6px 0 4px", fontSize: 18, fontWeight: 500 }}>
              {data ? `${data.vendor.name} · Line #${data.line.line_number}` : "Loading provenance…"}
            </h2>
            {data && (
              <div className="mono" style={{ fontSize: 11, color: "rgba(255,255,255,0.72)" }}>
                {data.line.item_code} · {data.line.description}
              </div>
            )}
          </div>
          <button className="btn-ghost-dark" onClick={onClose} aria-label="Close drawer">
            <X size={14} /> Close
          </button>
        </div>

        <div className="drawer-body">
          {loading && (
            <div style={{ display: "grid", gap: 12 }}>
              <LoadingBanner
                label="Fetching Source Evidence"
                detail="Loading original document metadata, verbatim text & Decimal conversion chain…"
              />
              <SkeletonCard rows={3} />
              <SkeletonCard rows={4} />
            </div>
          )}
          {error && <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>}
          {!loading && data && (
            <>
              <div className="section-card" style={{ background: "#f8fafc" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <span className="eyebrow" style={{ color: "var(--body-muted)" }}>Normalized Result</span>
                  <StatusBadge status={data.normalized.status} />
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 10 }}>
                  <div>
                    <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Base Ex-Tax / Pc</div>
                    <div className="mono" style={{ fontSize: 22, fontWeight: 500, marginTop: 4 }}>
                      {formatInr(data.normalized.base_unit_inr)}
                    </div>
                  </div>
                  <div>
                    <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Landed Ex-Tax / Pc</div>
                    <div className="mono" style={{ fontSize: 22, fontWeight: 500, marginTop: 4 }}>
                      {data.normalized.landed_ex_tax_inr ? formatInr(data.normalized.landed_ex_tax_inr) : "Unknown freight"}
                    </div>
                  </div>
                </div>
                {data.normalized.weight_source === "rsc_derived" && (
                  <div className="mono" style={{ fontSize: 11, color: "#854d0e", marginTop: 8, background: "#fff6e0", padding: "6px 8px", borderRadius: 4 }}>
                    Derived RSC Weight ({data.normalized.weight_used_kg} kg/pc) · Sensitivity range: {formatInr(data.normalized.sensitivity_low_inr)} – {formatInr(data.normalized.sensitivity_high_inr)}/pc
                  </div>
                )}
                {data.normalized.flags.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
                    {data.normalized.flags.map((f) => (
                      <span key={f} className="mono" style={{ fontSize: 10, padding: "2px 6px", background: "#ebebeb", borderRadius: 3 }}>
                        {f}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Deterministic Calculation Chain</div>
                {data.conversion_steps.length === 0 ? (
                  <div style={{ marginTop: 8, color: "var(--body-muted)" }}>{data.normalized.conversion_formula}</div>
                ) : (
                  data.conversion_steps.map((s) => (
                    <div key={s.step_order} className="step-row">
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, fontWeight: 500 }}>
                        <span>{s.step_order}. {s.step_name}</span>
                        <span className="mono" style={{ color: "#2e2689" }}>
                          {s.output_value !== null ? `${s.output_value} ${s.output_unit}` : s.output_unit}
                        </span>
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: "#27272a" }}>{s.formula}</div>
                      {s.note && <div style={{ fontSize: 11, color: "var(--body-muted)" }}>{s.note}</div>}
                    </div>
                  ))
                )}
              </div>

              {data.evidence && (
                <div className="section-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span className="eyebrow" style={{ color: "var(--body-muted)" }}>Source Evidence (Verbatim)</span>
                    <span className="mono" style={{ fontSize: 10.5, color: "#2e2689" }}>
                      {data.evidence.source_type}
                      {data.evidence.sheet_name ? ` · ${data.evidence.sheet_name}` : ""}
                      {data.evidence.cell_ref ? `!${data.evidence.cell_ref}` : ""}
                    </span>
                  </div>
                  <pre
                    className="mono"
                    style={{
                      margin: "10px 0 0",
                      padding: 10,
                      background: "#010120",
                      color: "#e2e8f0",
                      borderRadius: 4,
                      fontSize: 11,
                      whiteSpace: "pre-wrap",
                      overflowX: "auto",
                    }}
                  >
                    {data.evidence.verbatim_text}
                  </pre>
                </div>
              )}

              {data.document && (
                <div className="section-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <FileText size={16} />
                      <div>
                        <div style={{ fontWeight: 500, fontSize: 13 }}>{data.document.original_filename}</div>
                        <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                          v{data.document.version_num} · SHA-256: {data.document.sha256.slice(0, 12)}… · {Math.round(data.document.byte_size / 1024)} KB
                        </div>
                      </div>
                    </div>
                    <a className="btn-outline" href={data.document.download_url} target="_blank" rel="noreferrer">
                      <Download size={12} /> Original
                    </a>
                  </div>
                  {data.document.page_preview_url && (
                    <div style={{ marginTop: 12, border: "1px solid var(--hairline)", borderRadius: 4, overflow: "hidden" }}>
                      <img
                        src={data.document.page_preview_url}
                        alt={`Source preview of ${data.document.original_filename}`}
                        style={{ width: "100%", display: "block" }}
                      />
                    </div>
                  )}
                </div>
              )}

              <div className="section-card" style={{ background: "#fafafa" }}>
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Buyer Actions (Coming in Phase 4)</div>
                <div style={{ fontSize: 12, color: "var(--body-muted)", marginTop: 6 }}>
                  Confirm / Correct / Set Assumption / Draft Clarification Email buttons will log immutable entries to PostgreSQL <code>decisions</code> and trigger full recalculation.
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
