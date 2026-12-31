import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronUp, Calculator, Scale } from "lucide-react";
import { InlineSpinner, SkeletonTable } from "./LoadingState";

interface TcoVendor {
  vendor_code: string;
  vendor_name: string;
  origin_city: string;
  origin_state: string;
  origin_country: string;
  cross_border_kind: string;
  shipping_responsibility: string;
  lead_time_days: number | null;
  lead_time_status: string;
  credit_days: number | null;
  credit_status: string;
  toll_duty_pct: string | null;
  toll_duty_fixed_inr: string | null;
  toll_duty_status: string;
  total_base_inr: string | null;
  total_tco_inr: string | null;
  total_toll_duty_inr: string | null;
  total_credit_cost_inr: string | null;
  total_lead_time_cost_inr: string | null;
  qualification_status: string;
}

interface FlipThreshold {
  line_number: number;
  item_code: string;
  description: string;
  winner_vendor: string;
  winner_unit_inr: string;
  runner_up_vendor: string;
  runner_up_unit_inr: string;
  flip_gap_per_pc_inr: string;
  flip_gap_annual_inr: string;
  winner_freight_basis: string;
  winner_status: string;
  is_fragile: boolean;
  explanation: string;
}

interface RuleOutcome {
  vendor_code: string;
  item_code: string;
  description: string;
  status: string;
  resolved_price_inr: string | null;
  spread_inr?: string;
  formula: string;
  flags: string[];
}

