import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  Loader2,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  commitRandomRfx,
  fetchOrg,
  generateRandomRfxPreview,
  type OrgOffice,
  type OrgProfile,
  type RandomRfxCommitResponse,
  type RandomRfxPreview,
  type RandomRfxPreviewLine,
  type RandomRfxSpendBand,
  type RandomRfxThemeKey,
} from "../api/client";

const THEME_OPTIONS: { key: RandomRfxThemeKey; label: string; hint: string }[] = [
  { key: "random", label: "Surprise Me (Random)", hint: "Picks a realistic industry archetype at random" },
  { key: "cold_chain_dairy", label: "Cold-Chain Dairy", hint: "Chilled & frozen shippers, moisture-resistant" },
  { key: "ecommerce_d2c", label: "E-Commerce D2C", hint: "Mailers, tuck boxes, return-ready parcels" },
  { key: "pharma_export", label: "Pharma Export", hint: "Cleanroom secondary & palletized export cartons" },
  { key: "automotive_ckd", label: "Automotive CKD", hint: "Heavy 5/7-ply spares & partitioned kits" },
  { key: "craft_beverage", label: "Craft Beverages", hint: "Bottle shippers with die-cut dividers" },
  { key: "consumer_electronics", label: "Electronics", hint: "Laminated retail boxes & protective inserts" },
  { key: "agro_export", label: "Agro Export", hint: "Ventilated produce trays & bulk liners" },
  { key: "personal_care_retail", label: "Personal Care", hint: "PDQ display trays & gift mailers" },
];

