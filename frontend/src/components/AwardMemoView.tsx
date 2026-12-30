import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { fetchAwardMemo, runCustomScenario } from "../api/client";
import { StatusBadge } from "./StatusBadge";
import type { AwardMemoResponse, AwardScenario } from "../types/phase4";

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

export function AwardMemoView({ rfxId, displayRef }: { rfxId: string; displayRef?: string }) {
  const [memo, setMemo] = useState<AwardMemoResponse | null>(null);
  const [activeScenario, setActiveScenario] = useState<AwardScenario | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qualifiedOnly, setQualifiedOnly] = useState(true);
  const [maxVendors, setMaxVendors] = useState<string>("");
  const [freightAssumption, setFreightAssumption] = useState<string>("");
  const [applyDiscounts, setApplyDiscounts] = useState(true);
  const [running, setRunning] = useState(false);

  const load = async () => {
    try {
      const m = await fetchAwardMemo(rfxId);
      setMemo(m);
      setActiveScenario(m.recommended_scenario);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load award memo");
    }
  };

  useEffect(() => {
    void load();
  }, [rfxId]);

  const handleRunCustom = async () => {
    setRunning(true);
    try {
      const s = await runCustomScenario(rfxId, {
        name: `Custom (${qualifiedOnly ? "Qualified" : "All"}${maxVendors ? ` · Max ${maxVendors}` : ""}${freightAssumption ? ` · Fr ₹${freightAssumption}` : ""})`,
        qualified_only: qualifiedOnly,
        max_vendors: maxVendors ? Number(maxVendors) : null,
        excluded_vendors: [],
        apply_conditional_discounts: applyDiscounts,
        default_freight_assumption_inr_pc: freightAssumption || null,
        use_landed_if_known: true,
      });
      setActiveScenario(s);
    } finally {
      setRunning(false);
    }
  };

  if (error) return <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>;
  if (!memo || !activeScenario) return <div className="section-card mono">Computing deterministic award scenarios…</div>;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Prominent PROVISIONAL / READY Gate Banner */}
      <div
        className="section-card"
        style={{
          background: activeScenario.is_provisional ? "#fff6e0" : "#e4fbf7",
          borderColor: activeScenario.is_provisional ? "#f59e0b" : "#10b981",
          display: "flex",
          gap: 12,
          alignItems: "flex-start",
        }}
      >
        {activeScenario.is_provisional ? (
          <AlertTriangle size={22} color="#9a3412" style={{ flexShrink: 0, marginTop: 2 }} />
        ) : (
          <CheckCircle2 size={22} color="#065f46" style={{ flexShrink: 0, marginTop: 2 }} />
        )}
        <div>
          <div className="eyebrow" style={{ color: activeScenario.is_provisional ? "#9a3412" : "#065f46" }}>
            {displayRef ? `${displayRef} · ` : ""}
            {activeScenario.is_provisional ? "PROVISIONAL RECOMMENDATION — NOT FINAL" : "READY FOR FINAL APPROVAL"}
          </div>
          <div style={{ fontWeight: 500, fontSize: 15, marginTop: 3 }}>
            {activeScenario.name} · {formatInrCompact(activeScenario.total_cost_inr)} ({activeScenario.covered_lines}/{activeScenario.total_lines} lines)
          </div>
          {activeScenario.provisional_reasons.length > 0 && (
            <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 12.5, color: "#78350f" }}>
              {activeScenario.provisional_reasons.map((r, i) => <li key={i}>{r}</li>)}
            </ul>
          )}
        </div>
      </div>

      {/* Scenario Comparison Cards */}
      <div>
        <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>
          Scenario Comparison (Exact Subset Enumeration · Conditional Discounts Re-Evaluated per Scenario)
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10 }}>
          {memo.scenarios.map((sc) => {
            const isSel = activeScenario.name === sc.name;
            return (
              <button
                key={sc.name}
                onClick={() => setActiveScenario(sc)}
                style={{
                  textAlign: "left",
                  border: isSel ? "2px solid #000000" : "1px solid var(--hairline-strong)",
                  borderRadius: 4,
                  padding: 12,
                  background: isSel ? "#f8fafc" : "#ffffff",
                  cursor: "pointer",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: 12.5, fontWeight: 500 }}>{sc.name}</div>
                <div className="mono" style={{ fontSize: 20, fontWeight: 500 }}>{formatInrCompact(sc.total_cost_inr)}</div>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                  {sc.covered_lines}/{sc.total_lines} lines · Split: {Object.keys(sc.vendor_split).join(", ") || "—"}
                </div>
                <div className="mono" style={{ fontSize: 10.5, color: sc.discount_active_codes.length ? "#065f46" : "var(--body-muted)" }}>
                  Rebate active: {sc.discount_active_codes.length ? sc.discount_active_codes.join(", ") : "None"}
                </div>
                <div className="mono" style={{ fontSize: 10.5 }}>
                  YoY Δ ({sc.yoy_lines_count}/{sc.total_lines} comparable):{" "}
                  <strong>{sc.yoy_savings_inr ? formatInrCompact(sc.yoy_savings_inr) : "—"}</strong>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Custom Scenario Builder */}
      <div className="section-card" style={{ background: "#fafafa" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 10 }}>
          <SlidersHorizontal size={13} />
          <span className="eyebrow">Custom Scenario Simulator (Persists to PostgreSQL)</span>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
          <label style={{ fontSize: 12.5, display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={qualifiedOnly} onChange={(e) => setQualifiedOnly(e.target.checked)} />
            Qualified vendors only
          </label>
          <label style={{ fontSize: 12.5, display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={applyDiscounts} onChange={(e) => setApplyDiscounts(e.target.checked)} />
            Re-evaluate conditional discounts
          </label>
          <input
            type="number"
            min={1}
            placeholder="Max vendors"
            value={maxVendors}
            onChange={(e) => setMaxVendors(e.target.value)}
            style={{ width: 120, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontFamily: "var(--font-mono)", fontSize: 11.5 }}
          />
          <input
            type="number"
            step="0.10"
            placeholder="Assumed freight ₹/pc"
            value={freightAssumption}
            onChange={(e) => setFreightAssumption(e.target.value)}
            style={{ width: 190, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontFamily: "var(--font-mono)", fontSize: 11.5 }}
          />
          <button className="btn-primary" disabled={running} onClick={handleRunCustom}>
            {running ? "Running…" : "Run Scenario"}
          </button>
        </div>
      </div>

      {/* Split Summary, Exclusions & Assumptions */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 12 }}>
        <div className="section-card">
          <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Vendor Allocation Split</div>
          {Object.entries(activeScenario.vendor_split).map(([code, sp]) => (
            <div key={code} style={{ display: "flex", justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid var(--hairline)", fontSize: 12.5 }}>
              <span><strong>Vendor {code}</strong> · {sp.name} ({sp.lines_won} lines)</span>
              <span className="mono">{formatInrCompact(sp.total_inr)}</span>
            </div>
          ))}
          <div style={{ fontSize: 11.5, color: "var(--body-muted)", marginTop: 8 }}>
            Savings vs Last Year computed strictly on <strong>{activeScenario.yoy_lines_count} of 30 comparable lines</strong> (4 new SKUs excluded):{" "}
            <strong className="mono">{formatInrCompact(activeScenario.yoy_savings_inr)}</strong>
          </div>
        </div>
        <div className="section-card">
          <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Exclusions &amp; Reasons</div>
          {activeScenario.exclusions.length === 0 ? (
            <div style={{ fontSize: 12, color: "var(--body-muted)" }}>No vendors excluded in this scenario.</div>
          ) : (
            activeScenario.exclusions.map((ex, i) => (
              <div key={i} style={{ padding: "6px 0", borderBottom: "1px solid var(--hairline)", fontSize: 12 }}>
                <span className="qual-pill disqualified" style={{ marginRight: 6 }}><ShieldAlert size={10} /> Vendor {ex.vendor_code}</span>
                {ex.reason}
              </div>
            ))
          )}
        </div>
        <div className="section-card">
          <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Explicit Assumptions</div>
          {activeScenario.assumptions.length === 0 ? (
            <div style={{ fontSize: 12, color: "var(--body-muted)" }}>No extra freight/discount assumptions applied.</div>
          ) : (
            <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12 }}>
              {activeScenario.assumptions.map((a, i) => <li key={i} style={{ marginBottom: 4 }}>{a}</li>)}
            </ul>
          )}
        </div>
      </div>

      {/* Qualification Gate Table */}
      <div className="section-card">
        <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Questionnaire Qualification Gate</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 8 }}>
          {memo.qualification_gate.map((qg) => {
            const ok = qg.qualification_status === "qualified";
            return (
              <div key={qg.vendor_code} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong style={{ fontSize: 12.5 }}>Vendor {qg.vendor_code}</strong>
                  <span className={`qual-pill ${ok ? "qualified" : "disqualified"}`}>
                    {ok ? <ShieldCheck size={10} /> : <ShieldAlert size={10} />}
                    {qg.qualification_status}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--body-muted)", marginTop: 4 }}>
                  Mandatory: {qg.reasons.mandatory_passed ?? 0}/{qg.reasons.mandatory_total ?? 4}
                </div>
                {qg.reasons.failures?.map((f, i) => <div key={i} style={{ fontSize: 11, color: "#991b1b", marginTop: 3 }}>{f}</div>)}
                {qg.reasons.warnings?.map((w, i) => <div key={i} style={{ fontSize: 11, color: "#854d0e", marginTop: 3 }}>⚠ {w}</div>)}
              </div>
            );
          })}
        </div>
      </div>

      {/* Line-Level Allocation Table */}
      <div className="grid-shell">
        <table className="comp-grid">
          <thead>
            <tr>
              <th>Line</th>
              <th>Description</th>
              <th>Qty</th>
              <th>Awarded Vendor</th>
              <th>Effective INR/pc</th>
              <th>Line Total (INR)</th>
              <th>Status</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>
            {activeScenario.allocations.map((a) => (
              <tr key={a.line_number}>
                <td className="mono">#{a.line_number}</td>
                <td>{a.description}</td>
                <td className="mono">{Number(a.qty).toLocaleString("en-IN")}</td>
                <td className="mono"><strong>{a.vendor_code ? `Vendor ${a.vendor_code}` : "—"}</strong></td>
                <td className="mono">{a.effective_unit_inr ? `₹${Number(a.effective_unit_inr).toFixed(2)}` : "—"}</td>
                <td className="mono">{formatInrCompact(a.line_total_inr)}</td>
                <td><StatusBadge status={a.status} /></td>
                <td style={{ fontSize: 11.5, color: "var(--body-muted)" }}>{a.selection_reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
