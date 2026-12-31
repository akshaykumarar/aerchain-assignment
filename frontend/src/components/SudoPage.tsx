import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { InlineSpinner } from "./LoadingState";
import {
  CheckCircle2,
  Link2,
  Play,
  Search,
  ShieldAlert,
  Sparkles,
  Upload,
  UserCog,
  UserPlus,
} from "lucide-react";

interface SudoRfxItem {
  id: string;
  rfx_number: number;
  display_ref: string;
  title: string;
  category: string;
  buyer_company: string;
  status: string;
  derived_status: string;
  line_count: number;
  vendor_count: number;
  invites_sent: number;
  responses_received: number;
  open_material_issues: number;
  pending_revisions: number;
}

interface SudoVendor {
  id: string;
  vendor_code: string;
  name: string;
  city?: string;
  state?: string;
  contact_name?: string;
  email?: string;
  gstin?: string;
  notes?: string;
  response_status?: string;
  qualification_status?: string;
  active_rfx_count?: number;
}

interface SudoExecutionLog {
  id: string;
  action_type: string;
  idempotency_key: string | null;
  status: string;
  result: Record<string, unknown>;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

interface AiCheckResult {
  rfx_id: string;
  display_ref: string;
  vendor_id: string;
  vendor_code: string;
  ai_status: "succeeded" | "failed" | "timed_out";
  model_id: string | null;
  ai_error: string | null;
  ai_classification: {
    intent: string;
    is_same_seller_same_rfx: boolean;
    recommended_action: string;
    summary: string;
    changed_fields: string[];
    risk_flags: string[];
    evidence_notes: string[];
  } | null;
  deterministic_checks: {
    changed_fields: string[];
    field_diffs: Record<string, { previous: string; proposed: string }>;
    has_quote_payload: boolean;
    has_existing_accepted_quote: boolean;
    file_sha256: string | null;
    exact_sha256_match: { version_num: number; original_filename: string; revision_status: string } | null;
    gstin_conflicts: { vendor_code: string; name: string; gstin: string }[];
    email_conflicts: { vendor_code: string; name: string; email: string }[];
    name_conflicts: { vendor_code: string; name: string }[];
    injection_flags: { pattern_name: string; verbatim_text: string; line_num: number }[];
    preview_warning: string | null;
  };
}

interface ToastMsg {
  id: number;
  kind: "success" | "warning" | "error";
  text: string;
}

type SellerMode = "create" | "modify" | "link";

function makeKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `sudo-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

const inputStyle: React.CSSProperties = {
  padding: 8,
  border: "1px solid var(--hairline-strong)",
  borderRadius: 4,
  fontSize: 12.5,
  background: "#fff",
  width: "100%",
};

export function SudoPage() {
  const [search, setSearch] = useState("");
  const [rfxItems, setRfxItems] = useState<SudoRfxItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [vendors, setVendors] = useState<SudoVendor[]>([]);
  const [globalVendors, setGlobalVendors] = useState<SudoVendor[]>([]);
  const [executions, setExecutions] = useState<SudoExecutionLog[]>([]);
  const [actionType, setActionType] = useState("full_reprocess");
  const [note, setNote] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [triggerKey, setTriggerKey] = useState(() => makeKey());
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);

  // Seller Management state (Create / Modify with AI check / Link Existing)
  const [sellerMode, setSellerMode] = useState<SellerMode>("create");
  const [createForm, setCreateForm] = useState({
    vendor_code: "",
    name: "",
    city: "",
    state: "",
    contact_name: "",
    email: "",
    gstin: "",
    notes: "",
  });
  const [linkVendorId, setLinkVendorId] = useState("");
  const [modifyVendorId, setModifyVendorId] = useState("");
  const [modifyForm, setModifyForm] = useState({
    name: "",
    city: "",
    state: "",
    contact_name: "",
    email: "",
    gstin: "",
    notes: "",
    operator_note: "",
  });
  const [modifySubject, setModifySubject] = useState("Revised Quotation Submission");
  const [modifyBodyText, setModifyBodyText] = useState("");
  const [modifyFile, setModifyFile] = useState<File | null>(null);
  const [modifyDocKind, setModifyDocKind] = useState("quote");
  const [aiChecking, setAiChecking] = useState(false);
  const [aiCheckResult, setAiCheckResult] = useState<AiCheckResult | null>(null);
  const [sellerConfirmOpen, setSellerConfirmOpen] = useState(false);
  const [sellerKey, setSellerKey] = useState(() => makeKey());
  const [sellerBusy, setSellerBusy] = useState(false);

  // Direct Seller response ingestion via /sudo
  const [vendorId, setVendorId] = useState("");
  const [subject, setSubject] = useState("Revised Quotation Submission");
  const [bodyText, setBodyText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [docKind, setDocKind] = useState("quote");
  const [ingesting, setIngesting] = useState(false);

  const [toasts, setToasts] = useState<ToastMsg[]>([]);
  const rfxItemsRef = useRef<SudoRfxItem[]>([]);
  rfxItemsRef.current = rfxItems;

  const pushToast = useCallback((kind: ToastMsg["kind"], text: string) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev, { id, kind, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 6000);
  }, []);

  const loadRfxList = useCallback(async (q: string) => {
    const qs = q.trim() ? `?search=${encodeURIComponent(q.trim())}` : "";
    const res = await fetch(`/api/sudo/rfx${qs}`);
    if (!res.ok) throw new Error(`Failed to load active RFx list (${res.status})`);
    const list: SudoRfxItem[] = await res.json();
    setRfxItems(list);
    return list;
  }, []);

  const loadGlobalVendors = useCallback(async () => {
    const res = await fetch("/api/sudo/vendors");
    if (res.ok) {
      const list: SudoVendor[] = await res.json();
      setGlobalVendors(list);
    }
  }, []);

  const loadSelectedDetails = useCallback(async (rfxId: string) => {
    const [vRes, eRes] = await Promise.all([
      fetch(`/api/sudo/rfx/${rfxId}/vendors`),
      fetch(`/api/sudo/rfx/${rfxId}/executions`),
    ]);
    if (vRes.ok) {
      const vs: SudoVendor[] = await vRes.json();
      setVendors(vs);
      if (vs.length > 0) {
        setVendorId((prev) => (vs.some((v) => v.id === prev) ? prev : vs[0].id));
        setModifyVendorId((prev) => (vs.some((v) => v.id === prev) ? prev : vs[0].id));
      } else {
        setVendorId("");
        setModifyVendorId("");
      }
    }
    if (eRes.ok) {
      setExecutions(await eRes.json());
    }
  }, []);

  useEffect(() => {
    loadGlobalVendors().catch(() => {});
  }, [loadGlobalVendors]);

  useEffect(() => {
    loadRfxList(search)
      .then((list) => {
        if (list.length > 0 && !selectedId) {
          setSelectedId(list[0].id);
        }
      })
      .catch((e) => pushToast("error", e instanceof Error ? e.message : "Failed to load RFx list"));
  }, [search, loadRfxList, pushToast, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    setAiCheckResult(null);
    loadSelectedDetails(selectedId)
      .then(() => {
        const found = rfxItemsRef.current.find((r) => r.id === selectedId);
        if (found) pushToast("success", `Loaded ${found.display_ref} (${found.derived_status}).`);
      })
      .catch((e) => pushToast("error", e instanceof Error ? e.message : "Failed to load RFx details"));
  }, [selectedId, loadSelectedDetails, pushToast]);

  // Populate modify form whenever selected vendor changes
  useEffect(() => {
    const v = vendors.find((x) => x.id === modifyVendorId);
    if (!v) return;
    setModifyForm({
      name: v.name || "",
      city: v.city || "",
      state: v.state || "",
      contact_name: v.contact_name || "",
      email: v.email || "",
      gstin: v.gstin || "",
      notes: v.notes || "",
      operator_note: "",
    });
    setAiCheckResult(null);
  }, [modifyVendorId, vendors]);

  const unlinkedGlobalVendors = useMemo(() => {
    const linkedIds = new Set(vendors.map((v) => v.id));
    return globalVendors.filter((gv) => !linkedIds.has(gv.id));
  }, [globalVendors, vendors]);

  useEffect(() => {
    if (unlinkedGlobalVendors.length > 0 && !unlinkedGlobalVendors.some((v) => v.id === linkVendorId)) {
      setLinkVendorId(unlinkedGlobalVendors[0].id);
    }
  }, [unlinkedGlobalVendors, linkVendorId]);

  const selected = rfxItems.find((r) => r.id === selectedId) || null;
  const modifyVendor = vendors.find((v) => v.id === modifyVendorId) || null;
  const linkVendor = unlinkedGlobalVendors.find((v) => v.id === linkVendorId) || null;

  const handleConfirmTrigger = async () => {
    if (!selected) return;
    setBusy(true);
    setLastError(null);
    setLastResult(null);
    try {
      const res = await fetch(`/api/sudo/rfx/${selected.id}/trigger?async_job=true`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": triggerKey,
        },
        body: JSON.stringify({ action_type: actionType, confirmed: true, note }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Trigger failed (${res.status})`);
      setConfirmOpen(false);
      setNote("");
      setTriggerKey(makeKey());
      setLastResult(JSON.stringify(data.queued ? data : data.result, null, 2));
      pushToast(
        data.idempotent_replay ? "warning" : "success",
        data.idempotent_replay
          ? `Idempotent replay detected for ${data.display_ref}; duplicate execution prevented.`
          : data.queued
            ? `${data.display_ref} · ${data.action_type} queued on background workers (Queue #${data.queue_position ?? 1}).`
            : `${data.display_ref} · ${data.action_type} completed and persisted.`
      );
      await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id)]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Trigger failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleRunAiCheck = async () => {
    if (!selected || !modifyVendor) return;
    setAiChecking(true);
    setLastError(null);
    setAiCheckResult(null);
    try {
      const fd = new FormData();
      fd.append("name", modifyForm.name);
      fd.append("city", modifyForm.city);
      fd.append("state", modifyForm.state);
      fd.append("contact_name", modifyForm.contact_name);
      fd.append("email", modifyForm.email);
      fd.append("gstin", modifyForm.gstin);
      fd.append("notes", modifyForm.notes);
      fd.append("subject", modifySubject);
      fd.append("body_text", modifyBodyText);
      if (modifyFile) fd.append("file", modifyFile);

      const res = await fetch(`/api/sudo/rfx/${selected.id}/vendors/${modifyVendor.id}/ai-check`, {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `AI check failed (${res.status})`);
      setAiCheckResult(data);
      setLastResult(JSON.stringify(data, null, 2));
      if (data.ai_status === "succeeded" && data.ai_classification) {
        pushToast("success", `AI check complete: ${data.ai_classification.intent} → ${data.ai_classification.recommended_action}.`);
      } else {
        pushToast("warning", `AI call ${data.ai_status}; deterministic checks completed.`);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "AI check failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setAiChecking(false);
    }
  };

  const handleConfirmSellerAction = async () => {
    if (!selected) return;
    setSellerBusy(true);
    setLastError(null);
    setLastResult(null);
    try {
      if (sellerMode === "create" || sellerMode === "link") {
        const payload =
          sellerMode === "create"
            ? {
                ...createForm,
                vendor_code: createForm.vendor_code.trim().toUpperCase(),
                link_existing_if_code_exists: false,
                confirmed: true,
              }
            : {
                vendor_code: linkVendor?.vendor_code || "",
                name: linkVendor?.name || "",
                city: linkVendor?.city || "",
                state: linkVendor?.state || "",
                contact_name: linkVendor?.contact_name || "",
                email: linkVendor?.email || "",
                gstin: linkVendor?.gstin || "",
                notes: linkVendor?.notes || "",
                link_existing_if_code_exists: true,
                confirmed: true,
              };
        const res = await fetch(`/api/sudo/rfx/${selected.id}/vendors`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": sellerKey,
          },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Seller operation failed (${res.status})`);
        setSellerConfirmOpen(false);
        setSellerKey(makeKey());
        setLastResult(JSON.stringify(data, null, 2));
        const addedVendorId = data.result?.vendor?.id;
        const addedCode = data.result?.vendor?.vendor_code;
        if (sellerMode === "create") {
          setCreateForm({ vendor_code: "", name: "", city: "", state: "", contact_name: "", email: "", gstin: "", notes: "" });
        }
        await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id), loadGlobalVendors()]);
        if (addedVendorId) {
          setVendorId(addedVendorId);
          setModifyVendorId(addedVendorId);
        }
        pushToast(
          data.idempotent_replay ? "warning" : "success",
          data.idempotent_replay
            ? `Idempotent replay: Vendor ${addedCode || ""} already processed.`
            : `${sellerMode === "create" ? "Created & linked" : "Linked existing"} Vendor ${addedCode || ""} to ${data.display_ref}. Qualification requires questionnaire & valid proof docs.`
        );
      } else if (modifyVendor) {
        const fd = new FormData();
        fd.append("confirmed", "true");
        fd.append("name", modifyForm.name);
        fd.append("city", modifyForm.city);
        fd.append("state", modifyForm.state);
        fd.append("contact_name", modifyForm.contact_name);
        fd.append("email", modifyForm.email);
        fd.append("gstin", modifyForm.gstin);
        fd.append("notes", modifyForm.notes);
        fd.append("note", modifyForm.operator_note);
        fd.append("subject", modifySubject);
        fd.append("body_text", modifyBodyText);
        fd.append("doc_kind", modifyDocKind);
        fd.append("run_extraction", "true");
        if (modifyFile) fd.append("file", modifyFile);

        const res = await fetch(`/api/sudo/rfx/${selected.id}/vendors/${modifyVendor.id}/smart-modify`, {
          method: "POST",
          headers: { "Idempotency-Key": sellerKey },
          body: fd,
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Seller modification failed (${res.status})`);
        setSellerConfirmOpen(false);
        setSellerKey(makeKey());
        setModifyFile(null);
        setModifyBodyText("");
        setAiCheckResult(null);
        setLastResult(JSON.stringify(data, null, 2));
        await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id), loadGlobalVendors()]);
        const qi = data.result?.quote_ingestion;
        if (qi?.is_duplicate) {
          pushToast("warning", `Vendor ${modifyVendor.vendor_code} updated; attached file matched an existing SHA-256 hash (no duplicate created).`);
        } else if (qi?.revision_id) {
          pushToast("success", `Vendor ${modifyVendor.vendor_code} updated & resent quote queued as NEW pending revision (accepted quote preserved).`);
        } else if (qi) {
          pushToast("success", `Vendor ${modifyVendor.vendor_code} updated & quote ingested (v${qi.version_num}).`);
        } else {
          pushToast("success", `Vendor ${modifyVendor.vendor_code} profile updated and audit-logged.`);
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Seller operation failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setSellerBusy(false);
    }
  };

  const handleIngestResponse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !vendorId || (!file && !bodyText.trim())) {
      pushToast("warning", "Select a vendor and attach a file or enter message text.");
      return;
    }
    setIngesting(true);
    setLastError(null);
    try {
      const fd = new FormData();
      fd.append("vendor_id", vendorId);
      fd.append("subject", subject);
      fd.append("body_text", bodyText);
      fd.append("doc_kind", docKind);
      fd.append("run_extraction", "true");
      if (file) fd.append("file", file);
      const res = await fetch(`/api/rfx/${selected.id}/emails/reply-upload`, { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Ingestion failed (${res.status})`);
      setFile(null);
      setBodyText("");
      setLastResult(JSON.stringify(data, null, 2));
      if (data.is_duplicate) {
        pushToast("warning", `Duplicate submission detected for ${selected.display_ref}; linked without creating a duplicate.`);
      } else if (data.revision_id) {
        pushToast("success", `Revised quotation queued as Pending Buyer Review for ${selected.display_ref} (accepted quote preserved).`);
      } else {
        pushToast("success", `Seller response ingested for ${selected.display_ref} (v${data.version_num}).`);
      }
      await Promise.all([loadRfxList(search), loadSelectedDetails(selected.id)]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Ingestion failed";
      setLastError(msg);
      pushToast("error", msg);
    } finally {
      setIngesting(false);
    }
  };

  const canOpenSellerConfirm =
    (sellerMode === "create" && createForm.vendor_code.trim().length >= 1 && createForm.name.trim().length >= 2) ||
    (sellerMode === "link" && !!linkVendor) ||
    (sellerMode === "modify" && !!modifyVendor && modifyForm.name.trim().length >= 2);

  return (
    <div style={{ minHeight: "100vh", background: "#f8fafc" }}>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-mark">
            <span className="eyebrow" style={{ color: "#fbbf24" }}>INTERNAL OPS</span>
            <span>/sudo Operations Console</span>
          </div>
          <span className="badge-dark" style={{ color: "#fde68a" }}>Not Linked in Buyer Navigation</span>
        </div>
      </header>

      <main className="container" style={{ display: "grid", gap: 16 }}>
        <div className="section-card" style={{ display: "grid", gap: 12 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Active RFx Selector (RFx-Isolated)</div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <div style={{ position: "relative", minWidth: 260 }}>
              <Search size={13} style={{ position: "absolute", left: 10, top: 10, color: "var(--body-muted)" }} />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search RFx #1343 or title…"
                style={{ width: "100%", padding: "7px 10px 7px 30px", border: "1px solid var(--hairline-strong)", borderRadius: 4, fontSize: 12.5 }}
              />
            </div>
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              style={{ flex: 1, minWidth: 280, padding: 8, border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#fff" }}
            >
              {rfxItems.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.display_ref} — {r.title} [{r.derived_status}]
                </option>
              ))}
            </select>
          </div>
          {selected && (
            <div className="mono" style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 11.5, paddingTop: 6, borderTop: "1px solid var(--hairline)" }}>
              <span><strong>{selected.display_ref}</strong></span>
              <span>Category: {selected.category}</span>
              <span>Status: <strong>{selected.derived_status}</strong></span>
              <span>Lines: {selected.line_count}</span>
              <span>Vendors: {selected.vendor_count}</span>
              <span>Responses: {selected.responses_received}</span>
              <span>Open Material Issues: {selected.open_material_issues}</span>
              <span>Pending Revisions: {selected.pending_revisions}</span>
            </div>
          )}
        </div>

        {selected && (
          <>
            {/* Seller Management Card: Create New / Modify Existing (with AI check) / Link Existing */}
            <div className="section-card" style={{ display: "grid", gap: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                <div>
                  <div className="eyebrow" style={{ color: "#065f46" }}>Seller Management (Create · AI-Checked Modify · Link)</div>
                  <div style={{ fontSize: 12.5, color: "var(--body-muted)", marginTop: 2 }}>
                    Add new sellers to {selected.display_ref}, link existing catalog sellers, or modify a seller with AI re-quote detection. Resent quotes from an existing seller are queued as new quote versions without overwriting accepted quotes.
                  </div>
                </div>
                <div className="toggle-rail" role="tablist" aria-label="Seller management mode">
                  <button type="button" className={`toggle-pill ${sellerMode === "create" ? "active" : ""}`} onClick={() => setSellerMode("create")}>
                    <UserPlus size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Create New
                  </button>
                  <button type="button" className={`toggle-pill ${sellerMode === "modify" ? "active" : ""}`} onClick={() => setSellerMode("modify")}>
                    <UserCog size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Modify (AI Check)
                  </button>
                  <button type="button" className={`toggle-pill ${sellerMode === "link" ? "active" : ""}`} onClick={() => setSellerMode("link")}>
                    <Link2 size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} /> Link Existing
                  </button>
                </div>
              </div>

              {sellerMode === "create" && (
                <div style={{ display: "grid", gap: 10 }}>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: 8 }}>
                    <input
                      type="text"
                      value={createForm.vendor_code}
                      onChange={(e) => setCreateForm((p) => ({ ...p, vendor_code: e.target.value.toUpperCase() }))}
                      placeholder="Vendor Code * (e.g. F)"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.name}
                      onChange={(e) => setCreateForm((p) => ({ ...p, name: e.target.value }))}
                      placeholder="Company Legal Name *"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.city}
                      onChange={(e) => setCreateForm((p) => ({ ...p, city: e.target.value }))}
                      placeholder="City"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.state}
                      onChange={(e) => setCreateForm((p) => ({ ...p, state: e.target.value }))}
                      placeholder="State"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.contact_name}
                      onChange={(e) => setCreateForm((p) => ({ ...p, contact_name: e.target.value }))}
                      placeholder="Contact Name"
                      style={inputStyle}
                    />
                    <input
                      type="email"
                      value={createForm.email}
                      onChange={(e) => setCreateForm((p) => ({ ...p, email: e.target.value }))}
                      placeholder="Contact Email"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.gstin}
                      onChange={(e) => setCreateForm((p) => ({ ...p, gstin: e.target.value.toUpperCase() }))}
                      placeholder="GSTIN (optional)"
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      value={createForm.notes}
                      onChange={(e) => setCreateForm((p) => ({ ...p, notes: e.target.value }))}
                      placeholder="Operator notes"
                      style={inputStyle}
                    />
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                    <span className="mono" style={{ fontSize: 11, color: "var(--body-muted)" }}>
                      Starts as pending_review; upload questionnaire &amp; valid proof certs to qualify.
                    </span>
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={!canOpenSellerConfirm}
                      onClick={() => {
                        setSellerKey(makeKey());
                        setSellerConfirmOpen(true);
                      }}
                    >
                      <UserPlus size={12} /> Create &amp; Link Seller to {selected.display_ref}
                    </button>
                  </div>
                </div>
              )}

              {sellerMode === "link" && (
                <div style={{ display: "grid", gap: 10 }}>
                  {unlinkedGlobalVendors.length === 0 ? (
                    <div style={{ fontSize: 12.5, color: "var(--body-muted)" }}>
                      All existing global sellers are already linked to {selected.display_ref}. Switch to <strong>Create New</strong> to register another seller.
                    </div>
                  ) : (
                    <>
                      <select
                        value={linkVendorId}
                        onChange={(e) => setLinkVendorId(e.target.value)}
                        style={inputStyle}
                      >
                        {unlinkedGlobalVendors.map((gv) => (
                          <option key={gv.id} value={gv.id}>
                            Vendor {gv.vendor_code} — {gv.name} ({gv.city || "No city"} · {gv.active_rfx_count ?? 0} active RFx)
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        className="btn-primary"
                        style={{ justifySelf: "end" }}
                        disabled={!canOpenSellerConfirm}
                        onClick={() => {
                          setSellerKey(makeKey());
                          setSellerConfirmOpen(true);
                        }}
                      >
                        <Link2 size={12} /> Link Vendor {linkVendor?.vendor_code} to {selected.display_ref}
                      </button>
                    </>
                  )}
                </div>
              )}

              {sellerMode === "modify" && (
                <div style={{ display: "grid", gap: 10 }}>
                  <select
                    value={modifyVendorId}
                    onChange={(e) => setModifyVendorId(e.target.value)}
                    style={inputStyle}
                  >
                    {vendors.length === 0 && <option value="">No linked sellers yet</option>}
                    {vendors.map((v) => (
                      <option key={v.id} value={v.id}>
                        Vendor {v.vendor_code} — {v.name} [{v.qualification_status || "pending_review"}]
                      </option>
                    ))}
                  </select>
                  {modifyVendor && (
                    <>
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: 8 }}>
                        <input type="text" value={modifyForm.name} onChange={(e) => setModifyForm((p) => ({ ...p, name: e.target.value }))} placeholder="Company Legal Name *" style={inputStyle} />
                        <input type="text" value={modifyForm.city} onChange={(e) => setModifyForm((p) => ({ ...p, city: e.target.value }))} placeholder="City" style={inputStyle} />
                        <input type="text" value={modifyForm.state} onChange={(e) => setModifyForm((p) => ({ ...p, state: e.target.value }))} placeholder="State" style={inputStyle} />
                        <input type="text" value={modifyForm.contact_name} onChange={(e) => setModifyForm((p) => ({ ...p, contact_name: e.target.value }))} placeholder="Contact Name" style={inputStyle} />
                        <input type="email" value={modifyForm.email} onChange={(e) => setModifyForm((p) => ({ ...p, email: e.target.value }))} placeholder="Contact Email" style={inputStyle} />
                        <input type="text" value={modifyForm.gstin} onChange={(e) => setModifyForm((p) => ({ ...p, gstin: e.target.value.toUpperCase() }))} placeholder="GSTIN" style={inputStyle} />
                        <input type="text" value={modifyForm.notes} onChange={(e) => setModifyForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Vendor notes" style={inputStyle} />
                        <input type="text" value={modifyForm.operator_note} onChange={(e) => setModifyForm((p) => ({ ...p, operator_note: e.target.value }))} placeholder="Audit reason (optional)" style={inputStyle} />
                      </div>

                      <div style={{ background: "#f8fafc", border: "1px solid var(--hairline)", borderRadius: 4, padding: 10, display: "grid", gap: 8 }}>
                        <div className="eyebrow" style={{ color: "#2e2689" }}>Optional Resent Quote / Document (Checked by AI &amp; Treated as New Quote Version)</div>
                        <div style={{ display: "grid", gridTemplateColumns: "1fr 220px", gap: 8 }}>
                          <input type="text" value={modifySubject} onChange={(e) => setModifySubject(e.target.value)} placeholder="Submission subject" style={inputStyle} />
                          <select value={modifyDocKind} onChange={(e) => setModifyDocKind(e.target.value)} style={inputStyle}>
                            <option value="quote">Quotation / Re-Quote</option>
                            <option value="certificate">Certificate (ISO / FSC)</option>
                            <option value="test_report">Test Report (ECT)</option>
                            <option value="questionnaire">Questionnaire</option>
                          </select>
                        </div>
                        <textarea
                          rows={2}
                          value={modifyBodyText}
                          onChange={(e) => setModifyBodyText(e.target.value)}
                          placeholder='Optional message or partial price update, e.g. "Resending revised quotation for line 12 at ₹39/pc."'
                          style={{ ...inputStyle, fontFamily: "inherit" }}
                        />
                        <input type="file" onChange={(e) => setModifyFile(e.target.files?.[0] || null)} style={{ fontSize: 12 }} />
                      </div>

                      {aiCheckResult && (
                        <div
                          style={{
                            border: `1px solid ${aiCheckResult.ai_status === "succeeded" ? "#bdbbff" : "#f59e0b"}`,
                            background: aiCheckResult.ai_status === "succeeded" ? "#f5f4ff" : "#fff6e0",
                            borderRadius: 4,
                            padding: 12,
                            display: "grid",
                            gap: 6,
                            fontSize: 12,
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
                            <span className="eyebrow" style={{ color: "#2e2689" }}>
                              AI Check Verdict · {aiCheckResult.ai_status.toUpperCase()} {aiCheckResult.model_id ? `(${aiCheckResult.model_id})` : ""}
                            </span>
                            {aiCheckResult.ai_classification && (
                              <span className="status-pill derived">
                                {aiCheckResult.ai_classification.intent.replace(/_/g, " ")}
                              </span>
                            )}
                          </div>
                          {aiCheckResult.ai_classification && (
                            <>
                              <div><strong>{aiCheckResult.ai_classification.summary}</strong></div>
                              <div className="mono" style={{ fontSize: 11 }}>
                                Recommended Action: <strong>{aiCheckResult.ai_classification.recommended_action}</strong> · Same Seller / Same RFx:{" "}
                                <strong>{aiCheckResult.ai_classification.is_same_seller_same_rfx ? "Yes" : "No"}</strong>
                              </div>
                              {aiCheckResult.ai_classification.risk_flags.length > 0 && (
                                <div style={{ color: "#9a3412" }}>
                                  <strong>Risk Flags:</strong> {aiCheckResult.ai_classification.risk_flags.join(" · ")}
                                </div>
                              )}
                              {aiCheckResult.ai_classification.evidence_notes.length > 0 && (
                                <div style={{ color: "var(--body-muted)" }}>
                                  <strong>Evidence:</strong> {aiCheckResult.ai_classification.evidence_notes.join(" · ")}
                                </div>
                              )}
                            </>
                          )}
                          {aiCheckResult.ai_error && (
                            <div style={{ color: "#991b1b" }}>AI error: {aiCheckResult.ai_error}</div>
                          )}
                          <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", borderTop: "1px solid var(--hairline)", paddingTop: 6 }}>
                            Changed fields: {aiCheckResult.deterministic_checks.changed_fields.join(", ") || "none"} · Accepted quote exists:{" "}
                            {aiCheckResult.deterministic_checks.has_existing_accepted_quote ? "Yes (preserved)" : "No"} · Exact SHA-256 duplicate:{" "}
                            {aiCheckResult.deterministic_checks.exact_sha256_match ? `Yes (v${aiCheckResult.deterministic_checks.exact_sha256_match.version_num})` : "No"} · Injection flags:{" "}
                            {aiCheckResult.deterministic_checks.injection_flags.length}
                          </div>
                          {aiCheckResult.deterministic_checks.injection_flags.length > 0 && (
                            <div style={{ color: "#991b1b", fontSize: 11.5 }}>
                              <strong>Prompt-injection alert:</strong> suspicious instructions detected and ignored as passive untrusted data.
                            </div>
                          )}
                        </div>
                      )}

                      <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, flexWrap: "wrap" }}>
                        <button type="button" className="btn-outline" disabled={aiChecking} onClick={() => void handleRunAiCheck()}>
                          <Sparkles size={12} /> {aiChecking ? "Running AI Check…" : "Run AI Check"}
                        </button>
                        <button
                          type="button"
                          className="btn-primary"
                          disabled={!canOpenSellerConfirm}
                          onClick={() => {
                            setSellerKey(makeKey());
                            setSellerConfirmOpen(true);
                          }}
                        >
                          <UserCog size={12} /> Confirm &amp; Apply Changes
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16 }}>
              <div className="section-card" style={{ display: "grid", gap: 10 }}>
                <div className="eyebrow" style={{ color: "#9a3412" }}>Sudo Trigger (Real Backend Processing)</div>
                <select value={actionType} onChange={(e) => setActionType(e.target.value)} style={inputStyle}>
                  <option value="full_reprocess">Full Reprocess (Recalc + TCO + Issue Sync + Award Refresh)</option>
                  <option value="recalc_and_sync_issues">Recalculate Normalized Grid &amp; Sync Issues</option>
                  <option value="recompute_tco">Recompute TCO (Tolls, Credit, Lead Time &amp; Flip Thresholds)</option>
                  <option value="resolve_relative_rules">Resolve Relative Pricing Rules (Collisions &amp; Missing Anchors)</option>
                  <option value="reset_default_questionnaire">Reset Questionnaire to 10 Org-Default Questions</option>
                  <option value="refresh_award_memo">Refresh Award Scenarios &amp; Memo</option>
                </select>
                <input
                  type="text"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Operator note (recorded in audit log)"
                  style={inputStyle}
                />
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    className="btn-primary"
                    onClick={() => {
                      setTriggerKey(makeKey());
                      setConfirmOpen(true);
                    }}
                  >
                    <Play size={12} /> Trigger Operation on {selected.display_ref}
                  </button>
                  <a
                    className="btn-outline"
                    href={`/api/rfx/${selected.id}/template.xlsx`}
                    style={{ textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 5 }}
                  >
                    Download Vendor Excel Template (.xlsx)
                  </a>
                </div>
              </div>

              <form className="section-card" onSubmit={(e) => void handleIngestResponse(e)} style={{ display: "grid", gap: 10 }}>
                <div className="eyebrow" style={{ color: "#2e2689" }}>Ingest Seller Response / Revision (Non-Destructive)</div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 160px", gap: 8 }}>
                  <select value={vendorId} onChange={(e) => setVendorId(e.target.value)} style={inputStyle}>
                    {vendors.map((v) => (
                      <option key={v.id} value={v.id}>
                        Vendor {v.vendor_code} — {v.name}
                      </option>
                    ))}
                  </select>
                  <select value={docKind} onChange={(e) => setDocKind(e.target.value)} style={inputStyle}>
                    <option value="quote">Quotation</option>
                    <option value="certificate">Certificate</option>
                    <option value="test_report">Test Report</option>
                    <option value="questionnaire">Questionnaire</option>
                  </select>
                </div>
                <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} style={inputStyle} />
                <textarea
                  rows={2}
                  value={bodyText}
                  onChange={(e) => setBodyText(e.target.value)}
                  placeholder='Optional partial update text, e.g. "The price for line 12 is revised from ₹42 to ₹39 per piece."'
                  style={{ ...inputStyle, fontFamily: "inherit" }}
                />
                <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} style={{ fontSize: 12 }} />
                <button className="btn-primary" type="submit" disabled={ingesting}>
                  <Upload size={12} /> {ingesting ? "Ingesting…" : "Ingest Seller Submission"}
                </button>
              </form>
            </div>
          </>
        )}

        {lastError && (
          <div className="section-card" style={{ background: "#fee2e2", color: "#991b1b", fontSize: 12.5 }}>
            <strong>Error:</strong> {lastError}
          </div>
        )}

        {lastResult && (
          <div className="section-card">
            <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 6 }}>Latest Execution Output</div>
            <pre className="mono" style={{ fontSize: 11, maxHeight: 260, overflow: "auto", margin: 0, background: "#f8fafc", padding: 10, borderRadius: 4 }}>{lastResult}</pre>
          </div>
        )}

        <div className="section-card" style={{ overflowX: "auto" }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Persisted Execution History ({executions.length})</div>
          <table className="comp-grid" style={{ fontSize: 12 }}>
            <thead>
              <tr>
                <th>Time (UTC)</th>
                <th>Action</th>
                <th>Status</th>
                <th>Idempotency Key</th>
                <th>Error</th>
              </tr>
            </thead>
            <tbody>
              {executions.length === 0 && (
                <tr><td colSpan={5} style={{ color: "var(--body-muted)" }}>No /sudo executions recorded yet for this RFx.</td></tr>
              )}
              {executions.map((ex) => (
                <tr key={ex.id}>
                  <td className="mono">{ex.started_at.slice(0, 19).replace("T", " ")}</td>
                  <td className="mono">{ex.action_type}</td>
                  <td>
                    <span className="status-pill" style={{ background: ex.status === "succeeded" ? "#e4fbf7" : "#fee2e2", color: ex.status === "succeeded" ? "#065f46" : "#991b1b" }}>
                      {ex.status}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: 10.5 }}>{ex.idempotency_key || "—"}</td>
                  <td style={{ color: "#991b1b" }}>{ex.error_message || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </main>

      {confirmOpen && selected && (
        <div className="drawer-scrim" onClick={() => !busy && setConfirmOpen(false)}>
          <div className="section-card" style={{ width: 440, maxWidth: "92vw", margin: "auto", background: "#fff", boxShadow: "var(--shadow-float)" }} onClick={(e) => e.stopPropagation()}>
            <div className="eyebrow" style={{ color: "#9a3412" }}>Confirm /sudo Execution</div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 17, fontWeight: 500 }}>
              Run {actionType} on {selected.display_ref}?
            </h3>
            <p style={{ fontSize: 12.5, color: "var(--body-muted)", margin: "0 0 12px" }}>
              This runs strictly on <strong>{selected.display_ref} — {selected.title}</strong> and persists execution results &amp; audit trail in PostgreSQL.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button className="btn-outline" disabled={busy} onClick={() => setConfirmOpen(false)}>Cancel</button>
              <button className="btn-primary" disabled={busy} onClick={() => void handleConfirmTrigger()}>
                {busy ? <InlineSpinner size={12} /> : null}
                {busy ? "Running…" : "Confirm Execute"}
              </button>
            </div>
          </div>
        </div>
      )}

      {sellerConfirmOpen && selected && (
        <div className="drawer-scrim" onClick={() => !sellerBusy && setSellerConfirmOpen(false)}>
          <div className="section-card" style={{ width: 470, maxWidth: "92vw", margin: "auto", background: "#fff", boxShadow: "var(--shadow-float)" }} onClick={(e) => e.stopPropagation()}>
            <div className="eyebrow" style={{ color: "#065f46" }}>
              Confirm {sellerMode === "create" ? "Create & Link Seller" : sellerMode === "link" ? "Link Existing Seller" : "Seller Modification"}
            </div>
            <h3 style={{ margin: "6px 0 8px", fontSize: 17, fontWeight: 500 }}>
              {sellerMode === "create"
                ? `Create Vendor ${createForm.vendor_code} on ${selected.display_ref}?`
                : sellerMode === "link"
                  ? `Link Vendor ${linkVendor?.vendor_code} to ${selected.display_ref}?`
                  : `Update Vendor ${modifyVendor?.vendor_code} on ${selected.display_ref}?`}
            </h3>
            <p style={{ fontSize: 12.5, color: "var(--body-muted)", margin: "0 0 12px" }}>
              {sellerMode === "modify" && (modifyFile || modifyBodyText.trim())
                ? "Profile updates will be audit-logged AND the attached quote/message will run through the full extraction & revision pipeline as a NEW quote version (existing accepted quotes remain untouched)."
                : "This operation is idempotent, RFx-isolated, and recorded immutably in sudo_execution_logs and audit_events."}
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button className="btn-outline" disabled={sellerBusy} onClick={() => setSellerConfirmOpen(false)}>Cancel</button>
              <button className="btn-primary" disabled={sellerBusy} onClick={() => void handleConfirmSellerAction()}>
                {sellerBusy ? "Applying…" : "Confirm & Persist"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Backend-confirmed toast stack */}
      <div style={{ position: "fixed", right: 20, bottom: 20, display: "grid", gap: 8, zIndex: 100 }}>
        {toasts.map((t) => (
          <div
            key={t.id}
            style={{
              minWidth: 280,
              maxWidth: 420,
              padding: "10px 14px",
              borderRadius: 4,
              background: t.kind === "success" ? "#010120" : t.kind === "warning" ? "#fff6e0" : "#fee2e2",
              color: t.kind === "success" ? "#c8f6f9" : t.kind === "warning" ? "#9a3412" : "#991b1b",
              border: `1px solid ${t.kind === "success" ? "#313641" : t.kind === "warning" ? "#f59e0b" : "#ef4444"}`,
              boxShadow: "var(--shadow-float)",
              fontSize: 12.5,
              display: "flex",
              gap: 8,
              alignItems: "center",
            }}
          >
            {t.kind === "success" ? <CheckCircle2 size={14} /> : <ShieldAlert size={14} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