const SPEND_OPTIONS: { key: RandomRfxSpendBand; label: string }[] = [
  { key: "small_25l_1cr", label: "₹25L – ₹1 Cr" },
  { key: "mid_1cr_4cr", label: "₹1 Cr – ₹4 Cr" },
  { key: "large_4cr_10cr", label: "₹4 Cr – ₹10 Cr" },
];

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `rnd-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function formatInrCompact(val: number): string {
  if (!Number.isFinite(val)) return "—";
  if (val >= 10000000) return `₹${(val / 10000000).toFixed(2)} Cr`;
  if (val >= 100000) return `₹${(val / 100000).toFixed(2)} L`;
  return `₹${val.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function RandomRfxModal({
  initialOfficeId,
  onClose,
  onCreated,
}: {
  initialOfficeId?: string;
  onClose: () => void;
  onCreated: (created: RandomRfxCommitResponse) => Promise<void>;
}) {
  const [profile, setProfile] = useState<OrgProfile | null>(null);
  const [offices, setOffices] = useState<OrgOffice[]>([]);
  const [loadingOrg, setLoadingOrg] = useState(true);

  // Step 1: Configuration
  const [theme, setTheme] = useState<RandomRfxThemeKey>("random");
  const [customHint, setCustomHint] = useState("");
  const [lineCount, setLineCount] = useState<number>(20);
  const [spendBand, setSpendBand] = useState<RandomRfxSpendBand>("mid_1cr_4cr");
  const [officeId, setOfficeId] = useState<string>(initialOfficeId || "");
  const [includeTailoredQ, setIncludeTailoredQ] = useState(true);
  const [includeBenchmarks, setIncludeBenchmarks] = useState(false);

  // Step 2: Editable preview
  const [preview, setPreview] = useState<RandomRfxPreview | null>(null);
  const [editedLines, setEditedLines] = useState<RandomRfxPreviewLine[]>([]);
  const [previewTab, setPreviewTab] = useState<"lines" | "questions">("lines");
  const [commitIdemKey, setCommitIdemKey] = useState(() => generateIdempotencyKey());

  const [generating, setGenerating] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const data = await fetchOrg();
        setProfile(data.profile);
        setOffices(data.offices || []);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not load organization offices.");
      } finally {
        setLoadingOrg(false);
      }
    })();
  }, []);

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const res = await generateRandomRfxPreview({
        theme,
        custom_hint: customHint.trim(),
        line_count: lineCount,
        spend_band: spendBand,
        delivery_office_id: officeId || null,
        include_tailored_questionnaire: includeTailoredQ,
        include_historical_benchmarks: includeBenchmarks,
      });
      setPreview(res);
      setEditedLines(res.lines);
      setPreviewTab("lines");
      setCommitIdemKey(generateIdempotencyKey());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate random RFx preview.");
    } finally {
      setGenerating(false);
    }
  };

  const liveMetrics = useMemo(() => {
    let totalSpend = 0;
    let missingWt = 0;
    const plyMix: Record<string, number> = { "3": 0, "5": 0, "7": 0 };
    for (const l of editedLines) {
      const qty = Number(l.annual_qty);
      const bench = Number(l.benchmark_inr_per_piece);
      if (Number.isFinite(qty) && Number.isFinite(bench)) {
        totalSpend += qty * bench;
      }
      if (l.item_kind === "corrugated_box" && l.nominal_weight_kg === null) missingWt += 1;
      const k = l.ply ? String(l.ply) : "other";
      plyMix[k] = (plyMix[k] || 0) + 1;
    }
    return { totalSpend, missingWt, plyMix };
  }, [editedLines]);

  const updateLine = (idx: number, patch: Partial<RandomRfxPreviewLine>) => {
    setEditedLines((prev) => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
  };

  const removeLine = (idx: number) => {
    setEditedLines((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleCommit = async () => {
    if (!preview || editedLines.length === 0) return;
    if (preview.title.trim().length < 2) {
      setError("RFx title must be at least 2 characters.");
      return;
    }
    setCommitting(true);
    setError(null);
    try {
      const created = await commitRandomRfx({
        title: preview.title.trim(),
        category: preview.category.trim() || "Corrugated Packaging",
        description: preview.description.trim(),
        buyer_contact: preview.buyer_contact.trim(),
        buyer_email: preview.buyer_email.trim(),
        delivery_office_id: preview.delivery_office_id,
        incoterm_freight_basis: preview.incoterm_freight_basis.trim(),
        tax_treatment: preview.tax_treatment.trim(),
        payment_terms: preview.payment_terms.trim(),
        validity_days: preview.validity_days,
        contract_duration_months: preview.contract_duration_months,
        theme_key: preview.theme_key,
        theme_label: preview.theme_label,
        model_id: preview.model_id,
        include_historical_benchmarks: includeBenchmarks,
        lines: editedLines.map((l) => ({
          item_code: l.item_code,
          description: l.description.trim() || l.item_code,
          item_kind: l.item_kind || "corrugated_box",
          ply: l.ply,
          length_mm: l.length_mm,
          width_mm: l.width_mm,
          height_mm: l.height_mm,
          thickness_mm: l.thickness_mm ?? null,
          dimension_spec: l.dimension_spec || "",
          flute_type: l.flute_type,
          liner_gsms: l.liner_gsms,
          flute_gsms: l.flute_gsms,
          flute_codes: l.flute_codes,
          print_spec: l.print_spec,
          is_printed: l.is_printed,
          is_die_cut: l.is_die_cut,
          has_nominal_weight: l.item_kind === "corrugated_box" && l.nominal_weight_kg !== null,
          nominal_weight_kg: l.nominal_weight_kg,
          annual_qty: l.annual_qty,
          uom: l.uom || "piece",
          notes: l.notes || "",
        })),
        questions: preview.questions.map((q) => ({
          category: q.category,
          question_text: q.question_text,
          is_mandatory: q.is_mandatory,
          requires_attachment: q.requires_attachment,
          required_cert_type: q.required_cert_type,
          expected_answer_type: q.expected_answer_type,
        })),
        idempotency_key: commitIdemKey,
      });
      await onCreated(created);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save generated RFx.");
    } finally {
      setCommitting(false);
    }
  };

  return (
    <div className="drawer-scrim" onClick={() => !generating && !committing && onClose()}>
      <div
        className="section-card"
        style={{
          width: preview ? 1040 : 680,
          maxWidth: "96vw",
          maxHeight: "90vh",
          overflowY: "auto",
          margin: "auto",
          background: "#ffffff",
          boxShadow: "var(--shadow-float)",
          display: "grid",
          gap: 14,
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div className="eyebrow" style={{ color: "#2e2689", display: "inline-flex", alignItems: "center", gap: 5 }}>
              <Sparkles size={11} /> AI-Authored · Deterministic Decimal Math
            </div>
            <h3 style={{ margin: "4px 0 0", fontSize: 20, fontWeight: 500 }}>
              {preview ? "Review & Edit Generated RFx" : "Generate Random RFx"}
            </h3>
          </div>
          <button
            type="button"
            className="btn-outline"
            style={{ padding: "4px 7px" }}
            onClick={onClose}
            disabled={generating || committing}
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>

        {/* Step 1: Configuration */}
        {!preview && (
          <div style={{ display: "grid", gap: 14 }}>
            <div style={{ fontSize: 12.5, color: "var(--body-muted)", lineHeight: 1.5 }}>
              OpenAI authors a cohesive Indian B2B industry portfolio with realistic product specs (boxes, twine/strapping, tape/film) and tailored compliance questions. Pure Python <code className="mono">Decimal</code> code validates specs and scales annual quantities to your target spend band. Last-year reference data belongs to vendor analysis, not the RFx itself. Nothing is saved until you review and click <strong>Create RFx</strong>.
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 8, background: "#f8fafc", border: "1px solid var(--hairline)", padding: "8px 10px", borderRadius: 4, fontSize: 12.5 }}>
              <Building2 size={14} color="#2e2689" />
              <span>
                Organization: <strong>{profile?.legal_name || (loadingOrg ? "Loading…" : "Not configured")}</strong>
              </span>
            </div>

            {/* Theme selector */}
            <div style={{ display: "grid", gap: 6 }}>
              <span style={{ fontSize: 12, fontWeight: 500 }}>Industry Theme</span>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(195px, 1fr))", gap: 8 }}>
                {THEME_OPTIONS.map((t) => {
                  const selected = theme === t.key;
                  return (
                    <button
                      key={t.key}
                      type="button"
                      disabled={generating}
                      onClick={() => setTheme(t.key)}
                      style={{
                        textAlign: "left",
                        padding: "9px 10px",
                        borderRadius: 4,
                        border: selected ? "1.5px solid #000000" : "1px solid var(--hairline)",
                        background: selected ? "#010120" : "#ffffff",
                        color: selected ? "#ffffff" : "#111111",
                        cursor: "pointer",
                      }}
                    >
                      <div style={{ fontSize: 12.5, fontWeight: 500, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4 }}>
                        <span>{t.label}</span>
                        {selected && <Check size={12} style={{ color: "#c8f6f9", flexShrink: 0 }} />}
                      </div>
                      <div style={{ fontSize: 10.5, opacity: 0.78, marginTop: 2, lineHeight: 1.35 }}>{t.hint}</div>
                    </button>
                  );
                })}
              </div>
            </div>

            <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
              <span style={{ fontWeight: 500 }}>
                Optional Focus Hint <span style={{ fontWeight: 400, color: "var(--body-muted)" }}>(leave blank for pure variety)</span>
              </span>
              <input
                type="text"
                maxLength={300}
                disabled={generating}
                value={customHint}
                onChange={(e) => setCustomHint(e.target.value)}
                placeholder="e.g. monsoon-proof mango export cartons with air-vent die cuts"
                style={{ padding: "8px 10px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
              />
            </label>

            {/* Line count & spend band rails */}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <div style={{ display: "grid", gap: 5 }}>
                <span style={{ fontSize: 12, fontWeight: 500 }}>Line Items (SKUs)</span>
                <div className="toggle-rail" style={{ justifySelf: "start" }}>
                  {[10, 20, 30].map((cnt) => (
                    <button
                      key={cnt}
                      type="button"
                      disabled={generating}
                      className={`toggle-pill ${lineCount === cnt ? "active" : ""}`}
                      onClick={() => setLineCount(cnt)}
                    >
                      {cnt} lines
                    </button>
                  ))}
                </div>
              </div>
              <div style={{ display: "grid", gap: 5 }}>
                <span style={{ fontSize: 12, fontWeight: 500 }}>Target Annual Spend</span>
                <div className="toggle-rail" style={{ justifySelf: "start" }}>
                  {SPEND_OPTIONS.map((b) => (
                    <button
                      key={b.key}
                      type="button"
                      disabled={generating}
                      className={`toggle-pill ${spendBand === b.key ? "active" : ""}`}
                      onClick={() => setSpendBand(b.key)}
                    >
                      {b.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Delivery office selector */}
            <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
              <span style={{ fontWeight: 500 }}>Delivery Office / Plant</span>
              <select
                value={officeId}
                disabled={generating || loadingOrg}
                onChange={(e) => setOfficeId(e.target.value)}
                style={{ padding: "8px 10px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5, background: "#ffffff" }}
              >
                <option value="">Pick a random active office</option>
                {offices.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.city} — {o.office_name} ({o.state}, {o.country})
                  </option>
                ))}
              </select>
            </label>

            {/* Scope toggles */}
            <div style={{ display: "grid", gap: 8, background: "#f8fafc", padding: "10px 12px", borderRadius: 4, border: "1px solid var(--hairline)" }}>
              <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5 }}>
                <input
                  type="checkbox"
                  checked={includeTailoredQ}
                  disabled={generating}
                  onChange={(e) => setIncludeTailoredQ(e.target.checked)}
                />
                <span>Include <strong>10 org-default questions + 2–3 scenario-specific AI questions</strong></span>
              </label>
              <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5 }}>
                <input
                  type="checkbox"
                  checked={includeBenchmarks}
                  disabled={generating}
                  onChange={(e) => setIncludeBenchmarks(e.target.checked)}
                />
                <span>Also seed optional <strong>internal vendor-analysis reference</strong> (<code className="mono">last_year_prices.xlsx</code> — NOT part of RFx sent to vendors)</span>
              </label>
            </div>

            {generating && (
              <div
                className="mono"
                style={{
                  fontSize: 11.5,
                  color: "#010120",
                  background: "#e4fbf7",
                  border: "1px solid #99f6e4",
                  padding: "10px 12px",
                  borderRadius: 4,
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <Loader2 size={14} className="spin" />
                <span>Authoring coherent SKUs with OpenAI and validating specs &amp; quantities in Decimal (typically 5–15 seconds)…</span>
              </div>
            )}

            {error && (
              <div style={{ fontSize: 12.5, color: "#991b1b", background: "#fee2e2", border: "1px solid #fca5a5", padding: "8px 10px", borderRadius: 4 }}>
                <strong>Generation failed:</strong> {error}
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingTop: 8, borderTop: "1px solid var(--hairline)" }}>
              <span className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                Zero DB RFx rows created until you confirm preview
              </span>
              <div style={{ display: "flex", gap: 8 }}>
                <button type="button" className="btn-outline" disabled={generating} onClick={onClose}>
                  Cancel
                </button>
                <button type="button" className="btn-primary" disabled={generating} onClick={() => void handleGenerate()}>
                  {generating ? (
                    <>
                      <Loader2 size={13} className="spin" /> Generating Preview…
                    </>
                  ) : (
                    <>
                      <Sparkles size={13} /> Generate Preview
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 2: Editable Preview */}
        {preview && (
          <div style={{ display: "grid", gap: 12 }}>
            {/* Summary strip */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
                gap: 8,
                background: "#010120",
                color: "#ffffff",
                padding: "12px 14px",
                borderRadius: 4,
              }}
            >
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9", fontSize: 9.5 }}>Theme</div>
                <div style={{ fontSize: 12.5, fontWeight: 500, marginTop: 2 }}>{preview.theme_label}</div>
              </div>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9", fontSize: 9.5 }}>Est. Annual Spend</div>
                <div className="mono" style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>
                  {formatInrCompact(liveMetrics.totalSpend)}
                </div>
              </div>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9", fontSize: 9.5 }}>SKUs &amp; Mix</div>
                <div className="mono" style={{ fontSize: 12, marginTop: 3 }}>
                  {editedLines.length} lines · 3p:{liveMetrics.plyMix["3"] || 0} / 5p:{liveMetrics.plyMix["5"] || 0} / 7p:{liveMetrics.plyMix["7"] || 0}{liveMetrics.plyMix["other"] ? ` / Other:${liveMetrics.plyMix["other"]}` : ""}
                </div>
              </div>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9", fontSize: 9.5 }}>Honest Uncertainty</div>
                <div className="mono" style={{ fontSize: 12, marginTop: 3 }}>
                  {liveMetrics.missingWt} omitted wt (RSC ±7%)
                </div>
              </div>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9", fontSize: 9.5 }}>Authored By</div>
                <div className="mono" style={{ fontSize: 11, marginTop: 3, color: "#bdbbff" }}>
                  {preview.model_id}
                </div>
              </div>
            </div>

            {preview.warnings.length > 0 && (
              <div style={{ fontSize: 12, color: "#78350f", background: "#fff6e0", border: "1px solid #f59e0b", padding: "7px 10px", borderRadius: 4 }}>
                {preview.warnings.join(" · ")}
              </div>
            )}

            {/* Editable header */}
            <div style={{ display: "grid", gridTemplateColumns: "1.6fr 1fr", gap: 10 }}>
              <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                <span style={{ fontWeight: 500 }}>RFx Title</span>
                <input
                  value={preview.title}
                  onChange={(e) => setPreview({ ...preview, title: e.target.value })}
                  style={{ padding: "7px 9px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 13 }}
                />
              </label>
              <div style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                <span style={{ fontWeight: 500 }}>Delivery Office</span>
                <div style={{ padding: "7px 9px", border: "1px solid var(--hairline)", borderRadius: 4, background: "#f8fafc", fontSize: 12.5, display: "flex", alignItems: "center", gap: 5 }}>
                  <MapPin size={12} color="#2e2689" />
                  <span>{preview.delivery_office_label}</span>
                </div>
              </div>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10 }}>
              <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                <span style={{ fontWeight: 500 }}>Incoterm / Freight Basis</span>
                <input
                  value={preview.incoterm_freight_basis}
                  onChange={(e) => setPreview({ ...preview, incoterm_freight_basis: e.target.value })}
                  style={{ padding: "6px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12 }}
                />
              </label>
              <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                <span style={{ fontWeight: 500 }}>Tax Treatment</span>
                <input
                  value={preview.tax_treatment}
                  onChange={(e) => setPreview({ ...preview, tax_treatment: e.target.value })}
                  style={{ padding: "6px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12 }}
                />
              </label>
              <label style={{ display: "grid", gap: 3, fontSize: 11.5 }}>
                <span style={{ fontWeight: 500 }}>Payment Terms</span>
                <input
                  value={preview.payment_terms}
                  onChange={(e) => setPreview({ ...preview, payment_terms: e.target.value })}
                  style={{ padding: "6px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12 }}
                />
              </label>
            </div>

            {/* Sub-tabs */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <div className="toggle-rail">
                <button
                  type="button"
                  className={`toggle-pill ${previewTab === "lines" ? "active" : ""}`}
                  onClick={() => setPreviewTab("lines")}
                >
                  Line Items ({editedLines.length})
                </button>
                <button
                  type="button"
                  className={`toggle-pill ${previewTab === "questions" ? "active" : ""}`}
                  onClick={() => setPreviewTab("questions")}
                >
                  Questionnaire ({preview.questions.length})
                </button>
              </div>
              <span className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                Server recomputes all weights, benchmarks &amp; totals deterministically on commit
              </span>
            </div>

            {/* Line Items Table */}
            {previewTab === "lines" && (
              <div style={{ border: "1px solid var(--hairline)", borderRadius: 4, overflowX: "auto", maxHeight: 340, overflowY: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
                  <thead style={{ position: "sticky", top: 0, background: "#f4f4f5", zIndex: 1 }}>
                    <tr style={{ textAlign: "left", borderBottom: "1px solid var(--hairline-strong)" }}>
                      <th style={{ padding: "7px 8px" }}>Code</th>
                      <th style={{ padding: "7px 8px", minWidth: 220 }}>Description &amp; Context</th>
                      <th style={{ padding: "7px 8px" }}>Spec</th>
                      <th style={{ padding: "7px 8px" }}>Weight</th>
                      <th style={{ padding: "7px 8px", width: 95 }}>Annual Qty</th>
                      <th style={{ padding: "7px 8px", textAlign: "right" }} title="Internal estimate used only to scale annual qty to target spend band — not sent to vendors">Ref. Est./unit</th>
                      <th style={{ padding: "7px 8px", textAlign: "right" }}>Line Spend</th>
                      <th style={{ padding: "7px 8px" }}></th>
                    </tr>
                  </thead>
                  <tbody>
                    {editedLines.map((l, idx) => {
                      const lineSpend = Number(l.annual_qty) * Number(l.benchmark_inr_per_piece);
                      return (
                        <tr key={l.item_code + "-" + idx} style={{ borderBottom: "1px solid var(--hairline)", verticalAlign: "top" }}>
                          <td className="mono" style={{ padding: "7px 8px", fontSize: 10.5, whiteSpace: "nowrap", color: "#2e2689" }}>
                            {l.item_code}
                          </td>
                          <td style={{ padding: "7px 8px" }}>
                            <input
                              value={l.description}
                              onChange={(e) => updateLine(idx, { description: e.target.value })}
                              style={{ width: "100%", border: "1px solid var(--hairline)", borderRadius: 3, padding: "3px 6px", fontSize: 12 }}
                            />
                            <div style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 3 }}>
                              {l.product_context}
                            </div>
                          </td>
                          <td className="mono" style={{ padding: "7px 8px", fontSize: 10.5, whiteSpace: "nowrap" }}>
                            {(!l.item_kind || l.item_kind === "corrugated_box") && l.length_mm && l.width_mm && l.height_mm ? (
                              <>
                                <div>{l.ply}-ply {l.flute_type} · {l.length_mm}×{l.width_mm}×{l.height_mm} mm</div>
                                <div style={{ color: "var(--body-muted)" }}>{l.gsm_label}</div>
                              </>
                            ) : (
                              <>
                                <div>{l.dimension_spec || (l.thickness_mm ? `${l.thickness_mm} mm thickness` : l.uom)}</div>
                                <div style={{ color: "var(--body-muted)" }}>UOM: {l.uom}</div>
                              </>
                            )}
                            <div style={{ display: "flex", gap: 4, marginTop: 3, flexWrap: "wrap" }}>
                              {l.is_printed && (
                                <span style={{ fontSize: 9.5, background: "#eef2ff", color: "#2e2689", padding: "1px 4px", borderRadius: 2 }}>
                                  Printed
                                </span>
                              )}
                              {l.is_die_cut && (
                                <span style={{ fontSize: 9.5, background: "#fef3c7", color: "#92400e", padding: "1px 4px", borderRadius: 2 }}>
                                  Die-Cut
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="mono" style={{ padding: "7px 8px", fontSize: 10.5, whiteSpace: "nowrap" }}>
                            {l.item_kind && l.item_kind !== "corrugated_box" ? (
                              <span style={{ fontSize: 9.5, background: "#f4f4f5", color: "#52525b", padding: "1px 4px", borderRadius: 2 }}>
                                N/A ({l.uom})
                              </span>
                            ) : l.nominal_weight_kg !== null ? (
                              <>
                                <div>{l.nominal_weight_kg} kg</div>
                                <span style={{ fontSize: 9.5, background: "#e4fbf7", color: "#065f46", padding: "1px 4px", borderRadius: 2 }}>
                                  Nominal
                                </span>
                              </>
                            ) : (
                              <>
                                <div style={{ color: "var(--body-muted)" }}>~{l.rsc_estimated_weight_kg} kg</div>
                                <span style={{ fontSize: 9.5, background: "#fff6e0", color: "#9a3412", padding: "1px 4px", borderRadius: 2 }}>
                                  RSC Derived
                                </span>
                              </>
                            )}
                          </td>
                          <td style={{ padding: "7px 8px" }}>
                            <input
                              type="number"
                              min={1}
                              step={500}
                              value={l.annual_qty}
                              onChange={(e) => updateLine(idx, { annual_qty: e.target.value })}
                              className="mono"
                              style={{ width: 88, border: "1px solid var(--hairline-strong)", borderRadius: 3, padding: "4px 6px", fontSize: 11.5 }}
                            />
                          </td>
                          <td className="mono" style={{ padding: "7px 8px", textAlign: "right", whiteSpace: "nowrap" }}>
                            ₹{Number(l.benchmark_inr_per_piece).toFixed(2)}
                          </td>
                          <td className="mono" style={{ padding: "7px 8px", textAlign: "right", whiteSpace: "nowrap" }}>
                            {formatInrCompact(lineSpend)}
                          </td>
                          <td style={{ padding: "7px 6px" }}>
                            <button
                              type="button"
                              className="btn-outline"
                              style={{ padding: "3px 5px", color: "#991b1b" }}
                              disabled={editedLines.length <= 1}
                              onClick={() => removeLine(idx)}
                              title="Remove line"
                            >
                              <Trash2 size={11} />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {/* Questionnaire List */}
            {previewTab === "questions" && (
              <div style={{ border: "1px solid var(--hairline)", borderRadius: 4, maxHeight: 340, overflowY: "auto", display: "grid", gap: 6, padding: 8 }}>
                {preview.questions.map((q) => (
                  <div key={q.q_num} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: "8px 10px" }}>
                    <div className="mono" style={{ fontSize: 10, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                      <strong style={{ color: "#2e2689" }}>Q{q.q_num}</strong>
                      <span>{q.category}</span>
                      <span
                        style={{
                          padding: "1px 5px",
                          borderRadius: 2,
                          background: q.source === "scenario_ai" ? "#010120" : "#f4f4f5",
                          color: q.source === "scenario_ai" ? "#c8f6f9" : "#3f3f46",
                        }}
                      >
                        {q.source === "scenario_ai" ? "Scenario AI" : "Org Default"}
                      </span>
                      {q.is_mandatory && (
                        <span style={{ padding: "1px 5px", borderRadius: 2, background: "#fee2e2", color: "#991b1b" }}>
                          Mandatory
                        </span>
                      )}
                      {q.requires_attachment && (
                        <span style={{ padding: "1px 5px", borderRadius: 2, background: "#e4fbf7", color: "#065f46", display: "inline-flex", alignItems: "center", gap: 3 }}>
                          <ShieldCheck size={9} /> Proof{q.required_cert_type ? `: ${q.required_cert_type}` : ""}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: 12.5, marginTop: 4, lineHeight: 1.4 }}>{q.question_text}</div>
                  </div>
                ))}
              </div>
            )}

            {error && (
              <div style={{ fontSize: 12.5, color: "#991b1b", background: "#fee2e2", border: "1px solid #fca5a5", padding: "8px 10px", borderRadius: 4 }}>
                {error}
              </div>
            )}

            {/* Preview footer */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, paddingTop: 8, borderTop: "1px solid var(--hairline)" }}>
              <div style={{ display: "flex", gap: 8 }}>
                <button type="button" className="btn-outline" disabled={generating || committing} onClick={() => { setPreview(null); setError(null); }}>
                  <ArrowLeft size={12} /> Options
                </button>
                <button type="button" className="btn-outline" disabled={generating || committing} onClick={() => void handleGenerate()}>
                  <RefreshCw size={12} /> {generating ? "Regenerating…" : "Regenerate"}
                </button>
              </div>
              <button
                type="button"
                className="btn-primary"
                disabled={committing || generating || editedLines.length === 0}
                onClick={() => void handleCommit()}
              >
                {committing ? (
                  <>
                    <Loader2 size={13} className="spin" /> Creating RFx…
                  </>
                ) : (
                  <>
                    Create RFx ({editedLines.length} lines) <ArrowRight size={13} />
                  </>
                )}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
