import { useEffect, useState } from "react";
import { Download, Mail, PackageCheck } from "lucide-react";
import { InlineSpinner, LoadingBanner, SkeletonCard } from "./LoadingState";

interface ShareRfxOption {
  id: string;
  rfx_number: number;
  display_ref: string;
  title: string;
  category: string;
  buyer_company: string;
  status: string;
  created_at: string | null;
  updated_at: string | null;
  vendor_count: number;
  responses_received: number;
}

interface SectionOption {
  key: string;
  label: string;
  count: number | null;
}

const FORMATS = [
  { key: "zip", label: "ZIP (Combined + Originals)" },
  { key: "pdf", label: "PDF Report" },
  { key: "xlsx", label: "XLSX Workbook" },
  { key: "docx", label: "DOCX Report" },
  { key: "png", label: "PNG Snapshot" },
  { key: "jpeg", label: "JPEG Snapshot" },
];

export function ShareDataView({ onNotify }: { onNotify: (msg: string) => void }) {
  const [rfxOptions, setRfxOptions] = useState<ShareRfxOption[]>([]);
  const [selectedRfxId, setSelectedRfxId] = useState("");
  const [sections, setSections] = useState<SectionOption[]>([]);
  const [selectedSections, setSelectedSections] = useState<string[]>([]);
  const [includeRevisions, setIncludeRevisions] = useState(false);
  const [fmt, setFmt] = useState("zip");
  const [busyExport, setBusyExport] = useState(false);
  const [loadingRfx, setLoadingRfx] = useState(true);
  const [loadingOptions, setLoadingOptions] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Stubbed email sharing state
  const [emailTo, setEmailTo] = useState("stakeholders@example.com");
  const [emailSubject, setEmailSubject] = useState("");
  const [emailBody, setEmailBody] = useState("");
  const [busyEmail, setBusyEmail] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);

  useEffect(() => {
    setLoadingRfx(true);
    fetch("/api/rfx/share/eligible")
      .then((r) => r.json())
      .then((items: ShareRfxOption[]) => {
        setRfxOptions(items);
        if (items.length > 0 && !selectedRfxId) {
          setSelectedRfxId(items[0].id);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load active RFx list"))
      .finally(() => setLoadingRfx(false));
  }, []);

  useEffect(() => {
    if (!selectedRfxId) return;
    setLoadingOptions(true);
    fetch(`/api/rfx/${selectedRfxId}/share/options`)
      .then((r) => r.json())
      .then((data) => {
        const secs: SectionOption[] = data.sections || [];
        setSections(secs);
        setSelectedSections(secs.filter((s) => s.key !== "revisions").map((s) => s.key));
        setEmailSubject(`${data.display_ref} — Procurement Evaluation Package (${data.title})`);
        setEmailBody(
          `Hello,\n\nSharing the latest accepted procurement data package for ${data.display_ref} (${data.title}).\n\nNote: Pending or rejected revisions and soft-deleted records are excluded from accepted-data exports. Any open material issues remain marked PROVISIONAL.\n\nRegards,\nProcurement Team`
        );
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load export options"))
      .finally(() => setLoadingOptions(false));
  }, [selectedRfxId]);

  const toggleSection = (key: string) => {
    setSelectedSections((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const handleDownload = async () => {
    if (!selectedRfxId) return;
    setBusyExport(true);
    setError(null);
    try {
      const res = await fetch(`/api/rfx/${selectedRfxId}/share/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          fmt,
          sections: selectedSections,
          include_revision_history: includeRevisions,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.detail || `Export failed (${res.status})`);
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const fname = match ? match[1] : `rfx_share.${fmt}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.click();
      URL.revokeObjectURL(url);
      onNotify(`Exported ${fname} (audit-logged).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Export failed");
    } finally {
      setBusyExport(false);
    }
  };

  const handleSaveEmail = async () => {
    if (!selectedRfxId) return;
    setBusyEmail(true);
    setError(null);
    try {
      const res = await fetch(`/api/rfx/${selectedRfxId}/share/email-save`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipients: emailTo.split(",").map((s) => s.trim()).filter(Boolean),
          subject: emailSubject,
          body_text: emailBody,
          selected_sections: selectedSections,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Email save failed (${res.status})`);
      onNotify(`Saved stubbed share email for ${data.display_ref} (${data.recipients}).`);
      setPreviewOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save share email");
    } finally {
      setBusyEmail(false);
    }
  };

  const activeRfx = rfxOptions.find((r) => r.id === selectedRfxId);

  if (loadingRfx) {
    return (
      <div style={{ display: "grid", gap: 14 }}>
        <LoadingBanner label="Loading Shareable RFx Events" detail="Fetching active sourcing events eligible for export packages…" />
        <SkeletonCard rows={3} />
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="section-card">
        <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Active RFx Selection (Excludes Deleted &amp; Closed)</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12, marginTop: 10, alignItems: "end" }}>
          <label style={{ display: "grid", gap: 4, fontSize: 12 }}>
            <span style={{ fontWeight: 500 }}>Select RFx</span>
            <select
              value={selectedRfxId}
              onChange={(e) => setSelectedRfxId(e.target.value)}
              style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#fff" }}
            >
              {rfxOptions.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.display_ref} — {r.title} ({r.status})
                </option>
              ))}
            </select>
          </label>
          {activeRfx && (
            <div className="mono" style={{ fontSize: 11.5, color: "var(--body-muted)", paddingBottom: 4 }}>
              {activeRfx.display_ref} · {activeRfx.category} · Vendors {activeRfx.vendor_count} · Responses {activeRfx.responses_received}
            </div>
          )}
        </div>
      </div>

      {error && <div className="section-card" style={{ background: "#fee2e2", color: "#991b1b", fontSize: 12.5 }}>{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16 }}>
        <div className="section-card" style={{ display: "grid", gap: 10 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Selectable Data Sections</div>
          {loadingOptions ? (
            <SkeletonCard rows={4} />
          ) : (
          <div style={{ display: "grid", gap: 6 }}>
            {sections.map((s) => (
              <label key={s.key} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 13, padding: "5px 8px", border: "1px solid var(--hairline)", borderRadius: 4, cursor: "pointer" }}>
                <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={selectedSections.includes(s.key)}
                    onChange={() => toggleSection(s.key)}
                  />
                  {s.label}
                </span>
                {s.count !== null && <span className="mono" style={{ fontSize: 11, color: "var(--body-muted)" }}>{s.count}</span>}
              </label>
            ))}
          </div>
          )}
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--body-muted)", marginTop: 4 }}>
            <input type="checkbox" checked={includeRevisions} onChange={(e) => setIncludeRevisions(e.target.checked)} />
            Include pending/rejected quotation revision history
          </label>
        </div>

        <div style={{ display: "grid", gap: 16, alignContent: "start" }}>
          <div className="section-card" style={{ display: "grid", gap: 10 }}>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Export Format</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 8 }}>
              {FORMATS.map((f) => (
                <button
                  key={f.key}
                  type="button"
                  className={fmt === f.key ? "btn-primary" : "btn-outline"}
                  style={{ justifyContent: "center" }}
                  onClick={() => setFmt(f.key)}
                >
                  <PackageCheck size={12} /> {f.label}
                </button>
              ))}
            </div>
            <button
              className="btn-primary"
              disabled={busyExport || !selectedRfxId || selectedSections.length === 0}
              onClick={() => void handleDownload()}
              style={{ justifyContent: "center", marginTop: 6 }}
            >
              {busyExport ? <InlineSpinner size={13} /> : <Download size={13} />} {busyExport ? "Generating Export…" : `Download ${fmt.toUpperCase()} Package`}
            </button>
          </div>

          <div className="section-card" style={{ display: "grid", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="eyebrow" style={{ color: "#9a3412" }}>Email Sharing (Stubbed — No Real SMTP)</span>
              <button className="btn-outline" onClick={() => setPreviewOpen((p) => !p)}>
                {previewOpen ? "Hide Preview" : "Preview"}
              </button>
            </div>
            <input
              type="text"
              value={emailTo}
              onChange={(e) => setEmailTo(e.target.value)}
              placeholder="Recipients (comma-separated)"
              style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
            />
            <input
              type="text"
              value={emailSubject}
              onChange={(e) => setEmailSubject(e.target.value)}
              style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
            />
            <textarea
              rows={4}
              value={emailBody}
              onChange={(e) => setEmailBody(e.target.value)}
              style={{ padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5, fontFamily: "inherit" }}
            />
            {previewOpen && (
              <div style={{ background: "#f8fafc", border: "1px solid var(--hairline)", padding: 10, borderRadius: 4, fontSize: 12 }}>
                <div><strong>To:</strong> {emailTo}</div>
                <div><strong>Subject:</strong> {emailSubject}</div>
                <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: "8px 0 0" }}>{emailBody}</pre>
              </div>
            )}
            <button className="btn-primary" disabled={busyEmail || !selectedRfxId} onClick={() => void handleSaveEmail()} style={{ justifyContent: "center" }}>
              {busyEmail ? <InlineSpinner size={13} /> : <Mail size={13} />} {busyEmail ? "Saving…" : "Save Simulated Email Record"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