export function TcoAssumptionsPanel({
  rfxId,
  vendors,
}: {
  rfxId: string;
  vendors: { id: string; vendor_code: string; name: string }[];
}) {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState({
    buyer_state: "",
    buyer_country: "IN",
    cost_of_capital_pct_annual: "0",
    target_lead_time_days: "",
    delay_cost_pct_per_day: "0",
    credit_benchmark_days: "30",
  });
  const [tcoVendors, setTcoVendors] = useState<TcoVendor[]>([]);
  const [flips, setFlips] = useState<FlipThreshold[]>([]);
  const [loadingTco, setLoadingTco] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resolvingRule, setResolvingRule] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const [ruleDraft, setRuleDraft] = useState({
    vendor_id: "",
    scope_type: "category",
    scope_value: "paper_products",
    operator: "percent_delta",
    adjustment_value: "5",
    raw_span: "+5% increase for paper products",
  });
  const [ruleOutcomes, setRuleOutcomes] = useState<RuleOutcome[]>([]);

  const load = useCallback(async () => {
    setLoadingTco(true);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/tco`);
      if (!res.ok) return;
      const d = await res.json();
      setConfig({
        buyer_state: d.config.buyer_state || "",
        buyer_country: d.config.buyer_country || "IN",
        cost_of_capital_pct_annual: d.config.cost_of_capital_pct_annual || "0",
        target_lead_time_days: d.config.target_lead_time_days != null ? String(d.config.target_lead_time_days) : "",
        delay_cost_pct_per_day: d.config.delay_cost_pct_per_day || "0",
        credit_benchmark_days: String(d.config.credit_benchmark_days ?? 30),
      });
      setTcoVendors(d.vendors || []);
      setFlips(d.flip_thresholds || []);
      if (!ruleDraft.vendor_id && vendors.length > 0) {
        setRuleDraft((p) => ({ ...p, vendor_id: vendors[0].id }));
      }
    } finally {
      setLoadingTco(false);
    }
  }, [rfxId, vendors, ruleDraft.vendor_id]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const handleSaveConfig = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/tco/config`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          buyer_state: config.buyer_state,
          buyer_country: config.buyer_country,
          cost_of_capital_pct_annual: Number(config.cost_of_capital_pct_annual || 0),
          target_lead_time_days: config.target_lead_time_days === "" ? null : Number(config.target_lead_time_days),
          delay_cost_pct_per_day: Number(config.delay_cost_pct_per_day || 0),
          credit_benchmark_days: Number(config.credit_benchmark_days || 30),
        }),
      });
      if (res.ok) {
        await load();
        setMsg("TCO assumptions saved & recalculated in pure Decimal.");
      }
    } finally {
      setSaving(false);
    }
  };

  const handleAddAndResolveRule = async () => {
    if (!ruleDraft.vendor_id) return;
    setResolvingRule(true);
    try {
      await fetch(`/api/rfx/${rfxId}/relative-rules`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...ruleDraft,
          adjustment_value: ruleDraft.operator === "exact_same" ? null : Number(ruleDraft.adjustment_value),
        }),
      });
      const res = await fetch(`/api/rfx/${rfxId}/relative-rules/resolve`, { method: "POST" });
      if (res.ok) setRuleOutcomes(await res.json());
    } finally {
      setResolvingRule(false);
    }
  };

  return (
    <div className="section-card" style={{ marginBottom: 14 }}>
      <button
        onClick={() => setOpen((o) => !o)}
        style={{ width: "100%", display: "flex", justifyContent: "space-between", alignItems: "center", background: "transparent", border: "none", padding: 0, cursor: "pointer" }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Calculator size={15} />
          <strong style={{ fontSize: 13.5 }}>TCO Workbench (Location · Tolls/Duties · Credit · Lead Time · Flip Thresholds · Relative Rules)</strong>
        </div>
        {open ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
      </button>

      {open && (
        <div style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 14 }}>
          {msg && <div className="mono" style={{ fontSize: 11, color: "#065f46", background: "#e4fbf7", padding: "6px 8px", borderRadius: 4 }}>{msg}</div>}

          {/* Explicit buyer TCO knobs */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))", gap: 8, alignItems: "end" }}>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Buyer State</span>
              <input value={config.buyer_state} onChange={(e) => setConfig((p) => ({ ...p, buyer_state: e.target.value }))} placeholder="e.g., Maharashtra" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Buyer Country</span>
              <input value={config.buyer_country} onChange={(e) => setConfig((p) => ({ ...p, buyer_country: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Cost of Capital % p.a. (0=off)</span>
              <input type="number" step="0.5" value={config.cost_of_capital_pct_annual} onChange={(e) => setConfig((p) => ({ ...p, cost_of_capital_pct_annual: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Benchmark Credit Days</span>
              <input type="number" value={config.credit_benchmark_days} onChange={(e) => setConfig((p) => ({ ...p, credit_benchmark_days: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Target Lead Time (days)</span>
              <input type="number" value={config.target_lead_time_days} onChange={(e) => setConfig((p) => ({ ...p, target_lead_time_days: e.target.value }))} placeholder="e.g., 10" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Delay Cost %/day (0=off)</span>
              <input type="number" step="0.05" value={config.delay_cost_pct_per_day} onChange={(e) => setConfig((p) => ({ ...p, delay_cost_pct_per_day: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
            </label>
            <button className="btn-primary" disabled={saving} onClick={() => void handleSaveConfig()}>
              {saving ? <InlineSpinner size={12} /> : null}
              {saving ? "Calculating…" : "Recalc TCO"}
            </button>
          </div>

          {/* Vendor TCO Summary */}
          {loadingTco && tcoVendors.length === 0 ? (
            <SkeletonTable rows={3} cols={6} />
          ) : (
          <div className="grid-shell">
            <table className="comp-grid" style={{ fontSize: 11.5 }}>
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th>Origin &amp; Route</th>
                  <th>Shipping Resp.</th>
                  <th>Lead Time</th>
                  <th>Credit</th>
                  <th>Tolls/Duty</th>
                  <th>Credit Cost</th>
                  <th>Delay Cost</th>
                  <th>Base Spend</th>
                  <th>Total TCO</th>
                </tr>
              </thead>
              <tbody>
                {tcoVendors.map((v) => (
                  <tr key={v.vendor_code}>
                    <td><strong>{v.vendor_code}</strong> · {v.vendor_name}</td>
                    <td className="mono">{v.origin_city || "—"} {v.origin_state || ""} ({v.cross_border_kind})</td>
                    <td className="mono">{v.shipping_responsibility}</td>
                    <td className="mono">{v.lead_time_days != null ? `${v.lead_time_days}d (${v.lead_time_status})` : "missing"}</td>
                    <td className="mono">{v.credit_days != null ? `Net ${v.credit_days}d (${v.credit_status})` : "missing"}</td>
                    <td className="mono">{v.total_toll_duty_inr ? `₹${Number(v.total_toll_duty_inr).toLocaleString("en-IN")}` : "—"}</td>
                    <td className="mono">{v.total_credit_cost_inr ? `₹${Number(v.total_credit_cost_inr).toLocaleString("en-IN")}` : "—"}</td>
                    <td className="mono">{v.total_lead_time_cost_inr ? `₹${Number(v.total_lead_time_cost_inr).toLocaleString("en-IN")}` : "—"}</td>
                    <td className="mono">{v.total_base_inr ? `₹${Number(v.total_base_inr).toLocaleString("en-IN")}` : "—"}</td>
                    <td className="mono"><strong>{v.total_tco_inr ? `₹${Number(v.total_tco_inr).toLocaleString("en-IN")}` : "—"}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          )}

          {/* Ranking-Stability Flip Thresholds */}
          {flips.length > 0 && (
            <div>
              <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 6, display: "flex", alignItems: "center", gap: 6 }}>
                <Scale size={12} /> RANKING-STABILITY FLIP THRESHOLDS (TOP {Math.min(flips.length, 6)})
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))", gap: 8 }}>
                {flips.slice(0, 6).map((f) => (
                  <div key={f.line_number} style={{ border: f.is_fragile ? "1px solid #f59e0b" : "1px solid var(--hairline)", background: f.is_fragile ? "#fffbeb" : "#f8fafc", borderRadius: 4, padding: 8, fontSize: 11.5 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>L{f.line_number}: {f.item_code}</strong>
                      {f.is_fragile && <span className="mono" style={{ fontSize: 9.5, color: "#92400e" }}><AlertTriangle size={10} style={{ verticalAlign: "middle" }} /> FRAGILE</span>}
                    </div>
                    <div style={{ marginTop: 3 }}>{f.explanation}</div>
                    <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 2 }}>
                      Annual swing threshold: ₹{Number(f.flip_gap_annual_inr).toLocaleString("en-IN")}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Relative Commercial Rules Tester */}
          <div style={{ borderTop: "1px solid var(--hairline)", paddingTop: 10 }}>
            <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 6 }}>
              RELATIVE PRICING RULES (e.g., +10% vs last year, −15% plastics, +5% paper products, +10% packing tape)
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "150px 115px 135px 120px 80px 1fr auto", gap: 6 }}>
              <select value={ruleDraft.vendor_id} onChange={(e) => setRuleDraft((p) => ({ ...p, vendor_id: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }}>
                {vendors.map((v) => <option key={v.id} value={v.id}>{v.vendor_code} · {v.name}</option>)}
              </select>
              <select value={ruleDraft.scope_type} onChange={(e) => setRuleDraft((p) => ({ ...p, scope_type: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }}>
                <option value="all_items">All Items</option>
                <option value="category">Category</option>
                <option value="sku">SKU / Code</option>
                <option value="ply">Ply</option>
              </select>
              <input value={ruleDraft.scope_value} onChange={(e) => setRuleDraft((p) => ({ ...p, scope_value: e.target.value }))} placeholder="paper_products" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
              <select value={ruleDraft.operator} onChange={(e) => setRuleDraft((p) => ({ ...p, operator: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }}>
                <option value="percent_delta">% Delta</option>
                <option value="abs_delta">Abs Delta (₹)</option>
                <option value="exact_same">Same as LY</option>
              </select>
              <input value={ruleDraft.adjustment_value} onChange={(e) => setRuleDraft((p) => ({ ...p, adjustment_value: e.target.value }))} disabled={ruleDraft.operator === "exact_same"} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
              <input value={ruleDraft.raw_span} onChange={(e) => setRuleDraft((p) => ({ ...p, raw_span: e.target.value }))} placeholder="Verbatim clause" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
              <button className="btn-outline" style={{ padding: "5px 10px", fontSize: 11.5 }} disabled={resolvingRule} onClick={() => void handleAddAndResolveRule()}>
                {resolvingRule ? <InlineSpinner size={11} /> : null} {resolvingRule ? "Resolving…" : "Add & Resolve"}
              </button>
            </div>
            {ruleOutcomes.length > 0 && (
              <div style={{ marginTop: 8, maxHeight: 150, overflowY: "auto", fontSize: 11.5 }} className="mono">
                {ruleOutcomes.slice(0, 12).map((o, i) => (
                  <div key={i} style={{ padding: "3px 0", borderBottom: "1px dashed var(--hairline)" }}>
                    [{o.status.toUpperCase()}] {o.vendor_code} · {o.item_code}: {o.formula}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
