import { useCallback, useEffect, useState } from "react";
import { Building2, CheckCircle2, MapPin, Plus, Save, Star, Archive } from "lucide-react";
import type { OrgOffice, OrgProfile } from "../api/client";
import { InlineSpinner, LoadingBanner, SkeletonCard, SkeletonGrid } from "./LoadingState";

interface DefaultQuestion {
  id: string;
  q_num: number;
  category: string;
  question_text: string;
  is_mandatory: boolean;
  requires_attachment: boolean;
  required_cert_type: string | null;
}

export function OrgSettingsView() {
  const [profile, setProfile] = useState<OrgProfile | null>(null);
  const [offices, setOffices] = useState<OrgOffice[]>([]);
  const [questions, setQuestions] = useState<DefaultQuestion[]>([]);
  const [profDraft, setProfDraft] = useState<Record<string, string>>({});
  const [newOfficeOpen, setNewOfficeOpen] = useState(false);
  const [officeDraft, setOfficeDraft] = useState({
    office_name: "",
    office_code: "",
    address_line: "",
    city: "",
    state: "",
    country: "IN",
    postal_code: "",
    gstin: "",
    is_default: false,
  });
  const [newQ, setNewQ] = useState({ category: "Commercial & Tax", question_text: "", is_mandatory: false, requires_attachment: false });
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const flash = (msg: string) => {
    setToast(msg);
    setError(null);
    window.setTimeout(() => setToast(null), 4500);
  };

  const load = useCallback(async (initial = false) => {
    if (initial) setLoading(true);
    try {
      const [orgRes, qRes] = await Promise.all([fetch("/api/org"), fetch("/api/settings/default-questionnaire")]);
      if (orgRes.ok) {
        const org = await orgRes.json();
        setProfile(org.profile);
        setOffices(org.offices || []);
        if (org.profile) {
          setProfDraft({
            legal_name: org.profile.legal_name || "",
            short_name: org.profile.short_name || "",
            default_currency: org.profile.default_currency || "INR",
            default_fx_usd_inr: String(org.profile.default_fx_usd_inr ?? "95"),
            default_fx_eur_inr: String(org.profile.default_fx_eur_inr ?? "100"),
            default_payment_terms: org.profile.default_payment_terms || "",
            default_tax_treatment: org.profile.default_tax_treatment || "",
            default_credit_benchmark_days: String(org.profile.default_credit_benchmark_days ?? 30),
            default_cost_of_capital_pct: String(org.profile.default_cost_of_capital_pct ?? 0),
          });
        }
      }
      if (qRes.ok) {
        setQuestions(await qRes.json());
      }
    } finally {
      if (initial) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(true);
  }, [load]);

  const handleSaveProfile = async () => {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch("/api/org", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...profDraft,
          default_credit_benchmark_days: Number(profDraft.default_credit_benchmark_days || 30),
          default_cost_of_capital_pct: Number(profDraft.default_cost_of_capital_pct || 0),
          default_fx_usd_inr: Number(profDraft.default_fx_usd_inr || 95),
          default_fx_eur_inr: Number(profDraft.default_fx_eur_inr || 100),
        }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => null);
        throw new Error(d?.detail || "Failed to save org profile");
      }
      await load();
      flash("Organization profile updated.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const handleCreateOffice = async () => {
    if (!officeDraft.office_name.trim() || !officeDraft.city.trim() || !officeDraft.state.trim()) {
      setError("Office name, city, and state are required.");
      return;
    }
    setError(null);
    const res = await fetch("/api/org/offices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(officeDraft),
    });
    if (!res.ok) {
      const d = await res.json().catch(() => null);
      setError(d?.detail || "Could not create delivery office.");
      return;
    }
    setOfficeDraft({ office_name: "", office_code: "", address_line: "", city: "", state: "", country: "IN", postal_code: "", gstin: "", is_default: false });
    setNewOfficeOpen(false);
    await load();
    flash("Delivery office added.");
  };

  const handleSetDefault = async (officeId: string) => {
    const res = await fetch(`/api/org/offices/${officeId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_default: true }),
    });
    if (res.ok) {
      await load();
      flash("Default delivery office updated.");
    }
  };

  const handleArchiveOffice = async (officeId: string) => {
    setError(null);
    const res = await fetch(`/api/org/offices/${officeId}`, { method: "DELETE" });
    if (!res.ok) {
      const d = await res.json().catch(() => null);
      setError(d?.detail || "Could not archive office.");
      return;
    }
    await load();
    flash("Delivery office archived.");
  };

  const handleAddDefaultQuestion = async () => {
    if (!newQ.question_text.trim()) return;
    const res = await fetch("/api/settings/default-questionnaire", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newQ),
    });
    if (res.ok) {
      setNewQ({ category: "Commercial & Tax", question_text: "", is_mandatory: false, requires_attachment: false });
      await load();
      flash("Added to org default questionnaire.");
    }
  };

  if (loading && !profile) {
    return (
      <div style={{ display: "grid", gap: 16 }}>
        <LoadingBanner label="Loading Organization Settings" detail="Fetching legal profile, delivery offices & default questionnaire template…" />
        <SkeletonCard rows={4} />
        <SkeletonGrid count={3} minWidth={260} />
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: 18 }}>
      {toast && (
        <div className="mono" style={{ fontSize: 11.5, color: "#065f46", background: "#e4fbf7", border: "1px solid #99f6e4", padding: "8px 12px", borderRadius: 4 }}>
          <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} />
          {toast}
        </div>
      )}
      {error && (
        <div style={{ fontSize: 12.5, color: "#991b1b", background: "#fee2e2", border: "1px solid #fca5a5", padding: "8px 12px", borderRadius: 4 }}>
          {error}
        </div>
      )}

      {/* Organization Legal Profile */}
      <div className="section-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)", display: "flex", alignItems: "center", gap: 5 }}>
              <Building2 size={12} /> ORGANIZATION PROFILE
            </div>
            <h2 style={{ margin: "4px 0 0", fontSize: 20, fontWeight: 500 }}>{profile?.legal_name || "Loading…"}</h2>
          </div>
          <button className="btn-primary" disabled={saving} onClick={() => void handleSaveProfile()}>
            {saving ? <InlineSpinner size={12} /> : <Save size={12} />} {saving ? "Saving…" : "Save Org Profile"}
          </button>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
          {[
            ["legal_name", "Company Legal Name"],
            ["short_name", "Short Display Name"],
            ["default_currency", "Base Currency"],
            ["default_fx_usd_inr", "Default USD → INR"],
            ["default_fx_eur_inr", "Default EUR → INR"],
            ["default_payment_terms", "Default Payment Terms"],
            ["default_tax_treatment", "Default Tax / GST Treatment"],
            ["default_credit_benchmark_days", "Credit Benchmark (days)"],
            ["default_cost_of_capital_pct", "Default Cost of Capital (% p.a.)"],
          ].map(([k, lbl]) => (
            <label key={k} style={{ display: "grid", gap: 3 }}>
              <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>{lbl}</span>
              <input
                value={profDraft[k] || ""}
                onChange={(e) => setProfDraft((p) => ({ ...p, [k]: e.target.value }))}
                style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }}
              />
            </label>
          ))}
        </div>
      </div>

      {/* Delivery Offices / Plants */}
      <div className="section-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)", display: "flex", alignItems: "center", gap: 5 }}>
              <MapPin size={12} /> DELIVERY OFFICES &amp; PLANTS ({offices.length})
            </div>
            <div style={{ fontSize: 13, color: "var(--body-muted)", marginTop: 2 }}>
              Configured once. When creating an RFx, buyers simply select the delivery office — company name, state, country, and toll classification auto-fill.
            </div>
          </div>
          <button className="btn-primary" onClick={() => setNewOfficeOpen((o) => !o)}>
            <Plus size={12} /> Add Office / Plant
          </button>
        </div>

        {newOfficeOpen && (
          <div style={{ border: "1px solid var(--hairline-strong)", background: "#f8fafc", borderRadius: 4, padding: 12, marginBottom: 12, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: 8 }}>
            <input placeholder="Office / Plant Name *" value={officeDraft.office_name} onChange={(e) => setOfficeDraft((p) => ({ ...p, office_name: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="Code (e.g. HYD-01)" value={officeDraft.office_code} onChange={(e) => setOfficeDraft((p) => ({ ...p, office_code: e.target.value.toUpperCase() }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="Address Line" value={officeDraft.address_line} onChange={(e) => setOfficeDraft((p) => ({ ...p, address_line: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="City *" value={officeDraft.city} onChange={(e) => setOfficeDraft((p) => ({ ...p, city: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="State *" value={officeDraft.state} onChange={(e) => setOfficeDraft((p) => ({ ...p, state: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="PIN / Postal" value={officeDraft.postal_code} onChange={(e) => setOfficeDraft((p) => ({ ...p, postal_code: e.target.value }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <input placeholder="GSTIN (optional)" value={officeDraft.gstin} onChange={(e) => setOfficeDraft((p) => ({ ...p, gstin: e.target.value.toUpperCase() }))} style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5 }} />
            <button className="btn-primary" onClick={() => void handleCreateOffice()}>Save Office</button>
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 12 }}>
          {offices.map((o) => (
            <div key={o.id} style={{ border: o.is_default ? "1.5px solid #000000" : "1px solid var(--hairline)", borderRadius: 4, padding: 12, display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 8, background: "#ffffff" }}>
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span className="mono" style={{ fontSize: 10.5, color: "#2e2689", fontWeight: 500 }}>{o.office_code}</span>
                  {o.is_default && (
                    <span className="mono" style={{ fontSize: 9.5, background: "#c8f6f9", color: "#010120", padding: "2px 6px", borderRadius: 3 }}>
                      DEFAULT
                    </span>
                  )}
                </div>
                <div style={{ fontWeight: 500, fontSize: 14.5, marginTop: 4 }}>{o.office_name}</div>
                <div style={{ fontSize: 12, color: "var(--body-muted)", marginTop: 2 }}>{o.address_line || "—"}</div>
                <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                  {o.city}, {o.state} {o.postal_code} · {o.country}
                </div>
                {o.gstin && <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 2 }}>GSTIN: {o.gstin}</div>}
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingTop: 8, borderTop: "1px solid var(--hairline)" }}>
                <span className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>{o.active_rfx_count ?? 0} active RFx</span>
                <div style={{ display: "flex", gap: 6 }}>
                  {!o.is_default && (
                    <button className="btn-outline" style={{ padding: "3px 7px", fontSize: 11 }} onClick={() => void handleSetDefault(o.id)}>
                      <Star size={10} /> Set Default
                    </button>
                  )}
                  <button className="btn-outline" style={{ padding: "3px 7px", fontSize: 11, color: "#991b1b" }} onClick={() => void handleArchiveOffice(o.id)} title="Archive office">
                    <Archive size={10} />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Org-Default Questionnaire Template */}
      <div className="section-card">
        <div className="eyebrow" style={{ color: "var(--body-muted)" }}>ORG-DEFAULT QUESTIONNAIRE ({questions.length})</div>
        <div style={{ fontSize: 13, color: "var(--body-muted)", marginTop: 2, marginBottom: 10 }}>
          Auto-loaded into every newly created RFx (buyers can still edit, reorder, or add RFx-specific questions in Stage 2).
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "160px 1fr auto auto auto", gap: 6, marginBottom: 10, alignItems: "center" }}>
          <input value={newQ.category} onChange={(e) => setNewQ((p) => ({ ...p, category: e.target.value }))} placeholder="Category" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
          <input value={newQ.question_text} onChange={(e) => setNewQ((p) => ({ ...p, question_text: e.target.value }))} placeholder="Add a new org-standard question…" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
          <label style={{ fontSize: 11.5, display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={newQ.is_mandatory} onChange={(e) => setNewQ((p) => ({ ...p, is_mandatory: e.target.checked }))} /> Mandatory
          </label>
          <label style={{ fontSize: 11.5, display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={newQ.requires_attachment} onChange={(e) => setNewQ((p) => ({ ...p, requires_attachment: e.target.checked }))} /> Proof
          </label>
          <button className="btn-primary" style={{ padding: "6px 12px", fontSize: 12 }} onClick={() => void handleAddDefaultQuestion()}>Add</button>
        </div>
        <div style={{ display: "grid", gap: 6 }}>
          {questions.map((q) => (
            <div key={q.id} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: "8px 10px", display: "flex", justifyContent: "space-between", gap: 10, fontSize: 12.5 }}>
              <div>
                <span className="mono" style={{ fontSize: 10.5, color: "#2e2689", marginRight: 6 }}>Q{q.q_num} · {q.category}</span>
                {q.question_text}
              </div>
              <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", flexShrink: 0 }}>
                {q.is_mandatory ? "MANDATORY" : "OPTIONAL"}{q.requires_attachment ? " · PROOF" : ""}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
