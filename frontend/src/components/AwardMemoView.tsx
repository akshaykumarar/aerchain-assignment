import { useEffect, useState } from "react";
import { AlertTriangle, Award, CheckCircle2, ShieldAlert, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { fetchAwardMemo, finalizeAward, runCustomScenario } from "../api/client";
import { InlineSpinner, LoadingBanner, SkeletonGrid, SkeletonTable } from "./LoadingState";
import { StatusBadge } from "./StatusBadge";
import { VendorScorecardPanel } from "./VendorScorecardPanel";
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

export function AwardMemoView({
  rfxId,
  displayRef,
  onAwarded,
}: {
  rfxId: string;
  displayRef?: string;
  onAwarded?: () => Promise<void>;
}) {
  const [memo, setMemo] = useState<AwardMemoResponse | null>(null);
  const [activeScenario, setActiveScenario] = useState<AwardScenario | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qualifiedOnly, setQualifiedOnly] = useState(true);
  const [maxVendors, setMaxVendors] = useState<string>("");
  const [freightAssumption, setFreightAssumption] = useState<string>("");
  const [applyDiscounts, setApplyDiscounts] = useState(true);
  const [running, setRunning] = useState(false);

  // Final Award confirmation panel state
  const [finalizeOpen, setFinalizeOpen] = useState(false);
  const [approverName, setApproverName] = useState("Category Manager");
  const [awardRationale, setAwardRationale] = useState("");
  const [ackProvisional, setAckProvisional] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [awardMsg, setAwardMsg] = useState<string | null>(null);

  const load = async () => {
    setError(null);
    try {
      const m = await fetchAwardMemo(rfxId);
      setMemo(m);
      setActiveScenario(m.recommended_scenario);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load award memo");
    }
  };

  useEffect(() => {
    setMemo(null);
    setActiveScenario(null);
    setFinalizeOpen(false);
    setAwardMsg(null);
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

  const handleConfirmAward = async () => {
    if (!activeScenario) return;
    if (awardRationale.trim().length < 5) {
      setAwardMsg("Please enter an approval rationale (at least 5 characters).");
      return;
    }
    if (activeScenario.is_provisional && !ackProvisional) {
      setAwardMsg("Please acknowledge the open provisional conditions before finalizing.");
      return;
    }
    setFinalizing(true);
    setAwardMsg(null);
    try {
      const c = activeScenario.constraints || {};
      await finalizeAward(rfxId, {
        name: activeScenario.name,
        qualified_only: c.qualified_only ?? true,
        max_vendors: c.max_vendors ?? null,
        excluded_vendors: c.excluded_vendors ?? [],
        apply_conditional_discounts: c.apply_conditional_discounts ?? true,
        default_freight_assumption_inr_pc: c.default_freight_assumption_inr_pc ?? null,
        use_landed_if_known: c.use_landed_if_known ?? true,
        rationale: awardRationale.trim(),
        approved_by: approverName.trim() || "buyer",
        acknowledge_provisional: ackProvisional,
      });
      setFinalizeOpen(false);
      setAwardRationale("");
      setAckProvisional(false);
      await load();
      if (onAwarded) await onAwarded();
    } catch (e) {
      setAwardMsg(e instanceof Error ? e.message : "Failed to finalize award");
    } finally {
      setFinalizing(false);
    }
  };

  if (error) return <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>;
  if (!memo || !activeScenario) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <LoadingBanner
          label="Computing Award Memo & Weighted Scorecard"
          detail="Running exact subset enumeration, conditional discount checks, and pure-Decimal pillar scoring…"
        />
        <SkeletonGrid count={3} minWidth={200} />
        <SkeletonTable rows={5} cols={6} />
      </div>
    );
  }

  const fa = memo.final_award;
  const isViewingAwarded = Boolean(fa && activeScenario.name === fa.scenario_name);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Confirmed Final Award Banner (Persisted in PostgreSQL) */}
      {fa && (
        <div
          className="section-card"
          style={{
            background: "#dcfce7",
            borderColor: "#16a34a",
            borderWidth: 2,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
            <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
              <Award size={22} color="#166534" style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <div className="eyebrow" style={{ color: "#166534" }}>
                  {displayRef ? `${displayRef} · ` : ""}FINAL AWARD CONFIRMED
                  {fa.is_provisional ? " (WITH ACKNOWLEDGED NOTES)" : ""}
                </div>
                <div style={{ fontWeight: 600, fontSize: 16, marginTop: 2, color: "#14532d" }}>
                  {fa.scenario_name} · {formatInrCompact(fa.total_cost_inr)} ({fa.covered_lines}/{fa.total_lines} lines)
                </div>
                <div className="mono" style={{ fontSize: 11, color: "#166534", marginTop: 3 }}>
                  Approved by <strong>{fa.awarded_by}</strong>
                  {fa.awarded_at ? ` · ${new Date(fa.awarded_at).toLocaleString()}` : ""}
                  {fa.decision_id ? ` · Decision ${fa.decision_id.slice(0, 8)}…` : ""}
                </div>
              </div>
            </div>
            <button type="button" className="btn-outline" style={{ fontSize: 11.5 }} onClick={() => setFinalizeOpen((o) => !o)}>
              {finalizeOpen ? "Close" : "Update / Re-Award"}
            </button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {Object.entries(fa.vendor_split).map(([vc, info]) => (
              <div key={vc} style={{ background: "#ffffff", border: "1px solid #86efac", borderRadius: 4, padding: "7px 11px", fontSize: 12.5 }}>
                <strong>Vendor {vc}</strong> · {info.name} — <span className="mono">{info.lines_won} lines · {formatInrCompact(info.total_inr)}</span>
              </div>
            ))}
          </div>
          {fa.award_note && (
            <div style={{ fontSize: 12, color: "#14532d", background: "rgba(255,255,255,0.65)", padding: "6px 10px", borderRadius: 4 }}>
              <strong>Approval Note:</strong> {fa.award_note}
            </div>
          )}
          {isViewingAwarded && activeScenario.provisional_reasons.length > 0 && (
            <div style={{ fontSize: 11.5, color: "#92400e", display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <AlertTriangle size={13} color="#b45309" style={{ flexShrink: 0 }} />
              <span><strong>PO-time verification notes:</strong> {activeScenario.provisional_reasons.join(" · ")}</span>
            </div>
          )}
        </div>
      )}

      {/* Prominent PROVISIONAL / READY Gate Banner + Finalize Trigger (hidden when viewing the already-awarded scenario) */}
      {!isViewingAwarded && (
        <div
          className="section-card"
          style={{
            background: activeScenario.is_provisional ? "#fff6e0" : "#e4fbf7",
            borderColor: activeScenario.is_provisional ? "#f59e0b" : "#10b981",
            display: "flex",
            gap: 12,
            alignItems: "flex-start",
            justifyContent: "space-between",
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", gap: 12, alignItems: "flex-start", flex: "1 1 280px" }}>
            {activeScenario.is_provisional ? (
              <AlertTriangle size={22} color="#9a3412" style={{ flexShrink: 0, marginTop: 2 }} />
            ) : (
              <CheckCircle2 size={22} color="#065f46" style={{ flexShrink: 0, marginTop: 2 }} />
            )}
            <div>
              <div className="eyebrow" style={{ color: activeScenario.is_provisional ? "#9a3412" : "#065f46" }}>
                {displayRef ? `${displayRef} · ` : ""}
                {fa
                  ? activeScenario.is_provisional
                    ? "CANDIDATE SCENARIO (PROVISIONAL PREVIEW)"
                    : "CANDIDATE SCENARIO (READY TO RE-AWARD)"
                  : activeScenario.is_provisional
                    ? "PROVISIONAL RECOMMENDATION — NOT FINAL"
                    : "READY FOR FINAL APPROVAL"}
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
          {activeScenario.feasible && activeScenario.covered_lines > 0 && (
            <button type="button" className="btn-primary" onClick={() => { setFinalizeOpen(true); setAwardMsg(null); }}>
              <Award size={13} /> {fa ? "Re-Award to This Scenario" : "Finalize Award"}
            </button>
          )}
        </div>
      )}

      {/* Inline Final Award Approval Panel */}
      {finalizeOpen && activeScenario.feasible && activeScenario.covered_lines > 0 && (
        <div className="section-card" style={{ borderColor: "#000000", borderWidth: 2, background: "#fafafa", display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="eyebrow">Confirm Final Award · {activeScenario.name}</div>
          <div style={{ fontSize: 13 }}>
            Awarding <strong>{formatInrCompact(activeScenario.total_cost_inr)}</strong> across{" "}
            <strong>{activeScenario.covered_lines}/{activeScenario.total_lines}</strong> lines to:{" "}
            {Object.entries(activeScenario.vendor_split)
              .map(([vc, sp]) => `Vendor ${vc} (${sp.name}, ${sp.lines_won} lines, ${formatInrCompact(sp.total_inr)})`)
              .join(" · ")}
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "minmax(180px, 240px) 1fr", gap: 8 }}>
            <input
              type="text"
              value={approverName}
              onChange={(e) => setApproverName(e.target.value)}
              placeholder="Approver name / role"
              style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 10px", fontSize: 13 }}
            />
            <input
              type="text"
              value={awardRationale}
              onChange={(e) => setAwardRationale(e.target.value)}
              placeholder="Required approval rationale (logged immutably in PostgreSQL decisions)…"
              style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 10px", fontSize: 13 }}
            />
          </div>
          {activeScenario.is_provisional && (
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, color: "#92400e" }}>
              <input type="checkbox" checked={ackProvisional} onChange={(e) => setAckProvisional(e.target.checked)} />
              I acknowledge the open provisional conditions and confirm PO-time verification before dispatch.
            </label>
          )}
          {awardMsg && <div className="mono" style={{ fontSize: 11.5, color: "#991b1b" }}>{awardMsg}</div>}
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn-primary" disabled={finalizing} onClick={handleConfirmAward}>
              {finalizing ? <InlineSpinner size={13} /> : <Award size={13} />}
              {finalizing ? "Finalizing…" : "Confirm Final Award"}
            </button>
            <button type="button" className="btn-outline" onClick={() => setFinalizeOpen(false)}>Cancel</button>
          </div>
        </div>
      )}

      {/* Weighted Vendor Scorecard (Commercial + Technical + Historical) */}
      <VendorScorecardPanel
        rfxId={rfxId}
        initialScorecard={memo.scorecard}
        onSelectWinnerForAward={async (winnerCode, excludedCodes, sc) => {
          setRunning(true);
          setAwardMsg(null);
          try {
            const solved = await runCustomScenario(rfxId, {
              name: `Weighted Scorecard Winner — Vendor ${winnerCode} (${sc.config.commercial_weight}/${sc.config.technical_weight}/${sc.config.historical_weight})`,
              qualified_only: sc.config.qualified_only,
              max_vendors: 1,
              excluded_vendors: excludedCodes,
              apply_conditional_discounts: true,
              default_freight_assumption_inr_pc: null,
              use_landed_if_known: true,
            });
            setActiveScenario(solved);
            setFinalizeOpen(true);
          } catch (e) {
            setError(e instanceof Error ? e.message : "Failed to prepare scorecard award scenario");
          } finally {
            setRunning(false);
          }
        }}
      />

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
            {running ? <InlineSpinner size={12} /> : null}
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
            Savings vs Last Year computed strictly on <strong>{activeScenario.yoy_lines_count} of {activeScenario.total_lines} comparable lines</strong>:{" "}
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
            const pending = qg.qualification_status === "pending_review";
            return (
              <div key={qg.vendor_code} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: 12.5 }}>Vendor {qg.vendor_code}</strong>
                  <span
                    className={`qual-pill ${ok ? "qualified" : pending ? "" : "disqualified"}`}
                    style={pending ? { background: "#fff6e0", color: "#92400e", borderColor: "#fcd34d" } : undefined}
                  >
                    {ok ? <ShieldCheck size={10} /> : pending ? <AlertTriangle size={10} /> : <ShieldAlert size={10} />}
                    {qg.qualification_status.replace("_", " ")}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--body-muted)", marginTop: 4 }}>
                  Mandatory: {qg.reasons.mandatory_passed ?? 0}/{qg.reasons.mandatory_total ?? 0}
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
