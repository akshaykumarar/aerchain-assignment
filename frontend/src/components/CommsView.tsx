import { useCallback, useEffect, useState } from "react";
import { InlineSpinner, LoadingBanner, SkeletonCard } from "./LoadingState";
import { AlertTriangle, CheckCircle2, Download, Inbox, Loader2, Mail, RefreshCw, ShieldCheck, Upload, UserPlus, XCircle } from "lucide-react";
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
    revision_status?: string;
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

interface PendingVendorApproval {
  id: string;
  vendor_name: string;
  vendor_email: string;
  vendor_gstin: string;
  vendor_city: string;
  vendor_state: string;
  contact_name: string;
  proposed_vendor_code: string;
  subject: string;
  body_text: string;
  original_filename: string | null;
  byte_size: number;
  doc_kind: string;
  cross_check: {
    risk_level?: "clear" | "medium" | "high";
    flags?: string[];
    exact_gstin_matches?: OrgVendor[];
    exact_email_matches?: OrgVendor[];
    similar_name_matches?: (OrgVendor & { similarity?: number })[];
  };
  status: string;
  created_at: string;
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
  const [pendingApprovals, setPendingApprovals] = useState<PendingVendorApproval[]>([]);
  const [selectedInviteIds, setSelectedInviteIds] = useState<string[]>([]);
  const [inviting, setInviting] = useState(false);
  const [loadingComms, setLoadingComms] = useState(true);
  const [inviteNote, setInviteNote] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<"outbox" | "inbox" | "upload" | "approvals">("outbox");

  // Live evaluator upload form state
  const [vendorId, setVendorId] = useState<string>(vendors[0]?.id || "");
  const [docKind, setDocKind] = useState<string>("quote");
  const [subject, setSubject] = useState<string>("Revised Vendor Quotation");
  const [bodyText, setBodyText] = useState<string>("");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<string | null>(null);
  const [reingestingId, setReingestingId] = useState<string | null>(null);
  const [commsNote, setCommsNote] = useState<string | null>(null);

  // New-vendor cross-check submission & review state
  const [nvDraft, setNvDraft] = useState({
    vendor_name: "",
    vendor_email: "",
    vendor_gstin: "",
    vendor_city: "",
    vendor_state: "",
    contact_name: "",
    subject: "Unsolicited Vendor Quotation",
    body_text: "",
  });
  const [nvFile, setNvFile] = useState<File | null>(null);
  const [nvBusy, setNvBusy] = useState(false);
  const [nvNote, setNvNote] = useState<string | null>(null);
  const [linkChoiceByApproval, setLinkChoiceByApproval] = useState<Record<string, string>>({});
  const [reviewNoteByApproval, setReviewNoteByApproval] = useState<Record<string, string>>({});
  const [decidingId, setDecidingId] = useState<string | null>(null);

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

  const loadPendingApprovals = useCallback(async () => {
    const res = await fetch(`/api/rfx/${rfxId}/pending-vendors`);
    if (res.ok) setPendingApprovals(await res.json());
  }, [rfxId]);

