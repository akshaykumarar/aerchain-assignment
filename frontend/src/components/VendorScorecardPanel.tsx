import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Award,
  ChevronDown,
  ChevronUp,
  Save,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import { fetchVendorScorecard, saveScorecardConfig } from "../api/client";
import type { ScorecardVendorRow, VendorScorecardResponse } from "../types/phase4";
import { InlineSpinner, SkeletonTable } from "./LoadingState";

function fmtScore(val: string | null): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  return Number.isFinite(n) ? n.toFixed(2) : val;
}

function fmtUnitInr(val: string | null): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  return Number.isFinite(n) ? `₹${n.toFixed(2)}` : val;
}

function QualBadge({ status }: { status: string }) {
  if (status === "qualified") {
    return (
      <span className="qual-pill qualified">
        <ShieldCheck size={10} /> QUALIFIED
      </span>
    );
  }
  if (status === "pending_review") {
    return (
      <span
        className="qual-pill"
        style={{ background: "#fff6e0", color: "#92400e", borderColor: "#fcd34d" }}
      >
        <AlertTriangle size={10} /> PENDING REVIEW
      </span>
    );
  }
  return (
    <span className="qual-pill disqualified">
      <ShieldAlert size={10} /> DISQUALIFIED
    </span>
  );
}

export function VendorScorecardPanel({
  rfxId,
  initialScorecard,
  onSelectWinnerForAward,
}: {
  rfxId: string;
  initialScorecard?: VendorScorecardResponse | null;
  onSelectWinnerForAward?: (winnerVendorCode: string, excludedCodes: string[], scorecard: VendorScorecardResponse) => void;
}) {
  const [scorecard, setScorecard] = useState<VendorScorecardResponse | null>(initialScorecard ?? null);
  const [loading, setLoading] = useState(!initialScorecard);
  const [previewing, setPreviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [expandedVendor, setExpandedVendor] = useState<string | null>(null);

  const [cw, setCw] = useState(initialScorecard?.config.commercial_weight ?? "35");
  const [tw, setTw] = useState(initialScorecard?.config.technical_weight ?? "35");
  const [hw, setHw] = useState(initialScorecard?.config.historical_weight ?? "30");
  const [costBasis, setCostBasis] = useState<"tco_if_known" | "landed_if_known" | "base">(
    initialScorecard?.config.cost_basis ?? "tco_if_known"
  );
  const [qualifiedOnly, setQualifiedOnly] = useState(initialScorecard?.config.qualified_only ?? true);

  useEffect(() => {
    if (initialScorecard) {
      setScorecard(initialScorecard);
      setCw(initialScorecard.config.commercial_weight);
      setTw(initialScorecard.config.technical_weight);
      setHw(initialScorecard.config.historical_weight);
      setCostBasis(initialScorecard.config.cost_basis);
      setQualifiedOnly(initialScorecard.config.qualified_only);
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    fetchVendorScorecard(rfxId)
      .then((res) => {
        if (!active) return;
        setScorecard(res);
        setCw(res.config.commercial_weight);
        setTw(res.config.technical_weight);
        setHw(res.config.historical_weight);
        setCostBasis(res.config.cost_basis);
        setQualifiedOnly(res.config.qualified_only);
      })
      .catch((e) => {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Failed to load weighted scorecard");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [rfxId, initialScorecard]);

  const weightSum = Number(cw || 0) + Number(tw || 0) + Number(hw || 0);
  const sumValid = Number.isFinite(weightSum) && Math.abs(weightSum - 100) <= 0.05;

  const runPreview = async (
    nextCw = cw,
    nextTw = tw,
    nextHw = hw,
    nextBasis = costBasis,
    nextQual = qualifiedOnly
  ) => {
    const sum = Number(nextCw || 0) + Number(nextTw || 0) + Number(nextHw || 0);
    if (!Number.isFinite(sum) || Math.abs(sum - 100) > 0.05) {
      setError(`Weights must sum to 100% (currently ${sum.toFixed(2)}%).`);
      return;
    }
    setPreviewing(true);
    setError(null);
    setNote(null);
    try {
      const res = await fetchVendorScorecard(rfxId, {
        commercial_weight: nextCw,
        technical_weight: nextTw,
        historical_weight: nextHw,
        cost_basis: nextBasis,
        qualified_only: nextQual,
      });
      setScorecard(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Preview failed");
    } finally {
      setPreviewing(false);
    }
  };

  const handleSave = async () => {
    if (!sumValid) {
      setError(`Weights must sum to 100% (currently ${weightSum.toFixed(2)}%).`);
      return;
    }
    setSaving(true);
    setError(null);
    setNote(null);
    try {
      const res = await saveScorecardConfig(rfxId, {
        commercial_weight: Number(cw),
        technical_weight: Number(tw),
        historical_weight: Number(hw),
        cost_basis: costBasis,
        qualified_only: qualifiedOnly,
      });
      setScorecard(res);
      setNote(`Saved weights (${res.config.commercial_weight}/${res.config.technical_weight}/${res.config.historical_weight}) & logged audit event.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save weights");
    } finally {
      setSaving(false);
    }
  };

  if (loading && !scorecard) {
    return (
      <div className="section-card" style={{ display: "grid", gap: 10 }}>
        <div className="eyebrow" style={{ color: "var(--body-muted)" }}>
          Weighted Vendor Scorecard (Commercial · Technical · Historical)
        </div>
        <SkeletonTable rows={4} cols={6} />
      </div>
    );
  }

  if (!scorecard) return null;

  const { leaders } = scorecard;
  const bestOverall = leaders.best_overall;

  const handleAwardWinner = () => {
    if (!bestOverall || !onSelectWinnerForAward) return;
    const excluded = scorecard.vendors
      .filter((v) => v.vendor_code !== bestOverall.vendor_code)
      .map((v) => v.vendor_code);
    onSelectWinnerForAward(bestOverall.vendor_code, excluded, scorecard);
  };

  return (
    <div className="section-card" style={{ display: "grid", gap: 14 }}>
      {/* Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow" style={{ color: "#2e2689", display: "flex", alignItems: "center", gap: 5 }}>
            <SlidersHorizontal size={12} /> WEIGHTED VENDOR SCORECARD (0–100 SCALE)
          </div>
          <div style={{ fontSize: 13, color: "var(--body-muted)", marginTop: 3 }}>
            Ranks vendors across Commercial price + coverage, Technical compliance + proofs, and org-wide Historical reliability.
            Missing pillars stay honestly blank and renormalize with a <strong>PROVISIONAL</strong> badge.
          </div>
        </div>
        {bestOverall && onSelectWinnerForAward && (
          <button type="button" className="btn-primary" onClick={handleAwardWinner}>
            <Award size={13} /> Finalize Award to Vendor {bestOverall.vendor_code}
          </button>
        )}
      </div>

      {/* Presets & Weight Controls */}
      <div style={{ background: "#fafafa", border: "1px solid var(--hairline)", borderRadius: 4, padding: 12, display: "grid", gap: 10 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
            <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Presets:</span>
            {scorecard.presets.map((p) => {
              const active =
                Number(cw) === Number(p.commercial_weight) &&
                Number(tw) === Number(p.technical_weight) &&
                Number(hw) === Number(p.historical_weight);
              return (
                <button
                  key={p.key}
                  type="button"
                  className={active ? "btn-primary" : "btn-outline"}
                  style={{ padding: "4px 10px", fontSize: 10.5 }}
                  disabled={previewing || saving}
                  onClick={() => {
                    setCw(p.commercial_weight);
                    setTw(p.technical_weight);
                    setHw(p.historical_weight);
                    void runPreview(p.commercial_weight, p.technical_weight, p.historical_weight, costBasis, qualifiedOnly);
                  }}
                >
                  {p.label} ({p.commercial_weight}/{p.technical_weight}/{p.historical_weight})
                </button>
              );
            })}
          </div>
          <span
            className="mono"
            style={{
              fontSize: 11,
              fontWeight: 500,
              color: sumValid ? "#065f46" : "#991b1b",
            }}
          >
            Total: {Number.isFinite(weightSum) ? weightSum.toFixed(2) : "—"}%
          </span>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end" }}>
          <label style={{ display: "grid", gap: 2 }}>
            <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Commercial %</span>
            <input
              type="number"
              min={0}
              max={100}
              step="1"
              value={cw}
              onChange={(e) => setCw(e.target.value)}
              style={{ width: 92, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontFamily: "var(--font-mono)", fontSize: 12 }}
            />
          </label>
          <label style={{ display: "grid", gap: 2 }}>
            <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Technical %</span>
            <input
              type="number"
              min={0}
              max={100}
              step="1"
              value={tw}
              onChange={(e) => setTw(e.target.value)}
              style={{ width: 92, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontFamily: "var(--font-mono)", fontSize: 12 }}
            />
          </label>
          <label style={{ display: "grid", gap: 2 }}>
            <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Historical %</span>
            <input
              type="number"
              min={0}
              max={100}
              step="1"
              value={hw}
              onChange={(e) => setHw(e.target.value)}
              style={{ width: 92, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontFamily: "var(--font-mono)", fontSize: 12 }}
            />
          </label>
          <label style={{ display: "grid", gap: 2 }}>
            <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Cost Basis</span>
            <select
              value={costBasis}
              onChange={(e) => setCostBasis(e.target.value as "tco_if_known" | "landed_if_known" | "base")}
              style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 8px", fontSize: 12 }}
            >
              <option value="tco_if_known">TCO (if known)</option>
              <option value="landed_if_known">Landed (if known)</option>
              <option value="base">Base ex-tax</option>
            </select>
          </label>
          <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12, paddingBottom: 6 }}>
            <input
              type="checkbox"
              checked={qualifiedOnly}
              onChange={(e) => setQualifiedOnly(e.target.checked)}
            />
            Qualified only for #1
          </label>
          <button
            type="button"
            className="btn-outline"
            disabled={!sumValid || previewing || saving}
            onClick={() => void runPreview()}
          >
            {previewing ? <InlineSpinner size={11} /> : null}
            {previewing ? "Recalculating…" : "Preview"}
          </button>
          <button
            type="button"
            className="btn-primary"
            style={{ padding: "6px 12px", fontSize: 11 }}
            disabled={!sumValid || saving || previewing}
            onClick={() => void handleSave()}
          >
            {saving ? <InlineSpinner size={11} /> : <Save size={11} />}
            {saving ? "Saving…" : "Save Weights"}
          </button>
        </div>

        {error && <div className="mono" style={{ fontSize: 11, color: "#991b1b" }}>{error}</div>}
        {note && <div className="mono" style={{ fontSize: 11, color: "#065f46" }}>{note}</div>}
      </div>

      {/* Winner Summary Tiles */}
      <div className="scorecard-leaders">
        <div className="kpi-tile" style={{ padding: "11px 13px" }}>
          <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Lowest Unit Cost</div>
          <div style={{ fontSize: 15, fontWeight: 600, marginTop: 4 }}>
            {leaders.lowest_cost ? `Vendor ${leaders.lowest_cost.vendor_code}` : "—"}
          </div>
          <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 2 }}>
            {leaders.lowest_cost ? `${fmtUnitInr(leaders.lowest_cost.avg_unit_inr)}/u avg` : "No priced quotes"}
          </div>
        </div>
        <div className="kpi-tile" style={{ padding: "11px 13px" }}>
          <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Best Technical</div>
          <div style={{ fontSize: 15, fontWeight: 600, marginTop: 4 }}>
            {leaders.best_technical ? `Vendor ${leaders.best_technical.vendor_code}` : "—"}
          </div>
          <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 2 }}>
            {leaders.best_technical ? `${fmtScore(leaders.best_technical.metric_value)} / 100` : "No submissions"}
          </div>
        </div>
        <div className="kpi-tile" style={{ padding: "11px 13px" }}>
          <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Best Historical</div>
          <div style={{ fontSize: 15, fontWeight: 600, marginTop: 4 }}>
            {leaders.best_historical ? `Vendor ${leaders.best_historical.vendor_code}` : "—"}
          </div>
          <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 2 }}>
            {leaders.best_historical ? `${fmtScore(leaders.best_historical.metric_value)} / 100` : "Insufficient data"}
          </div>
        </div>
        <div className="kpi-tile mint" style={{ padding: "11px 13px" }}>
          <div className="eyebrow" style={{ fontSize: 9.5, color: "#010120" }}>Best Overall (Weighted)</div>
          <div style={{ fontSize: 15, fontWeight: 600, marginTop: 4 }}>
            {bestOverall ? `Vendor ${bestOverall.vendor_code}` : "—"}
          </div>
          <div className="mono" style={{ fontSize: 10.5, color: "#0f172a", marginTop: 2 }}>
            {bestOverall
              ? `${fmtScore(bestOverall.overall_score)} / 100${bestOverall.coverage_pct && Number(bestOverall.coverage_pct) < 100 ? ` · ${bestOverall.coverage_pct}% cov` : ""}`
              : "No eligible winner"}
          </div>
        </div>
      </div>

      {scorecard.divergence_note && (
        <div
          style={{
            background: "#ecebff",
            border: "1px solid #bdbbff",
            color: "#2e2689",
            borderRadius: 4,
            padding: "9px 12px",
            fontSize: 12.5,
          }}
        >
          <strong>Why not lowest cost alone?</strong> {scorecard.divergence_note}
        </div>
      )}

      {/* Ranked Table */}
      {previewing ? (
        <SkeletonTable rows={Math.max(3, scorecard.vendors.length)} cols={6} />
      ) : (
        <div className="grid-shell">
          <table className="comp-grid" style={{ fontSize: 12 }}>
            <thead>
              <tr>
                <th>Rank</th>
                <th>Vendor</th>
                <th>Commercial ({scorecard.config.commercial_weight}%)</th>
                <th>Technical ({scorecard.config.technical_weight}%)</th>
                <th>Historical ({scorecard.config.historical_weight}%)</th>
                <th style={{ minWidth: 165 }}>Weighted Total</th>
              </tr>
            </thead>
            <tbody>
              {scorecard.vendors.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", color: "var(--body-muted)", padding: 18 }}>
                    No suppliers linked to this RFx yet.
                  </td>
                </tr>
              )}
              {scorecard.vendors.map((v: ScorecardVendorRow) => {
                const isExp = expandedVendor === v.vendor_id;
                const commContrib = Number(v.contributions.commercial || 0);
                const techContrib = Number(v.contributions.technical || 0);
                const histContrib = Number(v.contributions.historical || 0);
                const isWinner = bestOverall?.vendor_code === v.vendor_code;
                return (
                  <tr
                    key={v.vendor_id}
                    style={{
                      background: isWinner ? "#f0fdfa" : undefined,
                      opacity: v.eligible_for_winner ? 1 : 0.78,
                    }}
                  >
                    <td className="mono" style={{ fontWeight: 600 }}>
                      {v.rank != null ? `#${v.rank}` : "—"}
                    </td>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <strong>Vendor {v.vendor_code}</strong>
                        <span style={{ color: "var(--body-muted)", fontSize: 11.5 }}>{v.vendor_name}</span>
                      </div>
                      <div style={{ display: "flex", gap: 5, alignItems: "center", marginTop: 4, flexWrap: "wrap" }}>
                        <QualBadge status={v.qualification_status} />
                        {v.is_provisional_score && (
                          <span
                            className="mono"
                            style={{
                              fontSize: 9,
                              padding: "1px 5px",
                              borderRadius: 3,
                              background: "#fff6e0",
                              color: "#92400e",
                              border: "1px solid #fcd34d",
                            }}
                          >
                            {v.pillars_available} PILLARS · PROVISIONAL
                          </span>
                        )}
                      </div>
                    </td>
                    <td>
                      <div className="mono" style={{ fontWeight: 600 }}>{fmtScore(v.commercial.score)}</div>
                      <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                        {v.commercial.avg_unit_inr ? `${fmtUnitInr(v.commercial.avg_unit_inr)}/u · ` : ""}
                        {v.commercial.priced_clean_lines}/{v.commercial.total_lines} lines
                      </div>
                    </td>
                    <td>
                      <div className="mono" style={{ fontWeight: 600 }}>{fmtScore(v.technical.score)}</div>
                      <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                        Mand {v.technical.mandatory_passed}/{v.technical.mandatory_total}
                        {v.technical.proofs_total > 0 ? ` · Proofs ${v.technical.proofs_verified}/${v.technical.proofs_total}` : ""}
                      </div>
                    </td>
                    <td>
                      <div className="mono" style={{ fontWeight: 600 }}>
                        {v.historical.score !== null ? fmtScore(v.historical.score) : "Insufficient Data"}
                      </div>
                      <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                        {v.historical.tier}
                        {v.historical.scored_notes > 0 ? ` · ${v.historical.scored_notes} notes` : ""}
                      </div>
                    </td>
                    <td>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                        <span className="mono" style={{ fontSize: 15, fontWeight: 600 }}>
                          {fmtScore(v.overall_score)}
                        </span>
                        <button
                          type="button"
                          className="btn-outline"
                          style={{ padding: "2px 6px", fontSize: 9.5 }}
                          onClick={() => setExpandedVendor(isExp ? null : v.vendor_id)}
                        >
                          {isExp ? <ChevronUp size={10} /> : <ChevronDown size={10} />}
                          {isExp ? "Hide" : "Why"}
                        </button>
                      </div>
                      <div className="scorecard-bar" style={{ marginTop: 5 }} title={`Commercial ${commContrib} · Technical ${techContrib} · Historical ${histContrib}`}>
                        <div className="scorecard-bar-comm" style={{ width: `${Math.min(100, commContrib)}%` }} />
                        <div className="scorecard-bar-tech" style={{ width: `${Math.min(100, techContrib)}%` }} />
                        <div className="scorecard-bar-hist" style={{ width: `${Math.min(100, histContrib)}%` }} />
                      </div>
                      {isExp && (
                        <div style={{ marginTop: 8, padding: 8, background: "#fafafa", border: "1px solid var(--hairline)", borderRadius: 4, fontSize: 10.5, display: "grid", gap: 4 }}>
                          <div className="mono"><strong>Total:</strong> {v.overall_formula}</div>
                          <div className="mono"><strong>Comm:</strong> {v.commercial.formula}</div>
                          <div className="mono"><strong>Tech:</strong> {v.technical.formula}</div>
                          <div className="mono"><strong>Hist:</strong> {v.historical.formula}</div>
                          {v.scoring_note && <div style={{ color: "#92400e" }}>{v.scoring_note}</div>}
                          {v.technical.failures.length > 0 && (
                            <div style={{ color: "#991b1b" }}>
                              <strong>Gaps:</strong> {v.technical.failures.join(" · ")}
                            </div>
                          )}
                          {v.historical.top_watchouts.length > 0 && (
                            <div style={{ color: "#9a3412" }}>
                              <strong>History Watchouts:</strong> {v.historical.top_watchouts.join(" · ")}
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Color Legend for Stacked Bar */}
      <div className="mono" style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 10, color: "var(--body-muted)" }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <span style={{ width: 9, height: 9, background: "#010120", borderRadius: 2, display: "inline-block" }} /> Commercial
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <span style={{ width: 9, height: 9, background: "#0d9488", borderRadius: 2, display: "inline-block" }} /> Technical
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <span style={{ width: 9, height: 9, background: "#5b52d6", borderRadius: 2, display: "inline-block" }} /> Historical
        </span>
      </div>
    </div>
  );
}
