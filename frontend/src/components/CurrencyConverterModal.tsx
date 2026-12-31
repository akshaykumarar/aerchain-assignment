import { useEffect, useState } from "react";
import { RefreshCw, X } from "lucide-react";
import { fetchCurrencyConfig, saveCurrencyConfig, type CurrencyConfigResponse } from "../api/client";
import { InlineSpinner, LoadingBanner, SkeletonGrid } from "./LoadingState";

interface CurrencyConverterModalProps {
  rfxId: string;
  displayRef: string;
  onClose: () => void;
  onSaved: (message: string) => Promise<void>;
}

function previewInr(amountStr: string, rateStr: string): string {
  const amt = Number(amountStr);
  const rate = Number(rateStr);
  if (!Number.isFinite(amt) || !Number.isFinite(rate) || amt <= 0 || rate <= 0) {
    return "—";
  }
  return `₹${(amt * rate).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function CurrencyConverterModal({ rfxId, displayRef, onClose, onSaved }: CurrencyConverterModalProps) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [config, setConfig] = useState<CurrencyConfigResponse | null>(null);

  const [usdAmount, setUsdAmount] = useState("100");
  const [usdRate, setUsdRate] = useState("86.50");
  const [usdSource, setUsdSource] = useState("Reference rate (editable buyer assumption)");
  const [usdDate, setUsdDate] = useState("2026-10-15");

  const [eurAmount, setEurAmount] = useState("100");
  const [eurRate, setEurRate] = useState("93.50");
  const [eurSource, setEurSource] = useState("Reference rate (editable buyer assumption)");
  const [eurDate, setEurDate] = useState("2026-10-15");

  const [rationale, setRationale] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchCurrencyConfig(rfxId)
      .then((cfg) => {
        if (!active) return;
        setConfig(cfg);
        setUsdAmount(cfg.usd.default_amount);
        setUsdRate(cfg.usd.rate_inr);
        setUsdSource(cfg.usd.rate_source);
        setUsdDate(cfg.usd.effective_date);
        setEurAmount(cfg.eur.default_amount);
        setEurRate(cfg.eur.rate_inr);
        setEurSource(cfg.eur.rate_source);
        setEurDate(cfg.eur.effective_date);
      })
      .catch((e) => {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Failed to load currency configuration");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [rfxId]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const nums = [
      ["USD amount", Number(usdAmount)],
      ["USD → INR rate", Number(usdRate)],
      ["EUR amount", Number(eurAmount)],
      ["EUR → INR rate", Number(eurRate)],
    ] as const;
    for (const [label, val] of nums) {
      if (!Number.isFinite(val) || val <= 0) {
        setError(`${label} must be a positive number.`);
        return;
      }
    }

    setSaving(true);
    try {
      const saved = await saveCurrencyConfig(rfxId, {
        usd_rate_inr: usdRate.trim(),
        usd_default_amount: usdAmount.trim(),
        usd_rate_source: usdSource.trim() || "Buyer updated reference rate",
        usd_effective_date: usdDate,
        eur_rate_inr: eurRate.trim(),
        eur_default_amount: eurAmount.trim(),
        eur_rate_source: eurSource.trim() || "Buyer updated reference rate",
        eur_effective_date: eurDate,
        rationale: rationale.trim() || "Buyer updated USD/EUR currency conversion settings",
      });
      setConfig(saved);
      await onSaved(
        `${displayRef} currency settings saved (1 USD = ₹${Number(saved.usd.rate_inr).toFixed(2)}, 1 EUR = ₹${Number(saved.eur.rate_inr).toFixed(2)}) and recalculated.`
      );
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save currency settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="drawer-scrim" onClick={() => !saving && onClose()}>
      <div
        className="section-card"
        style={{ width: 640, maxWidth: "94vw", maxHeight: "90vh", overflowY: "auto", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>{displayRef} · Currency Converter &amp; FX Assumptions</div>
            <h3 style={{ margin: "4px 0 4px", fontSize: 18, fontWeight: 500 }}>USD &amp; EUR → INR Configuration</h3>
            <p style={{ margin: 0, fontSize: 12, color: "var(--body-muted)" }}>
              Rates are editable assumptions persisted in PostgreSQL with immutable audit history. Saving recalculates normalized values, issues, and award scenarios.
            </p>
          </div>
          <button className="btn-outline" onClick={onClose} disabled={saving} aria-label="Close"><X size={14} /></button>
        </div>

        {loading && (
          <div style={{ padding: "16px 0", display: "grid", gap: 12 }}>
            <LoadingBanner label="Loading Saved FX Configuration" detail="Fetching USD & EUR reference rates and audit history…" />
            <SkeletonGrid count={2} minWidth={240} />
          </div>
        )}

        {!loading && (
          <form onSubmit={(e) => void handleSave(e)} style={{ marginTop: 14, display: "grid", gap: 14 }}>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}>
              {/* USD Card */}
              <div style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: 12, display: "grid", gap: 8 }}>
                <div className="eyebrow" style={{ color: "#2e2689" }}>USD → INR</div>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Default input amount (USD)</span>
                  <input type="number" step="0.01" min="0.01" value={usdAmount} onChange={(e) => setUsdAmount(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Exchange rate (₹ per 1 USD)</span>
                  <input type="number" step="0.01" min="0.01" value={usdRate} onChange={(e) => setUsdRate(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Effective date</span>
                  <input type="date" value={usdDate} onChange={(e) => setUsdDate(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Rate source</span>
                  <input type="text" value={usdSource} onChange={(e) => setUsdSource(e.target.value)} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <div className="mono" style={{ background: "#c8f6f9", color: "#010120", padding: "8px 10px", borderRadius: 4, fontSize: 12.5, fontWeight: 600 }}>
                  {usdAmount || "0"} USD = {previewInr(usdAmount, usdRate)}
                </div>
              </div>

              {/* EUR Card */}
              <div style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: 12, display: "grid", gap: 8 }}>
                <div className="eyebrow" style={{ color: "#2e2689" }}>EUR → INR</div>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Default input amount (EUR)</span>
                  <input type="number" step="0.01" min="0.01" value={eurAmount} onChange={(e) => setEurAmount(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Exchange rate (₹ per 1 EUR)</span>
                  <input type="number" step="0.01" min="0.01" value={eurRate} onChange={(e) => setEurRate(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Effective date</span>
                  <input type="date" value={eurDate} onChange={(e) => setEurDate(e.target.value)} className="mono" style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                  <span>Rate source</span>
                  <input type="text" value={eurSource} onChange={(e) => setEurSource(e.target.value)} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                </label>
                <div className="mono" style={{ background: "#c8f6f9", color: "#010120", padding: "8px 10px", borderRadius: 4, fontSize: 12.5, fontWeight: 600 }}>
                  {eurAmount || "0"} EUR = {previewInr(eurAmount, eurRate)}
                </div>
              </div>
            </div>

            <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
              <span style={{ fontWeight: 500 }}>Change rationale (optional, recorded in immutable audit log)</span>
              <input
                type="text"
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                placeholder="e.g. Updated RBI reference rate for Q4 evaluation"
                style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
              />
            </label>

            {error && (
              <div style={{ fontSize: 12, color: "#991b1b", background: "#fee2e2", padding: "8px 10px", borderRadius: 4 }}>
                {error}
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn-outline" onClick={onClose} disabled={saving}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={saving}>
                {saving ? <InlineSpinner size={12} /> : <RefreshCw size={12} />} {saving ? "Saving & Recalculating…" : "Save & Recalculate"}
              </button>
            </div>

            {config && config.history.length > 0 && (
              <div style={{ borderTop: "1px solid var(--hairline)", paddingTop: 10 }}>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 6 }}>Recent Rate Audit History</div>
                <div style={{ display: "grid", gap: 4, maxHeight: 130, overflowY: "auto" }}>
                  {config.history.slice(0, 6).map((h) => (
                    <div key={h.id} className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                      {h.created_at.slice(0, 16).replace("T", " ")} · <strong>{h.currency_code}</strong>{" "}
                      {h.previous_rate_inr ? `₹${Number(h.previous_rate_inr).toFixed(2)} → ` : ""}
                      ₹{Number(h.new_rate_inr).toFixed(2)} (amt {Number(h.default_amount)}) · {h.rationale}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
