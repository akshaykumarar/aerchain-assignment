import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Clock, History, MapPin, Plus, Search, Sparkles, Truck, Archive, Save, TrendingUp, TrendingDown, Minus, AlertTriangle, Award } from "lucide-react";
import { InlineSpinner, LoadingBanner, SkeletonCard, SkeletonTable } from "./LoadingState";

interface OrgVendor {
  id: string;
  vendor_code: string;
  name: string;
  city: string;
  state: string;
  contact_name: string;
  email: string;
  gstin: string;
  notes: string;
  origin_city: string;
  origin_state: string;
  origin_country: string;
  default_currency: string;
  shipping_responsibility: string;
  includes_shipping_usually: boolean | null;
  typical_lead_time_days: number | null;
  typical_credit_days: number | null;
  typical_tax_basis: string;
  requires_tolls_or_duties: boolean | null;
  typical_toll_duty_pct: string | null;
  typical_toll_duty_fixed_inr: string | null;
  structured_persona_jsonb?: { quirks?: string[]; strengths?: string[]; watchouts?: string[] };
  rfx_count?: number;
  active_notes_count?: number;
  history_count?: number;
}

interface VendorNote {
  id: string;
  raw_note: string;
  cleaned_summary: string;
  structured_traits_jsonb: Record<string, unknown>;
  tags_jsonb: string[];
  source: string;
  status: string;
  updated_at: string;
  rfx_number?: number | null;
}

interface VendorDetail {
  vendor: OrgVendor;
  notes: VendorNote[];
  rfx_history: {
    rfx_id: string;
    rfx_number: number;
    title: string;
    rfx_status: string;
    response_status: string;
    qualification_status: string;
    quoted_lead_time_days: number | null;
    quoted_credit_days: number | null;
    shipping_responsibility: string;
    cross_border_kind: string;
  }[];
  quote_history: {
    id: string;
    item_code: string;
    item_description: string;
    quote_kind: string;
    unit_price: string;
    currency: string;
    unit_basis: string;
    price_inr_per_piece: string | null;
    period_label: string;
    effective_date: string;
    rfx_number?: number | null;
  }[];
}

interface CleanPreview {
  ok: boolean;
  model_id?: string | null;
  error?: string;
  raw_note: string;
  cleaned_summary: string;
  structured_traits: Record<string, unknown>;
  tags: string[];
}

interface AreaScore {
  area: string;
  label: string;
  avg_score: string;
  note_count: number;
}

interface RankedVendor {
  rank: number | null;
  vendor_id: string;
  vendor_code: string;
  name: string;
  origin_city: string;
  origin_state: string;
  origin_country: string;
  default_currency: string;
  shipping_responsibility: string;
  typical_lead_time_days: number | null;
  typical_credit_days: number | null;
  total_notes: number;
  scored_notes: number;
  overall_avg_score: string | null;
  positive_count: number;
  mixed_count: number;
  negative_count: number;
  tier: string;
  trend: string;
  trend_delta: string | null;
  area_scores: Record<string, AreaScore>;
  best_areas: string[];
  risk_areas: string[];
  top_strengths: string[];
  top_watchouts: string[];
}

interface AreaLeader {
  area: string;
  label: string;
  winner_vendor_id: string;
  winner_vendor_code: string;
  winner_name: string;
  winner_avg_score: string;
  winner_note_count: number;
  runner_up_vendor_code: string | null;
  runner_up_name: string | null;
  runner_up_avg_score: string | null;
}

interface RankingsPayload {
  vendors: RankedVendor[];
  area_leaders: AreaLeader[];
  avoid_or_spot_only: { vendor_id: string; vendor_code: string; name: string; tier: string; overall_avg_score: string | null; top_watchouts: string[] }[];
  areas_catalog: Record<string, string>;
}

const TIER_STYLES: Record<string, { bg: string; color: string; border: string }> = {
  Preferred: { bg: "#e4fbf7", color: "#065f46", border: "#99f6e4" },
  Conditional: { bg: "#eef2ff", color: "#2e2689", border: "#c7d2fe" },
  Watch: { bg: "#fff6e0", color: "#854d0e", border: "#fcd34d" },
  "High Risk": { bg: "#fee2e2", color: "#991b1b", border: "#fca5a5" },
  "Insufficient Data": { bg: "#f1f5f9", color: "#475569", border: "#cbd5e1" },
};

const SENTIMENT_STYLES: Record<string, { label: string; bg: string; color: string; border: string }> = {
  positive: { label: "Positive", bg: "#e4fbf7", color: "#065f46", border: "#99f6e4" },
  mixed: { label: "Mixed", bg: "#fff6e0", color: "#854d0e", border: "#fcd34d" },
  negative: { label: "Negative", bg: "#fee2e2", color: "#991b1b", border: "#fca5a5" },
};

function formatSignedScore(raw: string | number | null | undefined): string {
  if (raw === null || raw === undefined || raw === "") return "—";
  const n = Number(raw);
  if (Number.isNaN(n)) return String(raw);
  return n > 0 ? `+${n.toFixed(2)}` : n.toFixed(2);
}

