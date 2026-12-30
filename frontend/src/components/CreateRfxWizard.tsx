import { useEffect, useState } from "react";
import { ArrowRight, Building2, Check, MapPin, Sparkles, X } from "lucide-react";
import { createRfx, fetchOrg, type OrgOffice, type OrgProfile, type RfxSummary } from "../api/client";

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `idem-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function CreateRfxWizard({
  onClose,
  onCreated,
  onOpenRandomGenerator,
}: {
  onClose: () => void;
  onCreated: (created: RfxSummary) => Promise<void>;
  onOpenRandomGenerator?: (officeId?: string) => void;
}) {
  const [profile, setProfile] = useState<OrgProfile | null>(null);
  const [offices, setOffices] = useState<OrgOffice[]>([]);
  const [loadingOrg, setLoadingOrg] = useState(true);

  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("Corrugated Packaging");
  const [officeId, setOfficeId] = useState<string>("");
  const [seedDefaults, setSeedDefaults] = useState(true);
  const [idemKey] = useState(() => generateIdempotencyKey());

  const [titleError, setTitleError] = useState<string | null>(null);
  const [officeError, setOfficeError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const data = await fetchOrg();
        setProfile(data.profile);
        setOffices(data.offices || []);
        const def = (data.offices || []).find((o) => o.is_default) || (data.offices || [])[0];
        if (def) setOfficeId(def.id);
      } catch (e) {
        setSubmitError(e instanceof Error ? e.message : "Could not load organization offices. Ensure backend is running.");
      } finally {
        setLoadingOrg(false);
      }
    })();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    let valid = true;
    if (title.trim().length < 2) {
      setTitleError("Please enter an RFx title (at least 2 characters).");
      valid = false;
    } else {
      setTitleError(null);
    }
    if (offices.length > 0 && !officeId) {
      setOfficeError("Please select the delivery office for this RFx.");
      valid = false;
    } else {
      setOfficeError(null);
    }
    if (!valid) return;

    setCreating(true);
    setSubmitError(null);
    try {
      const created = await createRfx({
        title: title.trim(),
        category: category.trim() || "Corrugated Packaging",
        delivery_office_id: officeId || null,
        seed_default_questionnaire: seedDefaults,
        idempotency_key: idemKey,
      });
      await onCreated(created);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to create RFx. Check backend logs and try again.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="drawer-scrim" onClick={() => !creating && onClose()}>
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="section-card"
        style={{ width: 600, maxWidth: "94vw", margin: "auto", background: "#ffffff", boxShadow: "var(--shadow-float)", display: "grid", gap: 14 }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Step 1 of 2 · Event &amp; Delivery Location</div>
            <h3 style={{ margin: "4px 0 0", fontSize: 20, fontWeight: 500 }}>Create New RFx</h3>
          </div>
          <button type="button" className="btn-outline" style={{ padding: "4px 7px" }} onClick={onClose} disabled={creating}>
            <X size={14} />
          </button>
        </div>

        {/* Fixed org badge — no repetitive free-text buyer company field */}
        <div style={{ display: "flex", alignItems: "center", gap: 8, background: "#f8fafc", border: "1px solid var(--hairline)", padding: "8px 10px", borderRadius: 4, fontSize: 12.5 }}>
          <Building2 size={14} color="#2e2689" />
          <span>
            Issuing Organization: <strong>{profile?.legal_name || (loadingOrg ? "Loading…" : "Not configured")}</strong>
          </span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 190px", gap: 10 }}>
          <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
            <span style={{ fontWeight: 500 }}>RFx Title <span style={{ color: "#991b1b" }}>*</span></span>
            <input
              type="text"
              autoFocus
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                if (titleError) setTitleError(null);
              }}
              placeholder="e.g. Corrugated Shippers Annual Contract"
              style={{ padding: "8px 10px", border: `1px solid ${titleError ? "#dc2626" : "var(--hairline-strong)"}`, borderRadius: 4, fontSize: 13 }}
            />
            {titleError && <span style={{ color: "#991b1b", fontSize: 11.5 }}>{titleError}</span>}
          </label>
          <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
            <span style={{ fontWeight: 500 }}>Category</span>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              style={{ padding: "8px 10px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 13 }}
            />
          </label>
        </div>

        {/* Select Delivery Office */}
        <div style={{ display: "grid", gap: 6 }}>
          <span style={{ fontSize: 12, fontWeight: 500 }}>
            Select Delivery Office / Plant <span style={{ color: "#991b1b" }}>*</span>
            <span style={{ fontWeight: 400, color: "var(--body-muted)", marginLeft: 6 }}>
              (sets address, state &amp; interstate toll calculation)
            </span>
          </span>
          {loadingOrg && <div className="mono" style={{ fontSize: 11.5, color: "var(--body-muted)" }}>Loading delivery offices…</div>}
          {!loadingOrg && offices.length > 0 && (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 8 }}>
              {offices.map((o) => {
                const selected = o.id === officeId;
                return (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => {
                      setOfficeId(o.id);
                      if (officeError) setOfficeError(null);
                    }}
                    style={{
                      textAlign: "left",
                      padding: "10px 12px",
                      borderRadius: 4,
                      border: selected ? "1.5px solid #000000" : "1px solid var(--hairline)",
                      background: selected ? "#010120" : "#ffffff",
                      color: selected ? "#ffffff" : "#111111",
                      cursor: "pointer",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: 8,
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 500, display: "flex", alignItems: "center", gap: 5 }}>
                        <MapPin size={12} /> {o.city} — {o.office_name}
                      </div>
                      <div className="mono" style={{ fontSize: 10.5, opacity: 0.8, marginTop: 3 }}>
                        {o.state}, {o.country} {o.postal_code ? `· ${o.postal_code}` : ""}
                      </div>
                      {o.address_line && (
                        <div style={{ fontSize: 11, opacity: 0.72, marginTop: 2 }}>{o.address_line}</div>
                      )}
                    </div>
                    {selected && <Check size={14} style={{ flexShrink: 0, color: "#c8f6f9" }} />}
                  </button>
                );
              })}
            </div>
          )}
          {officeError && <span style={{ color: "#991b1b", fontSize: 11.5 }}>{officeError}</span>}
        </div>

        <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5, background: "#f8fafc", padding: "8px 10px", borderRadius: 4, border: "1px solid var(--hairline)" }}>
          <input
            type="checkbox"
            checked={seedDefaults}
            onChange={(e) => setSeedDefaults(e.target.checked)}
          />
          <span>Pre-load the <strong>10 org-default questionnaire questions</strong> (editable in the next step)</span>
        </label>

        {submitError && (
          <div style={{ fontSize: 12.5, color: "#991b1b", background: "#fee2e2", border: "1px solid #fca5a5", padding: "8px 10px", borderRadius: 4 }}>
            <strong>Could not create RFx:</strong> {submitError}
          </div>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, paddingTop: 6, borderTop: "1px solid var(--hairline)" }}>
          {onOpenRandomGenerator ? (
            <button
              type="button"
              className="btn-outline"
              disabled={creating}
              style={{ fontSize: 11.5, padding: "5px 9px", display: "inline-flex", alignItems: "center", gap: 4 }}
              onClick={() => onOpenRandomGenerator(officeId || undefined)}
            >
              <Sparkles size={12} /> Generate realistic RFx with AI
            </button>
          ) : (
            <span className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
              Next: Review &amp; customize questionnaire + download Excel template
            </span>
          )}
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn-outline" disabled={creating} onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={creating}>
              {creating ? "Creating RFx…" : <>Create &amp; Next: Questionnaire <ArrowRight size={13} /></>}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