  useEffect(() => {
    let active = true;
    setLoadingComms(true);
    Promise.all([loadEmails(), loadOrgVendors(), loadPendingApprovals()]).finally(() => {
      if (active) setLoadingComms(false);
    });
    return () => {
      active = false;
    };
  }, [loadEmails, loadOrgVendors, loadPendingApprovals]);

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
      fd.append("async_job", "true");
      if (file) fd.append("file", file);
      const res = await fetch(`/api/rfx/${rfxId}/emails/reply-upload`, { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) {
        setUploadResult(data?.detail || `Upload failed (${res.status}).`);
        return;
      }
      setUploadResult(
        data.is_duplicate
          ? `Duplicate detected (SHA-256 matched prior version) — saved as v${data.version_num} info link without double-counting.`
          : data.queued
            ? `Saved v${data.version_num} safely in PostgreSQL and queued extraction on background workers (Queue #${data.queue_position ?? 1}). Track progress in W:Q.`
            : data.revision_status === "pending_review"
              ? `Latest doc saved as v${data.version_num}, compared against email body → CONFLICT / SUPPLEMENTAL found (${data.conflicts_detected}). Held in Pending Buyer Review; previous accepted quote unchanged.`
              : data.decision_mode === "auto_activated_no_conflict" && data.revision_id
                ? `Latest doc v${data.version_num} checked against email body → ZERO conflicts. Auto-activated immediately; previous version preserved as superseded.`
                : `Ingested v${data.version_num} · OpenAI extraction & email-body check complete · ${data.conflicts_detected} change(s) · comparison recalculated.`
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

  const handleReingest = async (versionId: string, filename: string) => {
    setReingestingId(versionId);
    setCommsNote(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/documents/${versionId}/reingest?async_job=true`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setCommsNote(`Re-ingest failed for ${filename}: ${data?.detail || res.status}`);
        return;
      }
      setCommsNote(
        data.queued
          ? `Queued re-ingest for ${filename} (Queue #${data.queue_position ?? 1}). Track live in the W:Q header panel.`
          : data.revision_status === "pending_review"
            ? `Re-ingested ${filename} → email-body check flagged items for Buyer Review (${data.email_reconciliation?.reason || "check Revisions"}).`
            : `Re-ingested ${filename} successfully (${data.extraction?.rows_extracted ?? 0} rows extracted, status: ${data.revision_status}).`
      );
      await loadEmails();
      await onUploaded();
    } catch (err) {
      setCommsNote(err instanceof Error ? err.message : "Re-ingest failed");
    } finally {
      setReingestingId(null);
    }
  };

  const handleStageNewVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (nvDraft.vendor_name.trim().length < 2) return;
    setNvBusy(true);
    setNvNote(null);
    try {
      const fd = new FormData();
      Object.entries(nvDraft).forEach(([k, v]) => fd.append(k, v));
      fd.append("doc_kind", "quote");
      if (nvFile) fd.append("file", nvFile);
      const res = await fetch(`/api/rfx/${rfxId}/pending-vendors/submit`, { method: "POST", body: fd });
      const out = await res.json();
      if (!res.ok) {
        setNvNote(out?.detail || "Could not stage new vendor response.");
        return;
      }
      setNvDraft({
        vendor_name: "",
        vendor_email: "",
        vendor_gstin: "",
        vendor_city: "",
        vendor_state: "",
        contact_name: "",
        subject: "Unsolicited Vendor Quotation",
        body_text: "",
      });
      setNvFile(null);
      setNvNote(`Staged "${out.vendor_name}" for cross-check & buyer approval (risk: ${out.cross_check?.risk_level || "clear"}). Nothing added to vendors table yet.`);
      await loadPendingApprovals();
      await onUploaded();
    } finally {
      setNvBusy(false);
    }
  };

  const handleDecision = async (approvalId: string, decision: "approve_new" | "link_existing" | "reject") => {
    const existingVendorId = linkChoiceByApproval[approvalId] || "";
    if (decision === "link_existing" && !existingVendorId) {
      setNvNote("Select an existing vendor from the dropdown before clicking Link Existing.");
      return;
    }
    setDecidingId(approvalId);
    setNvNote(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/pending-vendors/${approvalId}/decide`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision,
          existing_vendor_id: decision === "link_existing" ? existingVendorId : null,
          review_note: reviewNoteByApproval[approvalId] || "",
          run_extraction: true,
        }),
      });
      const out = await res.json();
      if (!res.ok) {
        setNvNote(out?.detail || "Approval action failed.");
        return;
      }
      setNvNote(`Decision applied: ${out.status}.`);
      await Promise.all([loadPendingApprovals(), loadOrgVendors(), loadEmails(), onUploaded()]);
    } finally {
      setDecidingId(null);
    }
  };

  if (loadingComms) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <LoadingBanner label="Loading Suppliers & Communications" detail="Fetching Outbox invites, Inbox replies, org vendors & pending approvals…" />
        <SkeletonCard rows={3} />
        <SkeletonCard rows={3} />
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="section-card" style={{ background: "#fff6e0", borderColor: "#f59e0b" }}>
        <div className="eyebrow" style={{ color: "#9a3412" }}>Simulated / Stubbed Email Plumbing (No Real SMTP)</div>
        <div style={{ fontSize: 13, color: "#78350f", marginTop: 2 }}>
          <strong>Outbox</strong> shows the invitation &amp; clarification emails generated automatically for suppliers (stored in PostgreSQL — no external emails sent). <strong>Inbox</strong> reflects inbound vendor replies submitted via API calls or Live Evaluator Upload. Replies from unknown vendors are staged in <strong>New Vendor Approvals</strong> for cross-check before entering the vendor database.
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
        <button className={`toggle-pill ${subTab === "approvals" ? "active" : ""}`} onClick={() => setSubTab("approvals")}>
          <ShieldCheck size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> New Vendor Approvals ({pendingApprovals.length})
        </button>
        <button className={`toggle-pill ${subTab === "upload" ? "active" : ""}`} onClick={() => setSubTab("upload")}>
          <Upload size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Live Evaluator Upload
        </button>
      </div>

      {subTab === "approvals" && (
        <div style={{ display: "grid", gap: 14 }}>
          {nvNote && (
            <div className="mono" style={{ fontSize: 11.5, background: "#e4fbf7", color: "#065f46", padding: "8px 12px", borderRadius: 4 }}>
              {nvNote}
            </div>
          )}

          {pendingApprovals.length === 0 ? (
            <div className="section-card" style={{ color: "var(--body-muted)", fontSize: 13 }}>
              No new-vendor responses awaiting approval right now. Unknown vendors submitting replies are cross-checked against GSTIN, email, and name similarity before entering the vendor directory.
            </div>
          ) : (
            pendingApprovals.map((ap) => {
              const risk = ap.cross_check.risk_level || "clear";
              const riskStyle =
                risk === "high"
                  ? { bg: "#fee2e2", fg: "#991b1b" }
                  : risk === "medium"
                    ? { bg: "#fef3c7", fg: "#92400e" }
                    : { bg: "#e4fbf7", fg: "#065f46" };
              return (
                <div key={ap.id} className="section-card" style={{ display: "grid", gap: 10 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8, flexWrap: "wrap" }}>
                    <div>
                      <div className="eyebrow" style={{ color: "#2e2689" }}>Pending New Vendor Response</div>
                      <h4 style={{ margin: "3px 0 2px", fontSize: 16, fontWeight: 500 }}>{ap.vendor_name}</h4>
                      <div className="mono" style={{ fontSize: 11, color: "var(--body-muted)" }}>
                        {ap.vendor_email || "No email"} · GSTIN: {ap.vendor_gstin || "Not provided"} · {[ap.vendor_city, ap.vendor_state].filter(Boolean).join(", ") || "Location unknown"}
                      </div>
                    </div>
                    <span className="mono" style={{ fontSize: 10.5, padding: "2px 7px", borderRadius: 3, background: riskStyle.bg, color: riskStyle.fg }}>
                      Cross-Check: {risk.toUpperCase()}
                    </span>
                  </div>

                  {(ap.cross_check.flags?.length ?? 0) > 0 && (
                    <div style={{ background: "#fff6e0", border: "1px solid #fcd34d", padding: "7px 10px", borderRadius: 4, fontSize: 12, color: "#78350f", display: "grid", gap: 3 }}>
                      {ap.cross_check.flags!.map((f, i) => (
                        <div key={i} style={{ display: "flex", gap: 5, alignItems: "center" }}>
                          <AlertTriangle size={12} /> <span>{f}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {ap.body_text && (
                    <pre style={{ whiteSpace: "pre-wrap", fontFamily: "var(--font-sans)", fontSize: 12, background: "#f8fafc", padding: 8, borderRadius: 4, margin: 0 }}>
                      {ap.body_text}
                    </pre>
                  )}
                  {ap.original_filename && (
                    <div className="mono" style={{ fontSize: 11, color: "#2e2689" }}>
                      Attachment staged: {ap.original_filename} ({ap.byte_size} bytes)
                    </div>
                  )}

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", paddingTop: 8, borderTop: "1px solid var(--hairline)" }}>
                    <input
                      type="text"
                      placeholder="Review rationale / note"
                      value={reviewNoteByApproval[ap.id] || ""}
                      onChange={(e) => setReviewNoteByApproval((p) => ({ ...p, [ap.id]: e.target.value }))}
                      style={{ flex: 1, minWidth: 180, padding: "6px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12 }}
                    />
                    <button
                      className="btn-primary"
                      disabled={decidingId === ap.id}
                      onClick={() => void handleDecision(ap.id, "approve_new")}
                    >
                      <CheckCircle2 size={12} /> Approve as New Vendor
                    </button>
                    <select
                      value={linkChoiceByApproval[ap.id] || ""}
                      onChange={(e) => setLinkChoiceByApproval((p) => ({ ...p, [ap.id]: e.target.value }))}
                      className="btn-outline"
                      style={{ textTransform: "none" }}
                    >
                      <option value="">Link to existing…</option>
                      {orgVendors.map((v) => (
                        <option key={v.id} value={v.id}>{v.vendor_code} — {v.name}</option>
                      ))}
                    </select>
                    <button
                      className="btn-outline"
                      disabled={decidingId === ap.id || !linkChoiceByApproval[ap.id]}
                      onClick={() => void handleDecision(ap.id, "link_existing")}
                    >
                      Link Existing
                    </button>
                    <button
                      className="btn-outline"
                      style={{ color: "#991b1b" }}
                      disabled={decidingId === ap.id}
                      onClick={() => void handleDecision(ap.id, "reject")}
                    >
                      <XCircle size={12} /> Reject
                    </button>
                  </div>
                </div>
              );
            })
          )}

          {/* Stage an unsolicited/new vendor response */}
          <form onSubmit={handleStageNewVendor} className="section-card" style={{ background: "#fafafa", display: "grid", gap: 10 }}>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Stage New / Unlisted Vendor Response (Cross-Check Queue)</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 8 }}>
              <input required placeholder="Vendor legal name *" value={nvDraft.vendor_name} onChange={(e) => setNvDraft((p) => ({ ...p, vendor_name: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <input placeholder="Email" value={nvDraft.vendor_email} onChange={(e) => setNvDraft((p) => ({ ...p, vendor_email: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <input placeholder="GSTIN" value={nvDraft.vendor_gstin} onChange={(e) => setNvDraft((p) => ({ ...p, vendor_gstin: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <input placeholder="City" value={nvDraft.vendor_city} onChange={(e) => setNvDraft((p) => ({ ...p, vendor_city: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <input placeholder="State" value={nvDraft.vendor_state} onChange={(e) => setNvDraft((p) => ({ ...p, vendor_state: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
              <input placeholder="Contact person" value={nvDraft.contact_name} onChange={(e) => setNvDraft((p) => ({ ...p, contact_name: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
            </div>
            <textarea rows={2} placeholder="Quote email body / notes" value={nvDraft.body_text} onChange={(e) => setNvDraft((p) => ({ ...p, body_text: e.target.value }))} style={{ padding: 7, border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }} />
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <input type="file" accept=".xlsx,.pdf,.docx,.jpg,.jpeg,.png,.eml,.txt,.csv" onChange={(e) => setNvFile(e.target.files?.[0] || null)} />
              <button className="btn-primary" type="submit" disabled={nvBusy || nvDraft.vendor_name.trim().length < 2}>
                {nvBusy ? "Running Cross-Check…" : "Submit for Buyer Approval"}
              </button>
            </div>
          </form>
        </div>
      )}

      {(subTab === "outbox" || subTab === "inbox") && (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {commsNote && (
            <div className="section-card" style={{ background: "#f8fafc", fontSize: 12.5 }}>
              {commsNote}
            </div>
          )}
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
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8, alignItems: "center" }}>
                  {em.attachments.map((att) => (
                    <div key={att.version_id} style={{ display: "inline-flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                      <a className="btn-outline" href={att.download_url} target="_blank" rel="noreferrer">
                        <Download size={11} /> {att.original_filename} (v{att.version_num}{att.is_duplicate ? " · DUP" : ""})
                      </a>
                      {att.revision_status && (
                        <span
                          className={`status-pill ${att.revision_status === "accepted" ? "buyer_confirmed" : att.revision_status === "pending_review" ? "ambiguous" : att.revision_status === "ignored" ? "missing" : "derived"}`}
                        >
                          {att.revision_status.replace(/_/g, " ")}
                        </span>
                      )}
                      {subTab === "inbox" && !att.is_duplicate && (
                        <button
                          type="button"
                          className="btn-outline"
                          disabled={reingestingId === att.version_id}
                          onClick={() => void handleReingest(att.version_id, att.original_filename)}
                          title="Re-run extraction and email-body reconciliation from stored immutable binary"
                        >
                          {reingestingId === att.version_id ? <InlineSpinner size={11} /> : <RefreshCw size={11} />}
                          {reingestingId === att.version_id ? "Re-ingesting…" : "Re-ingest"}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {subTab === "upload" && (
        <form onSubmit={handleUpload} className="section-card" style={{ maxWidth: 680, display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Live Vendor Document Upload &amp; Real OpenAI Extraction</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span className="eyebrow" style={{ fontSize: 10 }}>Associate With Invited Vendor</span>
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
            {uploading ? <InlineSpinner size={12} /> : <Upload size={12} />} {uploading ? "Uploading & Extracting (Real OpenAI)…" : "Ingest, Extract & Recalculate"}
          </button>
          {uploadResult && <div className="mono" style={{ fontSize: 11.5, background: "#e4fbf7", color: "#065f46", padding: 10, borderRadius: 4 }}>{uploadResult}</div>}
        </form>
      )}
    </div>
  );
}