const SHIPPING_LABELS: Record<string, string> = {
  unknown: "Unknown",
  vendor_delivered: "Vendor Delivered (FOR)",
  buyer_ex_works: "Ex-Works (Buyer Picks Up)",
  fob_port: "FOB Port",
  cif_port: "CIF Port",
  shared: "Shared Responsibility",
};

export function VendorsDirectoryView({ onOpenRfx }: { onOpenRfx: (id: string) => void }) {
  const [vendors, setVendors] = useState<OrgVendor[]>([]);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<VendorDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [newVendor, setNewVendor] = useState({ name: "", vendor_code: "", origin_city: "", origin_state: "", origin_country: "IN", default_currency: "INR" });

  const [profileDraft, setProfileDraft] = useState<Record<string, string>>({});
  const [savingProfile, setSavingProfile] = useState(false);

  const [rawNote, setRawNote] = useState("");
  const [cleaning, setCleaning] = useState(false);
  const [cleanPreview, setCleanPreview] = useState<CleanPreview | null>(null);
  const [savingNote, setSavingNote] = useState(false);
  const [revisionsNoteId, setRevisionsNoteId] = useState<string | null>(null);
  const [revisions, setRevisions] = useState<{ revision_num: number; raw_note: string; cleaned_summary: string; change_reason: string; created_at: string }[]>([]);

  const [activeTab, setActiveTab] = useState<"directory" | "rankings">("directory");
  const [rankings, setRankings] = useState<RankingsPayload | null>(null);
  const [loadingRankings, setLoadingRankings] = useState(false);

  const [histDraft, setHistDraft] = useState({ item_code: "", item_description: "", quote_kind: "last_awarded", unit_price: "", currency: "INR", unit_basis: "per_piece", period_label: "FY2025-26" });

  const loadRankings = useCallback(async () => {
    setLoadingRankings(true);
    try {
      const res = await fetch("/api/vendors/rankings");
      if (res.ok) {
        setRankings(await res.json());
      }
    } finally {
      setLoadingRankings(false);
    }
  }, []);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };

  const loadVendors = useCallback(async (q = "") => {
    setLoading(true);
    try {
      const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
      const res = await fetch(`/api/vendors${qs}`);
      const list: OrgVendor[] = await res.json();
      setVendors(list);
      if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } finally {
      setLoading(false);
    }
  }, [selectedId]);

  const loadDetail = useCallback(async (vid: string) => {
    const res = await fetch(`/api/vendors/${vid}`);
    if (!res.ok) return;
    const d: VendorDetail = await res.json();
    setDetail(d);
    const v = d.vendor;
    setProfileDraft({
      origin_city: v.origin_city || v.city || "",
      origin_state: v.origin_state || v.state || "",
      origin_country: v.origin_country || "IN",
      default_currency: v.default_currency || "INR",
      shipping_responsibility: v.shipping_responsibility || "unknown",
      typical_lead_time_days: v.typical_lead_time_days != null ? String(v.typical_lead_time_days) : "",
      typical_credit_days: v.typical_credit_days != null ? String(v.typical_credit_days) : "",
      typical_tax_basis: v.typical_tax_basis || "unknown",
      typical_toll_duty_pct: v.typical_toll_duty_pct || "",
      typical_toll_duty_fixed_inr: v.typical_toll_duty_fixed_inr || "",
    });
  }, []);

  useEffect(() => {
    void loadVendors(search);
  }, [search]);

  useEffect(() => {
    void loadRankings();
  }, [loadRankings]);

  useEffect(() => {
    if (selectedId) {
      setCleanPreview(null);
      setRevisionsNoteId(null);
      void loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  const handleCreateVendor = async () => {
    if (!newVendor.name.trim()) return;
    const res = await fetch("/api/vendors", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newVendor),
    });
    if (res.ok) {
      const created = await res.json();
      setCreateOpen(false);
      setNewVendor({ name: "", vendor_code: "", origin_city: "", origin_state: "", origin_country: "IN", default_currency: "INR" });
      await loadVendors(search);
      setSelectedId(created.id);
      showToast(`Created org vendor ${created.name}.`);
    }
  };

  const handleSaveProfile = async () => {
    if (!selectedId) return;
    setSavingProfile(true);
    try {
      const res = await fetch(`/api/vendors/${selectedId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...profileDraft,
          typical_lead_time_days: profileDraft.typical_lead_time_days === "" ? null : Number(profileDraft.typical_lead_time_days),
          typical_credit_days: profileDraft.typical_credit_days === "" ? null : Number(profileDraft.typical_credit_days),
          typical_toll_duty_pct: profileDraft.typical_toll_duty_pct === "" ? null : profileDraft.typical_toll_duty_pct,
          typical_toll_duty_fixed_inr: profileDraft.typical_toll_duty_fixed_inr === "" ? null : profileDraft.typical_toll_duty_fixed_inr,
        }),
      });
      if (res.ok) {
        await loadDetail(selectedId);
        await loadVendors(search);
        showToast("Org vendor profile saved.");
      }
    } finally {
      setSavingProfile(false);
    }
  };

  const handleCleanNote = async () => {
    if (!selectedId || rawNote.trim().length < 3) return;
    setCleaning(true);
    setCleanPreview(null);
    try {
      const res = await fetch(`/api/vendors/${selectedId}/notes/clean`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw_note: rawNote }),
      });
      setCleanPreview(await res.json());
    } finally {
      setCleaning(false);
    }
  };

  const handleSaveNote = async (applyToProfile: boolean) => {
    if (!selectedId || !rawNote.trim()) return;
    setSavingNote(true);
    try {
      const res = await fetch(`/api/vendors/${selectedId}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_note: rawNote,
          cleaned_summary: cleanPreview?.ok ? cleanPreview.cleaned_summary : "",
          structured_traits: cleanPreview?.ok ? cleanPreview.structured_traits : {},
          tags: cleanPreview?.ok ? cleanPreview.tags : [],
          source: cleanPreview?.ok ? "ai_cleaned_confirmed" : "buyer_manual",
        }),
      });
      if (res.ok) {
        const created: VendorNote = await res.json();
        if (applyToProfile && cleanPreview?.ok) {
          await fetch(`/api/vendors/${selectedId}/notes/${created.id}/apply-to-profile`, { method: "POST" });
        }
        setRawNote("");
        setCleanPreview(null);
        await loadDetail(selectedId);
        await loadVendors(search);
        await loadRankings();
        showToast(applyToProfile ? "Note saved & traits applied to vendor profile." : "Internal vendor note saved.");
      }
    } finally {
      setSavingNote(false);
    }
  };

  const handleApplyExisting = async (noteId: string) => {
    if (!selectedId) return;
    const res = await fetch(`/api/vendors/${selectedId}/notes/${noteId}/apply-to-profile`, { method: "POST" });
    if (res.ok) {
      await loadDetail(selectedId);
      showToast("Applied note traits to org vendor profile.");
    }
  };

  const handleArchiveNote = async (noteId: string) => {
    if (!selectedId) return;
    const res = await fetch(`/api/vendors/${selectedId}/notes/${noteId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "archived", change_reason: "Archived by buyer" }),
    });
    if (res.ok) {
      await loadDetail(selectedId);
      await loadRankings();
      showToast("Note archived (immutable revision preserved).");
    }
  };

  const handleShowRevisions = async (noteId: string) => {
    if (!selectedId) return;
    if (revisionsNoteId === noteId) {
      setRevisionsNoteId(null);
      return;
    }
    const res = await fetch(`/api/vendors/${selectedId}/notes/${noteId}/revisions`);
    setRevisions(await res.json());
    setRevisionsNoteId(noteId);
  };

  const handleAddHistory = async () => {
    if (!selectedId || !histDraft.item_description.trim() || !histDraft.unit_price.trim()) return;
    const res = await fetch(`/api/vendors/${selectedId}/quote-history`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(histDraft),
    });
    if (res.ok) {
      setHistDraft({ item_code: "", item_description: "", quote_kind: "last_awarded", unit_price: "", currency: "INR", unit_basis: "per_piece", period_label: "FY2025-26" });
      await loadDetail(selectedId);
      await loadVendors(search);
      showToast("Added quote to org-wide vendor history ledger.");
    }
  };

  return (
    <main className="main-white">
      <div className="container" style={{ paddingTop: 28, paddingBottom: 48 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 16, flexWrap: "wrap", marginBottom: 20 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>ORGANIZATION-WIDE VENDOR MEMORY</div>
            <h1 style={{ margin: "4px 0 6px", fontSize: 28, fontWeight: 500, letterSpacing: "-0.02em" }}>Vendors &amp; Behavioral Notes</h1>
            <p style={{ margin: 0, fontSize: 13.5, color: "var(--body-muted)", maxWidth: 680 }}>
              Shared across every RFx. Store rough buyer feedback, clean it into editable logistics &amp; quoting traits, and retain historical quotes for relative pricing rules (+10% vs last year, −15% plastics). Untrusted vendor files never write here.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <button
              className={activeTab === "directory" ? "btn-primary" : "btn-outline"}
              onClick={() => setActiveTab("directory")}
            >
              Directory &amp; Notes
            </button>
            <button
              className={activeTab === "rankings" ? "btn-primary" : "btn-outline"}
              onClick={() => {
                setActiveTab("rankings");
                void loadRankings();
              }}
            >
              <Award size={13} /> Rankings &amp; Area Fit
            </button>
            <button className="btn-outline" onClick={() => { setActiveTab("directory"); setCreateOpen((v) => !v); }}>
              <Plus size={13} /> Add Org Vendor
            </button>
          </div>
        </div>

        {activeTab === "rankings" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 18, marginBottom: 20 }}>
            {loadingRankings && !rankings && (
              <div style={{ display: "grid", gap: 12 }}>
                <LoadingBanner label="Computing Historical Rankings" detail="Aggregating active buyer feedback notes in pure Decimal…" />
                <SkeletonTable rows={6} cols={6} />
              </div>
            )}

            {rankings && rankings.avoid_or_spot_only.length > 0 && (
              <div style={{ background: "#fef2f2", border: "1px solid #fecaca", borderRadius: 4, padding: "12px 14px" }}>
                <div className="mono" style={{ fontSize: 11, fontWeight: 600, color: "#991b1b", display: "flex", alignItems: "center", gap: 6, marginBottom: 6 }}>
                  <AlertTriangle size={13} /> WATCH &amp; HIGH-RISK VENDORS ({rankings.avoid_or_spot_only.length}) — SPOT / REMEDIATION ONLY
                </div>
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  {rankings.avoid_or_spot_only.map((v) => (
                    <button
                      key={v.vendor_id}
                      onClick={() => { setSelectedId(v.vendor_id); setActiveTab("directory"); }}
                      style={{
                        background: "#ffffff",
                        border: "1px solid #fca5a5",
                        borderRadius: 4,
                        padding: "6px 10px",
                        cursor: "pointer",
                        textAlign: "left",
                        fontSize: 12,
                      }}
                    >
                      <strong>{v.vendor_code}</strong> · {v.name}{" "}
                      <span className="mono" style={{ fontSize: 10.5, color: "#991b1b" }}>
                        ({v.tier}, {formatSignedScore(v.overall_avg_score)})
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {rankings && rankings.area_leaders.length > 0 && (
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>BEST CHOICE BY PROCUREMENT AREA</div>
                <h2 style={{ margin: "2px 0 12px", fontSize: 18, fontWeight: 500 }}>Area-by-Area Historical Leaders</h2>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10 }}>
                  {rankings.area_leaders.map((leader) => (
                    <button
                      key={leader.area}
                      onClick={() => { setSelectedId(leader.winner_vendor_id); setActiveTab("directory"); }}
                      style={{
                        textAlign: "left",
                        border: "1px solid var(--hairline)",
                        borderRadius: 4,
                        padding: "10px 12px",
                        background: "#fafafa",
                        cursor: "pointer",
                      }}
                    >
                      <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>{leader.label}</div>
                      <div style={{ fontSize: 13.5, fontWeight: 600, marginTop: 4 }}>
                        {leader.winner_vendor_code} · {leader.winner_name}
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: "#065f46", marginTop: 4 }}>
                        Score {formatSignedScore(leader.winner_avg_score)} · {leader.winner_note_count} note{leader.winner_note_count === 1 ? "" : "s"}
                      </div>
                      {leader.runner_up_vendor_code && (
                        <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 3 }}>
                          Runner-up: {leader.runner_up_vendor_code} ({formatSignedScore(leader.runner_up_avg_score)})
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {rankings && (
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>OVERALL HISTORICAL SCORECARD (DECIMAL AVERAGE, −2.00 TO +2.00)</div>
                <h2 style={{ margin: "2px 0 12px", fontSize: 18, fontWeight: 500 }}>Org-Wide Vendor Ranking ({rankings.vendors.length})</h2>
                <div className="grid-shell" style={{ overflowX: "auto" }}>
                  <table className="comp-grid" style={{ fontSize: 12 }}>
                    <thead>
                      <tr>
                        <th>Rank</th>
                        <th>Vendor</th>
                        <th>Origin / Terms</th>
                        <th>Avg Score</th>
                        <th>Tier</th>
                        <th>Notes (Pos / Mix / Neg)</th>
                        <th>Trend</th>
                        <th>Best Areas</th>
                        <th>Top Watchout</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rankings.vendors.map((v) => {
                        const ts = TIER_STYLES[v.tier] || TIER_STYLES["Insufficient Data"];
                        return (
                          <tr
                            key={v.vendor_id}
                            onClick={() => { setSelectedId(v.vendor_id); setActiveTab("directory"); }}
                            style={{ cursor: "pointer" }}
                          >
                            <td className="mono" style={{ fontWeight: 600 }}>{v.rank != null ? `#${v.rank}` : "—"}</td>
                            <td>
                              <strong>{v.name}</strong>
                              <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>{v.vendor_code}</div>
                            </td>
                            <td className="mono" style={{ fontSize: 11 }}>
                              {v.origin_city || "—"} · {v.default_currency}
                              <div style={{ color: "var(--body-muted)", fontSize: 10 }}>
                                {v.typical_lead_time_days != null ? `${v.typical_lead_time_days}d lead` : "Lead —"} · {v.typical_credit_days != null ? `Net ${v.typical_credit_days}d` : "Credit —"}
                              </div>
                            </td>
                            <td className="mono" style={{ fontWeight: 600 }}>{formatSignedScore(v.overall_avg_score)}</td>
                            <td>
                              <span
                                className="mono"
                                style={{
                                  fontSize: 10,
                                  padding: "2px 7px",
                                  borderRadius: 4,
                                  background: ts.bg,
                                  color: ts.color,
                                  border: `1px solid ${ts.border}`,
                                  whiteSpace: "nowrap",
                                }}
                              >
                                {v.tier}
                              </span>
                            </td>
                            <td className="mono" style={{ fontSize: 11 }}>
                              {v.scored_notes}/{v.total_notes} scored
                              <div style={{ fontSize: 10, color: "var(--body-muted)" }}>
                                +{v.positive_count} / ~{v.mixed_count} / −{v.negative_count}
                              </div>
                            </td>
                            <td className="mono" style={{ fontSize: 10.5, whiteSpace: "nowrap" }}>
                              {v.trend === "improving" && (
                                <span style={{ color: "#065f46", display: "inline-flex", alignItems: "center", gap: 3 }}>
                                  <TrendingUp size={12} /> Improving ({formatSignedScore(v.trend_delta)})
                                </span>
                              )}
                              {v.trend === "declining" && (
                                <span style={{ color: "#991b1b", display: "inline-flex", alignItems: "center", gap: 3 }}>
                                  <TrendingDown size={12} /> Declining ({formatSignedScore(v.trend_delta)})
                                </span>
                              )}
                              {v.trend === "stable" && (
                                <span style={{ color: "#475569", display: "inline-flex", alignItems: "center", gap: 3 }}>
                                  <Minus size={12} /> Stable
                                </span>
                              )}
                              {v.trend === "insufficient_data" && <span style={{ color: "var(--body-muted)" }}>—</span>}
                            </td>
                            <td style={{ fontSize: 11 }}>
                              {v.best_areas.length > 0 ? (
                                <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                                  {v.best_areas.slice(0, 3).map((a) => (
                                    <span key={a} className="mono" style={{ fontSize: 9.5, background: "#e4fbf7", color: "#065f46", border: "1px solid #99f6e4", padding: "1px 5px", borderRadius: 3 }}>
                                      {rankings.areas_catalog[a] || a}
                                    </span>
                                  ))}
                                </div>
                              ) : (
                                <span style={{ color: "var(--body-muted)" }}>—</span>
                              )}
                            </td>
                            <td style={{ fontSize: 11, color: "#7f1d1d", maxWidth: 220 }}>
                              {v.top_watchouts[0] || <span style={{ color: "var(--body-muted)" }}>—</span>}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === "directory" && (<>

        {toast && (
          <div className="mono" style={{ fontSize: 11.5, color: "#065f46", background: "#e4fbf7", border: "1px solid #99f6e4", padding: "8px 12px", borderRadius: 4, marginBottom: 14 }}>
            <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} />
            {toast}
          </div>
        )}

        {createOpen && (
          <div className="section-card" style={{ marginBottom: 16, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
            <input placeholder="Vendor Name *" value={newVendor.name} onChange={(e) => setNewVendor((p) => ({ ...p, name: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }} />
            <input placeholder="Code (optional)" value={newVendor.vendor_code} onChange={(e) => setNewVendor((p) => ({ ...p, vendor_code: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }} />
            <input placeholder="Origin City" value={newVendor.origin_city} onChange={(e) => setNewVendor((p) => ({ ...p, origin_city: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }} />
            <input placeholder="Origin State" value={newVendor.origin_state} onChange={(e) => setNewVendor((p) => ({ ...p, origin_state: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }} />
            <input placeholder="Country (IN/CN/DE)" value={newVendor.origin_country} onChange={(e) => setNewVendor((p) => ({ ...p, origin_country: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }} />
            <button className="btn-primary" onClick={() => void handleCreateVendor()}>Create Vendor</button>
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "320px 1fr", gap: 18, alignItems: "start" }}>
          {/* Left: Org Vendor List */}
          <div className="section-card" style={{ padding: 12 }}>
            <div style={{ position: "relative", marginBottom: 10 }}>
              <Search size={13} style={{ position: "absolute", left: 10, top: 10, color: "var(--body-muted)" }} />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search vendors, cities, notes…"
                style={{ width: "100%", border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 10px 7px 30px", fontSize: 12.5 }}
              />
            </div>
            {loading && (
              <div style={{ display: "grid", gap: 8 }}>
                <SkeletonCard rows={2} />
                <SkeletonCard rows={2} />
                <SkeletonCard rows={2} />
              </div>
            )}
            <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: "72vh", overflowY: "auto" }}>
              {vendors.map((v) => {
                const active = v.id === selectedId;
                return (
                  <button
                    key={v.id}
                    onClick={() => setSelectedId(v.id)}
                    style={{
                      textAlign: "left",
                      padding: "10px 12px",
                      borderRadius: 4,
                      border: active ? "1px solid #000000" : "1px solid var(--hairline)",
                      background: active ? "#010120" : "#ffffff",
                      color: active ? "#ffffff" : "#111111",
                      cursor: "pointer",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                      <strong style={{ fontSize: 13 }}>{v.name}</strong>
                      <span className="mono" style={{ fontSize: 10, opacity: 0.8 }}>{v.vendor_code}</span>
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, marginTop: 4, opacity: 0.82 }}>
                      {v.default_currency} · {v.origin_city || v.city || "Origin unset"} · {v.rfx_count ?? 0} RFx · {v.active_notes_count ?? 0} notes
                    </div>
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 6 }}>
                      {v.typical_lead_time_days != null && (
                        <span className="mono" style={{ fontSize: 9.5, padding: "1px 5px", borderRadius: 3, background: active ? "rgba(255,255,255,0.16)" : "#ebebeb" }}>{v.typical_lead_time_days}d lead</span>
                      )}
                      {v.typical_credit_days != null && (
                        <span className="mono" style={{ fontSize: 9.5, padding: "1px 5px", borderRadius: 3, background: active ? "rgba(255,255,255,0.16)" : "#ebebeb" }}>Net {v.typical_credit_days}d</span>
                      )}
                      {v.shipping_responsibility === "buyer_ex_works" && (
                        <span className="mono" style={{ fontSize: 9.5, padding: "1px 5px", borderRadius: 3, background: "#fff6e0", color: "#854d0e" }}>Ex-Works</span>
                      )}
                      {v.requires_tolls_or_duties && (
                        <span className="mono" style={{ fontSize: 9.5, padding: "1px 5px", borderRadius: 3, background: "#fee2e2", color: "#991b1b" }}>Tolls/Duty</span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right: Detail & Feedback Workbench */}
          {detail ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              {/* Editable Persona & Logistics Profile */}
              <div className="section-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                  <div>
                    <div className="eyebrow" style={{ color: "var(--body-muted)" }}>{detail.vendor.vendor_code} · ORG PROFILE</div>
                    <h2 style={{ margin: 0, fontSize: 20, fontWeight: 500 }}>{detail.vendor.name}</h2>
                  </div>
                  <button className="btn-primary" disabled={savingProfile} onClick={() => void handleSaveProfile()}>
                    {savingProfile ? <InlineSpinner size={12} /> : <Save size={12} />} {savingProfile ? "Saving…" : "Save Profile"}
                  </button>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: 10 }}>
                  {[
                    ["origin_city", "Origin City"],
                    ["origin_state", "Origin State"],
                    ["origin_country", "Origin Country (ISO)"],
                    ["default_currency", "Default Currency"],
                    ["typical_lead_time_days", "Typical Lead Time (days)"],
                    ["typical_credit_days", "Typical Credit Days"],
                    ["typical_toll_duty_pct", "Typical Toll/Duty (%)"],
                    ["typical_toll_duty_fixed_inr", "Typical Toll/Duty (Fixed ₹/yr)"],
                  ].map(([key, label]) => (
                    <label key={key} style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                      <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>{label}</span>
                      <input
                        value={profileDraft[key] || ""}
                        onChange={(e) => setProfileDraft((p) => ({ ...p, [key]: e.target.value }))}
                        style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12.5 }}
                      />
                    </label>
                  ))}
                  <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                    <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Shipping Responsibility</span>
                    <select
                      value={profileDraft.shipping_responsibility || "unknown"}
                      onChange={(e) => setProfileDraft((p) => ({ ...p, shipping_responsibility: e.target.value }))}
                      style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12.5 }}
                    >
                      {Object.entries(SHIPPING_LABELS).map(([k, lbl]) => <option key={k} value={k}>{lbl}</option>)}
                    </select>
                  </label>
                  <label style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                    <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Typical Tax Basis</span>
                    <select
                      value={profileDraft.typical_tax_basis || "unknown"}
                      onChange={(e) => setProfileDraft((p) => ({ ...p, typical_tax_basis: e.target.value }))}
                      style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12.5 }}
                    >
                      <option value="unknown">Unknown</option>
                      <option value="ex_tax">Ex-Tax (GST Extra)</option>
                      <option value="inclusive">Tax Inclusive</option>
                    </select>
                  </label>
                </div>

                {(detail.vendor.structured_persona_jsonb?.quirks?.length || 0) > 0 && (
                  <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--hairline)", display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>Observed Quirks:</span>
                    {detail.vendor.structured_persona_jsonb?.quirks?.map((q, i) => (
                      <span key={i} className="mono" style={{ fontSize: 10.5, background: "#fff6e0", color: "#854d0e", border: "1px solid #fcd34d", padding: "2px 6px", borderRadius: 4 }}>{q}</span>
                    ))}
                  </div>
                )}
              </div>

              {/* Rough Buyer Feedback → AI Clean & Structure */}
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>BUYER FEEDBACK &amp; INTERNAL NOTES</div>
                <div style={{ fontSize: 15, fontWeight: 500, marginBottom: 8 }}>Capture Rough Notes &amp; Clean Into Structured Persona</div>
                <textarea
                  rows={3}
                  value={rawNote}
                  onChange={(e) => setRawNote(e.target.value)}
                  placeholder="Example: Vendor always sends quote in USD, excludes shipping and takes zero transit risk. 10 day turnaround from Pune, 30 day credit, interstate tolls apply."
                  style={{ width: "100%", border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: 10, fontSize: 13, fontFamily: "inherit" }}
                />
                <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
                  <button className="btn-outline" disabled={cleaning || rawNote.trim().length < 3} onClick={() => void handleCleanNote()}>
                    {cleaning ? <InlineSpinner size={12} /> : <Sparkles size={12} />} {cleaning ? "Cleaning…" : "Clean & Structure (AI)"}
                  </button>
                  <button className="btn-outline" disabled={savingNote || !rawNote.trim()} onClick={() => void handleSaveNote(false)}>
                    Save Raw Note
                  </button>
                  {cleanPreview?.ok && (
                    <button className="btn-primary" disabled={savingNote} onClick={() => void handleSaveNote(true)}>
                      <CheckCircle2 size={12} /> Save &amp; Apply to Profile
                    </button>
                  )}
                </div>

                {cleanPreview && (
                  <div style={{ marginTop: 12, padding: 12, borderRadius: 4, background: cleanPreview.ok ? "#f8fafc" : "#fef2f2", border: cleanPreview.ok ? "1px solid #cbd5e1" : "1px solid #fecaca" }}>
                    {cleanPreview.ok ? (
                      <>
                        <div className="eyebrow" style={{ fontSize: 9.5, color: "#2e2689", marginBottom: 4 }}>
                          CLEANED PREVIEW · {cleanPreview.model_id} (review before applying)
                        </div>
                        <div style={{ fontSize: 13, marginBottom: 8 }}>{cleanPreview.cleaned_summary}</div>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          {Object.entries(cleanPreview.structured_traits)
                            .filter(([, v]) => v !== null && v !== undefined && !(Array.isArray(v) && v.length === 0))
                            .map(([k, v]) => (
                              <span key={k} className="mono" style={{ fontSize: 10.5, background: "#e4fbf7", border: "1px solid #99f6e4", color: "#065f46", padding: "2px 6px", borderRadius: 4 }}>
                                {k}: {Array.isArray(v) ? v.join(", ") : String(v)}
                              </span>
                            ))}
                        </div>
                      </>
                    ) : (
                      <div style={{ fontSize: 12.5, color: "#991b1b" }}>{cleanPreview.error}</div>
                    )}
                  </div>
                )}

                {/* Existing Notes */}
                <div style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 8 }}>
                  {detail.notes.length === 0 && <div style={{ fontSize: 12.5, color: "var(--body-muted)" }}>No internal buyer notes yet.</div>}
                  {detail.notes.map((n) => {
                    const traits = (n.structured_traits_jsonb || {}) as Record<string, unknown>;
                    const areaKey = typeof traits.area === "string" ? traits.area : "";
                    const sentimentKey = typeof traits.sentiment === "string" ? traits.sentiment.toLowerCase() : "";
                    const sentStyle = SENTIMENT_STYLES[sentimentKey];
                    const periodStr = typeof traits.period === "string" ? traits.period : "";
                    const scoreRaw = traits.score_signal;
                    const hasScore = scoreRaw !== undefined && scoreRaw !== null && scoreRaw !== "";
                    return (
                    <div key={n.id} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: 10, opacity: n.status === "archived" ? 0.6 : 1 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                        <div style={{ fontSize: 13, fontWeight: 500 }}>
                          {n.cleaned_summary || n.raw_note}
                        </div>
                        <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
                          <button className="btn-outline" style={{ padding: "3px 7px", fontSize: 11 }} onClick={() => void handleShowRevisions(n.id)}>
                            <History size={11} /> History
                          </button>
                          {n.status === "active" && (
                            <>
                              <button className="btn-outline" style={{ padding: "3px 7px", fontSize: 11 }} onClick={() => void handleApplyExisting(n.id)}>
                                Apply
                              </button>
                              <button className="btn-outline" style={{ padding: "3px 7px", fontSize: 11 }} onClick={() => void handleArchiveNote(n.id)}>
                                <Archive size={11} />
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                      {(areaKey || sentStyle || hasScore || periodStr || (n.tags_jsonb?.length || 0) > 0) && (
                        <div style={{ display: "flex", gap: 5, flexWrap: "wrap", marginTop: 6 }}>
                          {sentStyle && (
                            <span className="mono" style={{ fontSize: 9.5, padding: "1px 6px", borderRadius: 3, background: sentStyle.bg, color: sentStyle.color, border: `1px solid ${sentStyle.border}` }}>
                              {sentStyle.label}{hasScore ? ` (${Number(scoreRaw) > 0 ? `+${scoreRaw}` : String(scoreRaw)})` : ""}
                            </span>
                          )}
                          {areaKey && (
                            <span className="mono" style={{ fontSize: 9.5, padding: "1px 6px", borderRadius: 3, background: "#eef2ff", color: "#2e2689", border: "1px solid #c7d2fe" }}>
                              {rankings?.areas_catalog?.[areaKey] || areaKey.replace(/_/g, " ")}
                            </span>
                          )}
                          {periodStr && (
                            <span className="mono" style={{ fontSize: 9.5, padding: "1px 6px", borderRadius: 3, background: "#f1f5f9", color: "#334155", border: "1px solid #cbd5e1" }}>
                              {periodStr}
                            </span>
                          )}
                          {(n.tags_jsonb || []).slice(0, 4).map((t) => (
                            <span key={t} className="mono" style={{ fontSize: 9.5, padding: "1px 5px", borderRadius: 3, background: "#ebebeb", color: "#334155" }}>
                              #{t}
                            </span>
                          ))}
                        </div>
                      )}
                      {n.cleaned_summary && (
                        <div style={{ fontSize: 11.5, color: "var(--body-muted)", marginTop: 4 }}>
                          Original rough note: “{n.raw_note}”
                        </div>
                      )}
                      <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 4 }}>
                        {n.status.toUpperCase()} · {n.source} {n.rfx_number ? `· RFx #${n.rfx_number}` : ""}
                      </div>
                      {revisionsNoteId === n.id && (
                        <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px dashed var(--hairline)", display: "flex", flexDirection: "column", gap: 4 }}>
                          {revisions.map((rev) => (
                            <div key={rev.revision_num} className="mono" style={{ fontSize: 10.5, color: "#334155" }}>
                              v{rev.revision_num}: {rev.change_reason} — “{rev.cleaned_summary || rev.raw_note}”
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                  })}
                </div>
              </div>

              {/* Longitudinal Quote History Ledger */}
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>ORG-WIDE QUOTE LEDGER ({detail.quote_history.length})</div>
                <div style={{ fontSize: 15, fontWeight: 500, marginBottom: 8 }}>Retained Historical Quotes (anchors for “+10% vs last year”)</div>
                <div style={{ display: "grid", gridTemplateColumns: "110px 1fr 120px 90px 70px 100px auto", gap: 6, marginBottom: 10 }}>
                  <input placeholder="Item Code" value={histDraft.item_code} onChange={(e) => setHistDraft((p) => ({ ...p, item_code: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
                  <input placeholder="Description *" value={histDraft.item_description} onChange={(e) => setHistDraft((p) => ({ ...p, item_description: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
                  <select value={histDraft.quote_kind} onChange={(e) => setHistDraft((p) => ({ ...p, quote_kind: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }}>
                    <option value="last_awarded">Last Awarded</option>
                    <option value="last_quoted">Last Quoted</option>
                    <option value="contract_active">Active Contract</option>
                    <option value="imported_benchmark">Benchmark</option>
                  </select>
                  <input placeholder="Price *" value={histDraft.unit_price} onChange={(e) => setHistDraft((p) => ({ ...p, unit_price: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
                  <input placeholder="Cur" value={histDraft.currency} onChange={(e) => setHistDraft((p) => ({ ...p, currency: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
                  <input placeholder="Period" value={histDraft.period_label} onChange={(e) => setHistDraft((p) => ({ ...p, period_label: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "5px 7px", fontSize: 12 }} />
                  <button className="btn-primary" style={{ padding: "5px 10px", fontSize: 11.5 }} onClick={() => void handleAddHistory()}>Add</button>
                </div>
                <div className="grid-shell" style={{ maxHeight: 220, overflowY: "auto" }}>
                  <table className="comp-grid" style={{ fontSize: 11.5 }}>
                    <thead><tr><th>Code</th><th>Item</th><th>Kind</th><th>Original</th><th>INR/pc</th><th>Period</th></tr></thead>
                    <tbody>
                      {detail.quote_history.map((h) => (
                        <tr key={h.id}>
                          <td className="mono">{h.item_code || "—"}</td>
                          <td>{h.item_description}</td>
                          <td className="mono">{h.quote_kind}</td>
                          <td className="mono">{h.currency} {h.unit_price} / {h.unit_basis}</td>
                          <td className="mono">{h.price_inr_per_piece ? `₹${h.price_inr_per_piece}` : "—"}</td>
                          <td className="mono">{h.period_label}</td>
                        </tr>
                      ))}
                      {detail.quote_history.length === 0 && (
                        <tr><td colSpan={6} style={{ color: "var(--body-muted)", textAlign: "center", padding: 14 }}>No retained quote history yet.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Cross-RFx Participation */}
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>RFX PARTICIPATION ({detail.rfx_history.length})</div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                  {detail.rfx_history.map((rh) => (
                    <button key={rh.rfx_id} className="btn-outline" onClick={() => onOpenRfx(rh.rfx_id)} style={{ fontSize: 12 }}>
                      <MapPin size={11} /> RFx #{rh.rfx_number} · {rh.qualification_status} {rh.quoted_lead_time_days != null ? `· ${rh.quoted_lead_time_days}d` : ""}
                      <Truck size={11} /> <Clock size={11} />
                    </button>
                  ))}
                  {detail.rfx_history.length === 0 && <span style={{ fontSize: 12.5, color: "var(--body-muted)" }}>Not yet invited to any RFx.</span>}
                </div>
              </div>
            </div>
          ) : (
            <div className="section-card">Select a vendor to view and edit org-wide profile &amp; feedback notes.</div>
          )}
        </div>
        </>)}
      </div>
    </main>
  );
}
