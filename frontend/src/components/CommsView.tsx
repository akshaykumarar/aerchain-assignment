import { useCallback, useEffect, useState } from "react";
import { Download, Inbox, Loader2, Mail, Upload, UserPlus } from "lucide-react";
import type { ComparisonVendor } from "../types/comparison";

interface EmailItem {
  id: string;
  vendor_code: string;
  vendor_name: string;
  direction: "outbound" | "inbound";
  email_type: string;
  subject: string;
  body_text: string;
  from_addr: string;
  to_addr: string;
  status: string;
  is_stubbed: boolean;
  created_at: string;
  attachments: {
    version_id: string;
    original_filename: string;
    file_format: string;
    version_num: number;
    doc_kind: string;
    is_duplicate: boolean;
    download_url: string;
  }[];
}

interface OrgVendor {
  id: string;
  vendor_code: string;
  name: string;
  city?: string;
  email?: string;
}

export function CommsView({
  rfxId,
  vendors,
  onUploaded,
}: {
  rfxId: string;
  vendors: ComparisonVendor[];
  onUploaded: () => Promise<void>;
}) {
  const [emails, setEmails] = useState<EmailItem[]>([]);
  const [orgVendors, setOrgVendors] = useState<OrgVendor[]>([]);
  const [selectedInviteIds, setSelectedInviteIds] = useState<string[]>([]);
  const [inviting, setInviting] = useState(false);
  const [inviteNote, setInviteNote] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<"outbox" | "inbox" | "upload">("outbox");

  // Live evaluator upload form state
  const [vendorId, setVendorId] = useState<string>(vendors[0]?.id || "");
  const [docKind, setDocKind] = useState<string>("quote");
  const [subject, setSubject] = useState<string>("Revised Vendor Quotation");
  const [bodyText, setBodyText] = useState<string>("");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<string | null>(null);

  const loadEmails = useCallback(async () => {
    const res = await fetch(`/api/rfx/${rfxId}/emails`);
    if (res.ok) setEmails(await res.json());
  }, [rfxId]);

  const loadOrgVendors = useCallback(async () => {
    const res = await fetch("/api/vendors");
    if (res.ok) {
      const data = await res.json();
      setOrgVendors(Array.isArray(data) ? data : data.vendors || []);
    }
  }, []);

  useEffect(() => {
    void loadEmails();
    void loadOrgVendors();
  }, [loadEmails, loadOrgVendors]);

  useEffect(() => {
    if (!vendorId && vendors[0]) setVendorId(vendors[0].id);
  }, [vendors, vendorId]);

  const linkedIds = new Set(vendors.map((v) => v.id));
  const unlinkedVendors = orgVendors.filter((v) => !linkedIds.has(v.id));

  const outbox = emails.filter((e) => e.direction === "outbound");
  const inbox = emails.filter((e) => e.direction === "inbound");

  const toggleInvite = (vid: string) => {
    setSelectedInviteIds((prev) =>
      prev.includes(vid) ? prev.filter((x) => x !== vid) : [...prev, vid]
    );
  };

  const handleInviteSelected = async () => {
    if (selectedInviteIds.length === 0) return;
    setInviting(true);
    setInviteNote(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/vendors/invite`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ vendor_ids: selectedInviteIds }),
      });
      const out = await res.json();
      if (!res.ok) {
        setInviteNote(out?.detail || "Failed to invite selected suppliers.");
        return;
      }
      setSelectedInviteIds([]);
      setInviteNote(
        `Invited ${out.linked_count} supplier(s) and auto-generated ${out.emails_created_count} stubbed Outbox email(s).`
      );
      await loadEmails();
      await onUploaded();
    } finally {
      setInviting(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorId || (!file && !bodyText.trim())) {
      setUploadResult("Please attach a file or paste vendor reply text.");
      return;
    }
    setUploading(true);
    setUploadResult(null);
    try {
      const fd = new FormData();
      fd.append("vendor_id", vendorId);
      fd.append("doc_kind", docKind);
      fd.append("subject", subject);
      fd.append("body_text", bodyText);
      fd.append("run_extraction", "true");
      if (file) fd.append("file", file);
      const res = await fetch(`/api/rfx/${rfxId}/emails/reply-upload`, { method: "POST", body: fd });
      const data = await res.json();
      setUploadResult(
        data.is_duplicate
          ? `Duplicate detected (SHA-256 matched prior version) — saved as v${data.version_num} info link without double-counting.`
          : data.revision_id
            ? `Revised quotation saved as v${data.version_num} and queued as Pending Buyer Review (${data.conflicts_detected} change(s)). Existing accepted quotation remains unchanged until buyer approval.`
            : `Ingested v${data.version_num} · OpenAI extraction complete · ${data.conflicts_detected} change(s) detected · comparison recalculated.`
      );
      setFile(null);
      setBodyText("");
      await loadEmails();
      await onUploaded();
    } catch (err) {
      setUploadResult(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="section-card" style={{ background: "#fff6e0", borderColor: "#f59e0b" }}>
        <div className="eyebrow" style={{ color: "#9a3412" }}>Simulated / Stubbed Email Plumbing (No Real SMTP)</div>
        <div style={{ fontSize: 13, color: "#78350f", marginTop: 2 }}>
          <strong>Outbox</strong> shows the invitation &amp; clarification emails generated automatically for suppliers (stored in PostgreSQL — no external emails sent). <strong>Inbox</strong> reflects inbound vendor replies submitted via API calls or Live Evaluator Upload.
        </div>
      </div>

      {/* Invite additional org suppliers (auto-generates Outbox email immediately) */}
      {unlinkedVendors.length > 0 && (
        <div className="section-card" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div>
              <div className="eyebrow" style={{ color: "#2e2689" }}>Invite Suppliers From Org Directory</div>
              <div style={{ fontSize: 12.5, color: "var(--body-muted)", marginTop: 2 }}>
                Select suppliers to invite. Each invite is added to the RFx and its Outbox email is generated automatically.
              </div>
            </div>
            <button
              className="btn-primary"
              disabled={inviting || selectedInviteIds.length === 0}
              onClick={() => void handleInviteSelected()}
            >
              {inviting ? (
                <>
                  <Loader2 size={12} className="spin" /> Inviting &amp; Generating…
                </>
              ) : (
                <>
                  <UserPlus size={12} /> Invite Selected ({selectedInviteIds.length})
                </>
              )}
            </button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {unlinkedVendors.map((v) => {
              const checked = selectedInviteIds.includes(v.id);
              return (
                <label
                  key={v.id}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 10px",
                    borderRadius: 4,
                    border: checked ? "1.5px solid #000000" : "1px solid var(--hairline)",
                    background: checked ? "#f4f4f5" : "#ffffff",
                    fontSize: 12,
                    cursor: "pointer",
                  }}
                >
                  <input type="checkbox" checked={checked} onChange={() => toggleInvite(v.id)} />
                  <span className="mono" style={{ fontSize: 10.5, color: "#2e2689" }}>{v.vendor_code}</span>
                  <span>{v.name}</span>
                  {v.city && <span style={{ color: "var(--body-muted)", fontSize: 11 }}>· {v.city}</span>}
                </label>
              );
            })}
          </div>
          {inviteNote && (
            <div className="mono" style={{ fontSize: 11.5, background: "#e4fbf7", color: "#065f46", padding: "6px 10px", borderRadius: 4 }}>
              {inviteNote}
            </div>
          )}
        </div>
      )}

      <div className="toggle-rail" style={{ alignSelf: "flex-start" }}>
        <button className={`toggle-pill ${subTab === "outbox" ? "active" : ""}`} onClick={() => setSubTab("outbox")}>
          <Mail size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Outbox ({outbox.length})
        </button>
        <button className={`toggle-pill ${subTab === "inbox" ? "active" : ""}`} onClick={() => setSubTab("inbox")}>
          <Inbox size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Inbox ({inbox.length})
        </button>
        <button className={`toggle-pill ${subTab === "upload" ? "active" : ""}`} onClick={() => setSubTab("upload")}>
          <Upload size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Live Evaluator Upload
        </button>
      </div>

      {subTab !== "upload" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {(subTab === "outbox" ? outbox : inbox).length === 0 && (
            <div className="section-card" style={{ color: "var(--body-muted)" }}>
              {subTab === "outbox"
                ? "No outbound emails yet. Invite suppliers above to automatically generate and preview their RFx invitation emails."
                : "No inbound vendor replies yet. Replies appear here when received via the reply-upload API or Live Evaluator Upload."}
            </div>
          )}
          {(subTab === "outbox" ? outbox : inbox).map((em) => (
            <div key={em.id} className="section-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
                <div>
                  <span className="eyebrow" style={{ color: "#2e2689", marginRight: 8 }}>Vendor {em.vendor_code} · {em.email_type}</span>
                  <strong>{em.subject}</strong>
                </div>
                <span className="status-pill derived">{em.status} · STUBBED</span>
              </div>
              <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 4 }}>
                From: {em.from_addr || "—"} → To: {em.to_addr || "—"} · {new Date(em.created_at).toLocaleString()}
              </div>
              <pre style={{ whiteSpace: "pre-wrap", fontFamily: "var(--font-sans)", fontSize: 12.5, background: "#f8fafc", padding: 10, borderRadius: 4, marginTop: 8 }}>
                {em.body_text}
              </pre>
              {em.attachments.length > 0 && (
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                  {em.attachments.map((att) => (
                    <a key={att.version_id} className="btn-outline" href={att.download_url} target="_blank" rel="noreferrer">
                      <Download size={11} /> {att.original_filename} (v{att.version_num}{att.is_duplicate ? " · DUP" : ""})
                    </a>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      ) : (
        <form onSubmit={handleUpload} className="section-card" style={{ maxWidth: 680, display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Live Vendor Document Upload &amp; Real OpenAI Extraction</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span className="eyebrow" style={{ fontSize: 10 }}>Associate With Vendor</span>
              <select className="btn-outline" value={vendorId} onChange={(e) => setVendorId(e.target.value)} style={{ textTransform: "none" }}>
                {vendors.map((v) => (
                  <option key={v.id} value={v.id}>Vendor {v.vendor_code} — {v.name}</option>
                ))}
              </select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span className="eyebrow" style={{ fontSize: 10 }}>Document Kind</span>
              <select className="btn-outline" value={docKind} onChange={(e) => setDocKind(e.target.value)} style={{ textTransform: "none" }}>
                <option value="quote">Quotation (.xlsx/.pdf/.docx/.jpg/.png/.eml/.txt)</option>
                <option value="certificate">Quality Certificate (ISO / FSC)</option>
                <option value="test_report">Test Report (NABL ECT)</option>
                <option value="questionnaire">Questionnaire Response</option>
              </select>
            </label>
          </div>
          <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Email subject" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px" }} />
          <textarea rows={4} value={bodyText} onChange={(e) => setBodyText(e.target.value)} placeholder="Optional plain-text vendor reply body…" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px" }} />
          <input type="file" accept=".xlsx,.pdf,.docx,.jpg,.jpeg,.png,.eml,.txt,.csv" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <button className="btn-primary" type="submit" disabled={uploading || !vendorId} style={{ alignSelf: "flex-start" }}>
            <Upload size={12} /> {uploading ? "Uploading & Extracting (Real OpenAI)…" : "Ingest, Extract & Recalculate"}
          </button>
          {uploadResult && <div className="mono" style={{ fontSize: 11.5, background: "#e4fbf7", color: "#065f46", padding: 10, borderRadius: 4 }}>{uploadResult}</div>}
        </form>
      )}
    </div>
  );
}
