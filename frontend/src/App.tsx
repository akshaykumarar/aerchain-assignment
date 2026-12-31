import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Lock, AlertCircle, CheckCircle2, ChevronDown, ChevronUp, FileText, PanelRightClose, PanelRightOpen, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { fetchCellEvidence, fetchComparison, fetchDeletedRfxList, fetchRfxList, triggerRecalc, type RfxSummary } from "./api/client";
import { AgentSidebar, type SidebarLogEntry } from "./components/AgentSidebar";
import { AwardMemoView } from "./components/AwardMemoView";
import { CommsView } from "./components/CommsView";
import { CurrencyConverterModal } from "./components/CurrencyConverterModal";
import { DocumentationPage } from "./components/DocumentationPage";
import { EvidenceDrawer } from "./components/EvidenceDrawer";
import { IssuesView } from "./components/IssuesView";
import { InlineSpinner, LoadingBanner, SkeletonGrid, SkeletonTable } from "./components/LoadingState";
import { OrgSettingsView } from "./components/OrgSettingsView";
import { QuestionnaireStageView } from "./components/QuestionnaireStageView";
import { QueueStatusBar } from "./components/QueueStatusBar";
import { RevisionReviewView } from "./components/RevisionReviewView";
import { RfxCopilotView } from "./components/RfxCopilotView";
import { RfxDashboard } from "./components/RfxDashboard";
import { ShareDataView } from "./components/ShareDataView";
import { StatusBadge } from "./components/StatusBadge";
import { SudoPage } from "./components/SudoPage";
import { TcoAssumptionsPanel } from "./components/TcoAssumptionsPanel";
import { VendorsDirectoryView } from "./components/VendorsDirectoryView";
import type { CellEvidenceResponse, ComparisonData, ComparisonVendor } from "./types/comparison";

type PriceViewMode = "base" | "landed" | "quoted";
type WorkspaceStage = "setup" | "questionnaire" | "suppliers" | "compare" | "resolve" | "award";
type ResolveSubTab = "revisions" | "issues";
type RouteState =
  | { view: "dashboard" }
  | { view: "vendors" }
  | { view: "settings" }
  | { view: "archived" }
  | { view: "share" }
  | { view: "documentation" }
  | { view: "sudo" }
  | { view: "rfx"; rfxId: string };

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function parseRoute(pathname: string): RouteState {
  if (pathname === "/sudo" || pathname.startsWith("/sudo/")) {
    return { view: "sudo" };
  }
  if (pathname === "/documentation" || pathname.startsWith("/documentation/")) {
    return { view: "documentation" };
  }
  if (pathname === "/vendors" || pathname.startsWith("/vendors/")) {
    return { view: "vendors" };
  }
  if (pathname === "/share" || pathname.startsWith("/share/")) {
    return { view: "share" };
  }
  if (pathname === "/settings" || pathname.startsWith("/settings/")) {
    return { view: "settings" };
  }
  if (pathname === "/archived" || pathname.startsWith("/archived/") || pathname === "/deleted" || pathname.startsWith("/deleted/")) {
    return { view: "archived" };
  }
  const m = pathname.match(/^\/rfx\/([^/]+)/);
  if (m && UUID_RE.test(m[1])) {
    return { view: "rfx", rfxId: m[1] };
  }
  return { view: "dashboard" };
}

function formatInrCompact(val: string | null | undefined): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return val;
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  if (abs >= 10000000) return `${sign}₹${(abs / 10000000).toFixed(2)} Cr`;
  if (abs >= 100000) return `${sign}₹${(abs / 100000).toFixed(2)} L`;
  return `${sign}₹${abs.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatPc(val: string | null): string {
  if (!val) return "—";
  const n = Number(val);
  if (Number.isNaN(n)) return val;
  return `₹${n.toFixed(2)}`;
}

export function App() {
  const [route, setRoute] = useState<RouteState>(() => parseRoute(window.location.pathname));
  const [activeRfxList, setActiveRfxList] = useState<RfxSummary[]>([]);
  const [deletedRfxList, setDeletedRfxList] = useState<RfxSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  const [data, setData] = useState<ComparisonData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<PriceViewMode>("base");
  const [qualifiedOnly, setQualifiedOnly] = useState(false);
  const [showYoy, setShowYoy] = useState(false);
  const [expandQual, setExpandQual] = useState(false);
  const [recalcing, setRecalcing] = useState(false);
  const [selectedVendorDocs, setSelectedVendorDocs] = useState<ComparisonVendor | null>(null);

  const [activeTab, setActiveTab] = useState<WorkspaceStage>("compare");
  const [resolveSub, setResolveSub] = useState<ResolveSubTab>("issues");
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem("rfx_agent_sidebar_collapsed");
      if (saved === "true") return true;
      if (saved === "false") return false;
      return window.innerWidth < 1100;
    } catch {
      return false;
    }
  });
  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    try {
      const saved = Number(window.localStorage.getItem("rfx_agent_sidebar_width") || "420");
      return Number.isFinite(saved) ? Math.max(340, Math.min(640, saved)) : 420;
    } catch {
      return 420;
    }
  });
  const [sidebarRefresh, setSidebarRefresh] = useState(0);
  const [sidebarLogs, setSidebarLogs] = useState<SidebarLogEntry[]>([]);
  const pushSidebarLog = useCallback((entry: Omit<SidebarLogEntry, "id" | "created_at">) => {
    setSidebarLogs((prev) => [
      ...prev,
      { ...entry, id: `log-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, created_at: new Date().toISOString() },
    ].slice(-120));
  }, []);

  useEffect(() => {
    if (!toast) return;
    pushSidebarLog({
      title: toast.toLowerCase().includes("fail") || toast.toLowerCase().includes("error") ? "Error" : "Action Completed",
      detail: toast,
      status: toast.toLowerCase().includes("fail") || toast.toLowerCase().includes("error") ? "failure" : "success",
    });
  }, [toast, pushSidebarLog]);
  const [fxModalOpen, setFxModalOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerData, setDrawerData] = useState<CellEvidenceResponse | null>(null);
  const [drawerError, setDrawerError] = useState<string | null>(null);

  const navigate = useCallback((path: string) => {
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    setRoute(parseRoute(path));
    setDrawerOpen(false);
    setSelectedVendorDocs(null);
  }, []);

  useEffect(() => {
    const onPop = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    try {
      window.localStorage.setItem("rfx_agent_sidebar_collapsed", String(sidebarCollapsed));
    } catch { /* ignore */ }
  }, [sidebarCollapsed]);

  useEffect(() => {
    try {
      window.localStorage.setItem("rfx_agent_sidebar_width", String(sidebarWidth));
    } catch { /* ignore */ }
  }, [sidebarWidth]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setSidebarCollapsed((c) => !c);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(t);
  }, [toast]);

  const loadDashboardLists = useCallback(async (q?: string) => {
    setListLoading(true);
    setListError(null);
    try {
      const [active, deleted] = await Promise.all([fetchRfxList(q), fetchDeletedRfxList(q)]);
      setActiveRfxList(active);
      setDeletedRfxList(deleted);
    } catch (e) {
      setListError(e instanceof Error ? e.message : "Failed to load RFx dashboard");
    } finally {
      setListLoading(false);
    }
  }, []);

  const loadData = useCallback(async (rfxId?: string, autoSelectStage = false) => {
    const targetId = rfxId || (route.view === "rfx" ? route.rfxId : undefined);
    if (!targetId) return;
    setLoading(true);
    setError(null);
    try {
      const comp = await fetchComparison(targetId);
      setData(comp);
      if (autoSelectStage && comp.stage_status) {
        const s = comp.stage_status;
        if (s.compare_unlocked) setActiveTab("compare");
        else if (s.suppliers_unlocked) setActiveTab("suppliers");
        else if (s.setup_done) setActiveTab("questionnaire");
        else setActiveTab("setup");
      }
    } catch (e) {
      setData(null);
      setError(e instanceof Error ? e.message : "RFx not found or has been soft-deleted.");
    } finally {
      setLoading(false);
    }
  }, [route]);

  useEffect(() => {
    void loadDashboardLists(searchQuery);
  }, [loadDashboardLists, searchQuery]);

  useEffect(() => {
    if (route.view === "rfx") {
      void loadData(route.rfxId, true);
    } else {
      setData(null);
      setError(null);
      setLoading(false);
    }
  }, [route, loadData]);

  const visibleVendors = useMemo(() => {
    if (!data) return [];
    return qualifiedOnly ? data.vendors.filter((v) => v.qualification_status === "qualified") : data.vendors;
  }, [data, qualifiedOnly]);

  const kpis = useMemo(() => {
    if (!data) return null;
    const qualifiedCount = data.vendors.filter((v) => v.qualification_status === "qualified").length;
    const srv = data.kpis;
    const csc = srv?.cell_status_counts ?? {
      stated: 0,
      derived: 0,
      assumed: 0,
      ambiguous: 0,
      missing: 0,
      buyer_confirmed: 0,
      total: 0,
    };
    const totalLines = srv?.total_lines ?? data.lines.length;
    const mandatoryQCount = srv?.mandatory_questions_count ?? 0;
    const bestQualBase = srv?.best_qualified_split_base_inr ?? null;
    const bestQualLanded = srv?.best_qualified_split_landed_inr ?? null;
    const qualCovered = srv?.best_qualified_covered_lines ?? 0;
    const qualVendorCodes = srv?.best_qualified_vendor_codes ?? [];
    const bestAllBase = srv?.best_all_split_base_inr ?? null;
    const allCovered = srv?.best_all_covered_lines ?? 0;
    return {
      qualifiedCount,
      totalLines,
      mandatoryQCount,
      csc,
      bestQualBase,
      bestQualLanded,
      qualCovered,
      qualVendorCodes,
      bestAllBase,
      allCovered,
    };
  }, [data]);

  const openEvidence = async (lineId: string, vendorId: string) => {
    if (!data) return;
    setDrawerOpen(true);
    setDrawerLoading(true);
    setDrawerData(null);
    setDrawerError(null);
    try {
      const res = await fetchCellEvidence(data.rfx.id, lineId, vendorId);
      setDrawerData(res);
    } catch (e) {
      setDrawerError(e instanceof Error ? e.message : "Failed to load evidence");
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleRecalc = async () => {
    if (!data) return;
    setRecalcing(true);
    try {
      await triggerRecalc(data.rfx.id);
      await loadData(data.rfx.id);
    } finally {
      setRecalcing(false);
    }
  };

  const inWorkspace = route.view === "rfx";

  // Hidden /sudo internal page — completely isolated from normal buyer navigation.
  if (route.view === "sudo") {
    return <SudoPage />;
  }

  return (
    <div>
      <header className="topbar">
        <div className="topbar-inner">
          <button
            className="brand-mark"
            style={{ background: "transparent", border: "none", padding: 0, cursor: "pointer", color: "inherit" }}
            onClick={() => navigate("/")}
          >
            <span className="eyebrow" style={{ color: "#bdbbff" }}>RFQ</span>
            <span>Kill the Quote Spreadsheet</span>
          </button>

          {inWorkspace ? (
            <nav className="nav-tabs" aria-label="Sourcing lifecycle stages">
              <button className="nav-tab" onClick={() => navigate("/")} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <ArrowLeft size={12} /> RFx List
              </button>
              {(() => {
                const st = data?.stage_status;
                const qOk = Boolean(st?.questionnaire_unlocked);
                const postQOk = Boolean(st?.questionnaire_locked || st?.suppliers_unlocked);
                const issueBadge = (data?.pending_revisions_count || 0) + (data?.open_issues_count || 0);
                const newVendorBadge = data?.pending_vendor_approvals_count || 0;
                const items: { key: WorkspaceStage; label: string; ok: boolean; reason: string }[] = [
                  { key: "setup", label: "1. Setup", ok: true, reason: "" },
                  { key: "questionnaire", label: st?.questionnaire_locked ? "2. Questionnaire (Read-Only)" : "2. Questionnaire", ok: qOk, reason: "Complete & approve RFx Setup first." },
                  { key: "suppliers", label: `3. Suppliers${newVendorBadge > 0 ? ` (${newVendorBadge})` : ""}`, ok: postQOk, reason: "Lock the questionnaire via 'Suppliers & Invites' first." },
                  { key: "resolve", label: `4. Resolve${issueBadge > 0 ? ` (${issueBadge})` : ""}`, ok: postQOk, reason: "Lock the questionnaire first to open Resolve." },
                  { key: "compare", label: "5. Compare", ok: postQOk, reason: "Lock the questionnaire first to open Compare." },
                  { key: "award", label: "6. Award", ok: postQOk, reason: "Lock the questionnaire first to open Award." },
                ];
                return items.map((it) => (
                  <button
                    key={it.key}
                    className={`nav-tab ${activeTab === it.key ? "active" : ""}`}
                    disabled={!it.ok}
                    title={it.ok ? undefined : it.reason}
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      opacity: it.ok ? 1 : 0.45,
                      cursor: it.ok ? "pointer" : "not-allowed",
                    }}
                    onClick={() => {
                      if (it.ok) setActiveTab(it.key);
                    }}
                  >
                    {!it.ok && <Lock size={10} />}
                    {it.label}
                  </button>
                ));
              })()}
            </nav>
          ) : (
            <nav className="nav-tabs" aria-label="Dashboard navigation">
              <button className={`nav-tab ${route.view === "dashboard" ? "active" : ""}`} onClick={() => navigate("/")}>
                Active RFx ({activeRfxList.length})
              </button>
              <button className={`nav-tab ${route.view === "vendors" ? "active" : ""}`} onClick={() => navigate("/vendors")}>
                Vendors
              </button>
              <button className={`nav-tab ${route.view === "share" ? "active" : ""}`} onClick={() => navigate("/share")}>
                Share Data
              </button>
              <button className={`nav-tab ${route.view === "settings" ? "active" : ""}`} onClick={() => navigate("/settings")}>
                Org &amp; Offices
              </button>
              <button className={`nav-tab ${route.view === "archived" ? "active" : ""}`} onClick={() => navigate("/archived")}>
                Archived RFx ({deletedRfxList.length})
              </button>
            </nav>
          )}

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {inWorkspace && data && (
              <button
                type="button"
                className="badge-dark"
                onClick={() => setSidebarCollapsed((c) => !c)}
                title="Toggle RFx Agent Sidebar (⌘J / Ctrl+J)"
                style={{ cursor: "pointer", color: sidebarCollapsed ? "#ffffff" : "#c8f6f9" }}
              >
                {sidebarCollapsed ? <PanelRightOpen size={13} /> : <PanelRightClose size={13} />}
                Agent
              </button>
            )}
            <QueueStatusBar rfxId={route.view === "rfx" ? route.rfxId : null} />
            <span className="badge-dark" style={{ color: "#c8f6f9" }}>Simulated Email</span>
            <a
              href="/documentation"
              target="_blank"
              rel="noopener noreferrer"
              title="Documentation"
              aria-label="Documentation"
              className="badge-dark"
              style={{ padding: "5px 7px", color: "#ffffff", textDecoration: "none", display: "inline-flex", alignItems: "center", justifyContent: "center" }}
            >
              <FileText size={14} aria-hidden="true" />
            </a>
          </div>
        </div>
      </header>

      {!inWorkspace && (
        <section className="hero-band">
          <div className="hero-ribbon" aria-hidden="true" />
          <div className="hero-inner">
            <div className="eyebrow" style={{ color: "#c8f6f9" }}>
              {route.view === "archived"
                ? "Archive Console · Preserved Records"
                : route.view === "settings"
                  ? "Organization Settings · Multi-Plant Delivery Offices"
                  : route.view === "vendors"
                    ? "Organization-Wide Memory · Personas & Historical Quotes"
                    : route.view === "share"
                      ? "Data Sharing & Audit-Logged Exports"
                      : route.view === "documentation"
                        ? "Product & API Guide · Searchable Reference"
                        : "Procurement Event Dashboard"}
            </div>
            <h1 className="hero-title">
              {route.view === "archived"
                ? "Archived RFx Records"
                : route.view === "settings"
                  ? "Org Profile & Delivery Offices"
                  : route.view === "vendors"
                    ? "Vendor Directory & Feedback"
                    : route.view === "share"
                      ? "Share RFx Data"
                      : route.view === "documentation"
                        ? "Product Documentation"
                        : "Active RFx Events"}
            </h1>
            <p className="hero-sub">
              {route.view === "archived"
                ? "Review archived RFx events and restore them anytime with their original RFx ID, documents, and audit history."
                : route.view === "settings"
                  ? "Configure your legal company name, delivery offices/plants (Bangalore, Mysore, Mumbai, Chennai), and org-default questionnaire once."
                  : route.view === "vendors"
                    ? "Maintain org-wide vendor profiles, rough-to-clean buyer feedback notes, logistics terms, and longitudinal quote history across every RFx."
                    : route.view === "share"
                      ? "Export accepted RFx data packages in DOCX, PDF, XLSX, PNG, JPEG, or combined ZIP with original vendor attachments, or save a stubbed email share."
                      : route.view === "documentation"
                        ? "Complete step-by-step instructions for every workflow, seller onboarding & operations, and every backend API endpoint with copyable trigger examples."
                        : "Select any RFx to continue, or click New RFx to choose a delivery office and customize your questionnaire."}
            </p>
          </div>
        </section>
      )}

      <div className={inWorkspace && data ? "rfx-ide-shell" : undefined}>
      <div className={inWorkspace && data ? "rfx-ide-main" : undefined}>
      {inWorkspace && data && (
        <section className="hero-band">
          <div className="hero-ribbon" aria-hidden="true" />
          <div className="hero-inner">
            <div className="eyebrow" style={{ color: "#c8f6f9" }}>
              {data.rfx.display_ref} · {data.rfx.buyer_company}
            </div>
            <h1 className="hero-title">{data.rfx.title}</h1>
            <p className="hero-sub">
              Normalized to <strong>INR per piece (ex-GST)</strong> with freight basis shown. Click any cell to inspect verbatim source evidence, original document preview, and exact <code>Decimal</code> calculation steps.
            </p>
          </div>
        </section>
      )}

      <main className="container">
        {toast && (
          <div
            className="section-card"
            style={{
              marginBottom: 14,
              background: "#e4fbf7",
              borderColor: "#10b981",
              color: "#065f46",
              fontSize: 13,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span>{toast}</span>
            <button className="btn-outline" onClick={() => setToast(null)}>Dismiss</button>
          </div>
        )}

        {!inWorkspace && route.view === "documentation" && (
          <DocumentationPage />
        )}

        {!inWorkspace && route.view === "vendors" && (
          <VendorsDirectoryView onOpenRfx={(id) => { setActiveTab("compare"); navigate(`/rfx/${id}`); }} />
        )}

        {!inWorkspace && route.view === "settings" && (
          <OrgSettingsView />
        )}

        {!inWorkspace && route.view === "share" && (
          <ShareDataView onNotify={(msg) => setToast(msg)} />
        )}

        {!inWorkspace && route.view !== "share" && route.view !== "documentation" && route.view !== "vendors" && route.view !== "settings" && (
          <RfxDashboard
            mode={route.view === "archived" ? "archived" : "active"}
            activeItems={activeRfxList}
            archivedItems={deletedRfxList}
            loading={listLoading}
            error={listError}
            search={searchQuery}
            onSearchChange={setSearchQuery}
            onOpenRfx={(id) => {
              const found = activeRfxList.find((x) => x.id === id);
              // Smart landing: open Compare when quotes/lines exist, else Setup!
              setActiveTab(found && (found.vendor_count ?? 0) > 0 && (found.line_count ?? 0) > 0 ? "compare" : "setup");
              navigate(`/rfx/${id}`);
            }}
            onCreatedRfx={async (created) => {
              await loadDashboardLists(searchQuery);
              if ((created.line_count ?? 0) > 0) {
                const hasBench = "benchmark_document_version_id" in created && Boolean(created.benchmark_document_version_id);
                setToast(
                  `${created.display_ref} created with ${created.line_count} realistic SKUs${hasBench ? " (plus separate internal vendor-analysis reference)" : ""}. Approve Setup to proceed to Questionnaire.`
                );
              } else {
                setToast(`${created.display_ref} created. Complete & approve Setup to unlock Questionnaire.`);
              }
              setActiveTab("setup");
              navigate(`/rfx/${created.id}`);
            }}
            onSwitchMode={(m) => navigate(m === "archived" ? "/archived" : "/")}
            onChanged={async (msg) => {
              if (msg) setToast(msg);
              await loadDashboardLists(searchQuery);
            }}
          />
        )}

        {inWorkspace && loading && (
          <div style={{ display: "grid", gap: 14 }}>
            <LoadingBanner
              label="Loading Sourcing Event"
              detail="Fetching normalized comparison matrix, qualification gate & stage status from PostgreSQL…"
            />
            <SkeletonGrid count={4} minWidth={200} />
            <SkeletonTable rows={6} cols={5} />
          </div>
        )}
        {inWorkspace && error && (
          <div className="section-card" style={{ color: "#991b1b", display: "flex", flexDirection: "column", gap: 10 }}>
            <div>{error}</div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn-primary" onClick={() => navigate("/")}>Back to Active RFx</button>
              <button className="btn-outline" onClick={() => navigate("/archived")}>Open Archived RFx</button>
            </div>
          </div>
        )}

        {/* Stage 1: Setup */}
        {inWorkspace && data && activeTab === "setup" && (
          <RfxCopilotView
            rfxId={data.rfx.id}
            onApproved={async () => {
              await loadData(data.rfx.id);
              setToast(`${data.rfx.display_ref} setup approved. Proceed to Questionnaire.`);
              setActiveTab("questionnaire");
            }}
            onProceedToQuestionnaire={() => setActiveTab("questionnaire")}
          />
        )}

        {/* Stage 2: Questionnaire & Org Excel Template */}
        {inWorkspace && data && activeTab === "questionnaire" && (
          <QuestionnaireStageView
            rfxId={data.rfx.id}
            displayRef={data.rfx.display_ref}
            onContinueToSuppliers={async (msg) => {
              await loadData(data.rfx.id);
              if (msg) setToast(msg);
              setActiveTab("suppliers");
            }}
          />
        )}

        {/* Stage 3: Suppliers & Comms */}
        {inWorkspace && data && activeTab === "suppliers" && (
          <CommsView
            rfxId={data.rfx.id}
            vendors={data.all_invited_vendors || data.vendors}
            onUploaded={async () => {
              pushSidebarLog({ title: "Suppliers / Comms updated", detail: "Refreshed RFx state after vendor/upload action.", status: "success", link: { stage: "compare", sub_tab: null, label: "Open Compare →" } });
              await loadData(data.rfx.id);
              setSidebarRefresh((n) => n + 1);
            }}
          />
        )}

        {/* Stage 5: Resolve (Unified Revisions + Issues + Decision Log) */}
        {inWorkspace && data && activeTab === "resolve" && (
          <div style={{ display: "grid", gap: 14 }}>
            <div className="toggle-rail" style={{ justifySelf: "start" }}>
              <button className={`toggle-pill ${resolveSub === "issues" ? "active" : ""}`} onClick={() => setResolveSub("issues")}>
                Issues &amp; Decision Log ({data.open_issues_count ?? 0})
              </button>
              <button className={`toggle-pill ${resolveSub === "revisions" ? "active" : ""}`} onClick={() => setResolveSub("revisions")}>
                Pending Revisions ({data.pending_revisions_count ?? 0})
              </button>
            </div>
            {resolveSub === "revisions" ? (
              <RevisionReviewView
                rfxId={data.rfx.id}
                onMutated={async () => {
                  pushSidebarLog({ title: "Revision decision applied", detail: "Recalculated active quote comparison.", status: "success", link: { stage: "compare", sub_tab: null, label: "Open Compare →" } });
                  await loadData(data.rfx.id);
                  setSidebarRefresh((n) => n + 1);
                }}
              />
            ) : (
              <IssuesView
                rfxId={data.rfx.id}
                onMutated={async () => {
                  pushSidebarLog({ title: "Issue updated", detail: "Decision logged and comparison synced.", status: "success" });
                  await loadData(data.rfx.id);
                  setSidebarRefresh((n) => n + 1);
                }}
                onOpenSuppliers={() => setActiveTab("suppliers")}
              />
            )}
          </div>
        )}

        {/* Stage 6: Award (Full-width Award Memo; persistent Agent Sidebar sits docked on the right) */}
        {inWorkspace && data && activeTab === "award" && (
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 10 }}>Award Memo</div>
            <AwardMemoView
              rfxId={data.rfx.id}
              displayRef={data.rfx.display_ref}
              onAwarded={async () => {
                setToast(`${data.rfx.display_ref} award finalized and recorded in the immutable decision log.`);
                await loadData(data.rfx.id);
                setSidebarRefresh((n) => n + 1);
                await loadDashboardLists(searchQuery);
              }}
            />
          </div>
        )}

        {/* Stage 4: Compare & TCO */}
        {inWorkspace && data && kpis && activeTab === "compare" && (
          <>
            {!!data.pending_revisions_count && data.pending_revisions_count > 0 && (
              <div
                className="section-card"
                style={{
                  marginBottom: 14,
                  background: "#fff6e0",
                  borderColor: "#f59e0b",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: 10,
                }}
              >
                <div style={{ fontSize: 13, color: "#78350f" }}>
                  <strong>{data.pending_revisions_count} pending revised quotation(s)</strong> await buyer review. Active comparison prices remain unchanged until approved.
                </div>
                <button className="btn-primary" onClick={() => { setResolveSub("revisions"); setActiveTab("resolve"); }}>
                  Review Revised Quotation
                </button>
              </div>
            )}
            <TcoAssumptionsPanel rfxId={data.rfx.id} vendors={data.vendors} />

            <div className="kpi-grid">
              <div className="kpi-tile mint">
                <div className="eyebrow">
                  Best Qualified Split ({viewMode === "landed" ? "Landed" : "Base"})
                </div>
                <div className="kpi-value mono">
                  {kpis.qualCovered > 0
                    ? formatInrCompact(viewMode === "landed" ? kpis.bestQualLanded : kpis.bestQualBase)
                    : "—"}
                </div>
                <div className="kpi-meta">
                  {kpis.qualCovered > 0
                    ? `${kpis.qualCovered}/${kpis.totalLines} lines · ${kpis.qualVendorCodes.join(", ")}${viewMode === "landed" ? " · incl. known freight" : " · ex-freight where unquoted"}`
                    : kpis.allCovered > 0
                      ? `0 qualified priced · all-vendor ref: ${formatInrCompact(kpis.bestAllBase)} (${kpis.allCovered}/${kpis.totalLines} lines)`
                      : `0/${kpis.totalLines} lines priced yet`}
                </div>
              </div>
              <div className="kpi-tile">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Responded Vendors</div>
                <div className="kpi-value mono">{data.vendors.length} / {(data.all_invited_vendors || data.vendors).length}</div>
                <div className="kpi-meta">
                  {kpis.qualifiedCount} qualified · {(data.awaiting_vendors || []).length} awaiting response · {kpis.mandatoryQCount} mandatory Qs
                </div>
              </div>
              <div className="kpi-tile">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Cell Audit Breakdown</div>
                <div className="kpi-value mono">
                  {kpis.csc.total === 0 ? "—" : `${kpis.csc.derived} Derived`}
                </div>
                <div className="kpi-meta">
                  {kpis.csc.total === 0
                    ? "No extracted vendor cells yet"
                    : `${kpis.csc.stated} quoted · ${kpis.csc.buyer_confirmed} confirmed · ${kpis.csc.assumed} assumed · ${kpis.csc.ambiguous} ambiguous · ${kpis.csc.missing} missing`}
                </div>
              </div>
              <div className="kpi-tile">
                <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Open Issues</div>
                <div className="kpi-value mono">{data.open_issues_count}</div>
                <div className="kpi-meta">Includes FX, tax, spec &amp; extraction flags</div>
              </div>
            </div>

            {/* Awaiting Vendor Responses Widget */}
            {(data.awaiting_vendors?.length ?? 0) > 0 && (
              <div className="section-card" style={{ marginBottom: 14, background: "#f8fafc", display: "grid", gap: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <div className="eyebrow" style={{ color: "#92400e" }}>
                    Awaiting Response ({data.awaiting_vendors!.length} invited vendor{data.awaiting_vendors!.length === 1 ? "" : "s"} have not responded yet)
                  </div>
                  <button className="btn-outline" style={{ fontSize: 11.5, padding: "4px 9px" }} onClick={() => setActiveTab("suppliers")}>
                    Open Suppliers &amp; Upload
                  </button>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {data.awaiting_vendors!.map((av) => (
                    <div
                      key={av.id}
                      style={{
                        border: "1px solid #fcd34d",
                        background: "#fffdf5",
                        borderRadius: 4,
                        padding: "6px 10px",
                        fontSize: 12,
                        display: "flex",
                        alignItems: "center",
                        gap: 8,
                      }}
                    >
                      <span className="mono" style={{ fontSize: 10.5, fontWeight: 600, color: "#92400e" }}>{av.vendor_code}</span>
                      <span style={{ fontWeight: 500 }}>{av.name}</span>
                      {av.city && <span style={{ color: "var(--body-muted)", fontSize: 11 }}>· {av.city}</span>}
                      <span className="mono" style={{ fontSize: 9.5, background: "#fef3c7", color: "#92400e", padding: "1px 5px", borderRadius: 2 }}>
                        PENDING
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Responded Vendor Qualification & Certificates Strip */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span className="eyebrow" style={{ color: "var(--body-muted)" }}>
                Responded Vendors ({data.vendors.length}) — Qualification Gate &amp; Supporting Documents
              </span>
              {data.vendors.length > 0 && (
                <button className="btn-outline" onClick={() => setExpandQual((p) => !p)}>
                  {expandQual ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                  {expandQual ? "Hide questionnaire details" : "Show questionnaire details"}
                </button>
              )}
            </div>
            {data.vendors.length === 0 && (
              <div className="section-card" style={{ marginBottom: 14, color: "var(--body-muted)", fontSize: 13 }}>
                No vendors have submitted responses yet. Comparison columns and qualification cards appear only after a supplier responds (or when a new vendor response is approved in <strong>3. Suppliers</strong>).
              </div>
            )}
            <div className="vendor-strip">
              {data.vendors.map((v) => {
                const isQual = v.qualification_status === "qualified";
                const isPending = v.qualification_status === "pending_review";
                const mandPassed = v.qualification_reasons.mandatory_passed;
                const mandTotal = v.qualification_reasons.mandatory_total ?? kpis.mandatoryQCount;
                return (
                  <div key={v.id} className={`vendor-card ${isQual || isPending ? "" : "disqualified"}`}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 6, flexWrap: "wrap" }}>
                      <div style={{ minWidth: 0, flex: "1 1 130px" }}>
                        <div className="eyebrow" style={{ color: "var(--body-muted)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>Vendor {v.vendor_code} · {v.city}</div>
                        <div style={{ fontWeight: 500, fontSize: 13.5, marginTop: 2, overflowWrap: "anywhere" }}>{v.name}</div>
                      </div>
                      <span
                        className={`qual-pill ${isQual ? "qualified" : isPending ? "" : "disqualified"}`}
                        style={{
                          flexShrink: 0,
                          ...(isPending ? { background: "#fff6e0", color: "#92400e", border: "1px solid #fcd34d" } : {}),
                        }}
                      >
                        {isQual ? <ShieldCheck size={10} /> : isPending ? <AlertCircle size={10} /> : <ShieldAlert size={10} />}
                        {isQual ? "Qualified" : isPending ? "Pending Review" : "Disqualified"}
                      </span>
                    </div>
                    <div className="mono" style={{ fontSize: 11, color: "var(--body-muted)" }}>
                      {v.priced_lines}/{kpis.totalLines} priced · {v.priced_lines > 0 ? `${formatInrCompact(v.total_base_spend_inr)} base` : "—"}
                    </div>
                    <div className="mono" style={{ fontSize: 10.5 }}>
                      Freight: <strong>{v.freight_basis === "included" ? "Included" : v.freight_basis === "extra_flat" ? `+₹${Number(v.freight_per_piece_inr).toFixed(2)}/pc` : "Extra (unknown)"}</strong>
                      {" · "}Tax: <strong>{v.tax_basis === "inclusive" ? "GST incl." : "Ex-GST"}</strong>
                    </div>
                    {v.conditional_discount && (
                      <div style={{ fontSize: 10.5, background: "#fff6e0", color: "#854d0e", padding: "3px 6px", borderRadius: 3 }}>
                        Cond. discount: {v.conditional_discount.pct}% if PO &gt; {v.conditional_discount.currency} {v.conditional_discount.threshold_amount}
                      </div>
                    )}
                    {v.qualification_reasons.failures?.map((f, i) => (
                      <div key={i} style={{ fontSize: 10.5, color: "#991b1b", display: "flex", gap: 4 }}>
                        <AlertCircle size={12} style={{ flexShrink: 0, marginTop: 1 }} />
                        <span>{f}</span>
                      </div>
                    ))}
                    {v.qualification_reasons.warnings?.map((w, i) => (
                      <div key={i} style={{ fontSize: 10.5, color: "#854d0e" }}>⚠ {w}</div>
                    ))}
                    {isQual && !v.qualification_reasons.warnings?.length && (
                      <div style={{ fontSize: 10.5, color: "#065f46", display: "flex", gap: 4 }}>
                        <CheckCircle2 size={12} />{" "}
                        {mandPassed !== undefined
                          ? `${mandPassed}/${mandTotal} mandatory & proofs verified`
                          : `${mandTotal} mandatory & proofs verified`}
                      </div>
                    )}
                    <button className="btn-outline" style={{ marginTop: "auto", justifyContent: "center" }} onClick={() => setSelectedVendorDocs(v)}>
                      <FileText size={11} /> Docs ({v.documents.length}) &amp; Qs ({v.questionnaire.length})
                    </button>
                  </div>
                );
              })}
            </div>

            {expandQual && (() => {
              const allQNums = Array.from(
                new Set(data.vendors.flatMap((v) => v.questionnaire.map((q) => q.q_num)))
              ).sort((a, b) => a - b);
              return (
              <div className="section-card" style={{ marginBottom: 16, overflowX: "auto" }}>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 10 }}>
                  {allQNums.length}-Question Quality &amp; Compliance Matrix
                </div>
                {allQNums.length === 0 ? (
                  <div style={{ fontSize: 12.5, color: "var(--body-muted)" }}>No vendor questionnaire responses recorded yet.</div>
                ) : (
                <table className="comp-grid" style={{ fontSize: 12 }}>
                  <thead>
                    <tr>
                      <th style={{ minWidth: 260 }}>Question</th>
                      {data.vendors.map((v) => (
                        <th key={v.id}>Vendor {v.vendor_code}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {allQNums.map((qn) => {
                      const qDef = data.vendors.map((v) => v.questionnaire.find((x) => x.q_num === qn)).find(Boolean);
                      return (
                        <tr key={qn}>
                          <td>
                            <span className="mono" style={{ fontWeight: 500 }}>Q{qn}</span>{" "}
                            {qDef?.is_mandatory && <span className="status-pill missing" style={{ marginRight: 4 }}>Mandatory</span>}
                            {qDef?.question_text}
                          </td>
                          {data.vendors.map((v) => {
                            const ans = v.questionnaire.find((x) => x.q_num === qn);
                            return (
                              <td key={v.id}>
                                <div style={{ fontSize: 11.5 }}>{ans?.raw_answer || "— blank —"}</div>
                                {ans && ans.proof_status !== "not_required" && (
                                  <span
                                    className="mono"
                                    style={{
                                      display: "inline-block",
                                      marginTop: 4,
                                      fontSize: 9.5,
                                      padding: "1px 5px",
                                      borderRadius: 3,
                                      background: ans.proof_status === "verified" ? "#e4fbf7" : "#fee2e2",
                                      color: ans.proof_status === "verified" ? "#065f46" : "#991b1b",
                                    }}
                                  >
                                    {ans.proof_status}
                                  </span>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                )}
              </div>
              );
            })()}

            {/* Comparison Toolbar */}
            <div className="toolbar">
              <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
                <div className="toggle-rail" role="group" aria-label="Price display mode">
                  <button className={`toggle-pill ${viewMode === "base" ? "active" : ""}`} onClick={() => setViewMode("base")}>
                    INR/pc ex-tax
                  </button>
                  <button className={`toggle-pill ${viewMode === "landed" ? "active" : ""}`} onClick={() => setViewMode("landed")}>
                    Landed ex-tax
                  </button>
                  <button className={`toggle-pill ${viewMode === "quoted" ? "active" : ""}`} onClick={() => setViewMode("quoted")}>
                    Original Quoted
                  </button>
                </div>
                <button className="btn-outline" onClick={() => setQualifiedOnly((q) => !q)}>
                  {qualifiedOnly ? "Showing Qualified Only" : "Filter: Qualified Only"}
                </button>
                <button className="btn-outline" onClick={() => setShowYoy((y) => !y)} title="Toggle optional internal historical reference data used for vendor analysis (not part of RFx)">
                  {showYoy ? "Hide Last-Year Ref (Analysis)" : "Show Last-Year Ref (Analysis)"}
                </button>
                <button className="btn-outline" onClick={() => setFxModalOpen(true)} title="Override org default USD/EUR rates for this RFx only">
                  RFx FX Override
                </button>
              </div>
              <button className="btn-primary" onClick={handleRecalc} disabled={recalcing}>
                {recalcing ? <InlineSpinner size={12} /> : <RefreshCw size={12} />} {recalcing ? "Recalculating…" : "Recalculate"}
              </button>
            </div>

            {/* 30 x 5 Comparison Matrix */}
            <div className="grid-shell">
              <table className="comp-grid">
                <thead>
                  <tr>
                    <th className="sticky-col">Line / Specification</th>
                    <th style={{ minWidth: 96 }}>Annual Qty</th>
                    {showYoy && <th style={{ minWidth: 112 }} title="Internal historical reference for vendor analysis — not part of the RFx">LY Ref (Analysis)</th>}
                    {visibleVendors.map((v) => (
                      <th key={v.id} style={{ minWidth: 158 }}>
                        Vendor {v.vendor_code} · {v.city}
                        <div style={{ fontSize: 9.5, fontWeight: 400, marginTop: 2, color: v.qualification_status === "qualified" ? "#065f46" : v.qualification_status === "pending_review" ? "#92400e" : "#991b1b" }}>
                          {v.qualification_status.replace("_", " ").toUpperCase()}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.lines.map((line) => (
                    <tr key={line.id}>
                      <td className="sticky-col">
                        <div style={{ display: "flex", gap: 6, alignItems: "baseline" }}>
                          <span className="mono" style={{ fontWeight: 500, fontSize: 11 }}>#{line.line_number}</span>
                          <span style={{ fontWeight: 500 }}>{line.description}</span>
                        </div>
                        <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)", marginTop: 2 }}>
                          {line.ply ? `${line.ply}P ${line.flute_type} · ${line.size_label}${line.gsm_label ? ` · ${line.gsm_label}` : ""}` : `${line.size_label} · ${line.uom || "unit"}`}
                          {line.is_die_cut ? " · Die-cut" : ""}
                        </div>
                        <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                          {!line.ply
                            ? `UOM: ${line.uom || "unit"}`
                            : `Wt: ${line.nominal_weight_kg ? `${Number(line.nominal_weight_kg).toFixed(3)} kg (stated)` : "RSC derived"}`}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {Number(line.annual_qty).toLocaleString("en-IN")} {line.uom && line.uom !== "piece" ? line.uom : ""}
                      </td>
                      {showYoy && (
                        <td className="mono" style={{ fontSize: 12 }}>
                          {line.last_year_benchmark_inr ? (
                            formatPc(line.last_year_benchmark_inr)
                          ) : (
                            <span style={{ color: "var(--body-muted)", fontSize: 10.5 }}>New SKU</span>
                          )}
                        </td>
                      )}
                      {visibleVendors.map((v) => {
                        const c = line.cells[v.vendor_code];
                        if (!c) {
                          return <td key={v.id}><StatusBadge status="missing" /></td>;
                        }
                        const isBestQual =
                          v.qualification_status === "qualified" &&
                          c.status !== "missing" &&
                          c.status !== "ambiguous" &&
                          (viewMode === "landed"
                            ? c.landed_ex_tax_inr !== null &&
                              line.lowest_qualified_landed_inr !== null &&
                              Number(c.landed_ex_tax_inr) === Number(line.lowest_qualified_landed_inr)
                            : c.base_unit_inr !== null &&
                              line.lowest_qualified_inr !== null &&
                              Number(c.base_unit_inr) === Number(line.lowest_qualified_inr));
                        return (
                          <td key={v.id}>
                            <button
                              className={`cell-btn ${isBestQual ? "best-qualified" : ""}`}
                              onClick={() => void openEvidence(line.id, v.id)}
                            >
                              <div className="cell-price">
                                {viewMode === "base" && formatPc(c.base_unit_inr)}
                                {viewMode === "landed" && (c.landed_ex_tax_inr ? formatPc(c.landed_ex_tax_inr) : c.base_unit_inr ? "Freight ?" : "—")}
                                {viewMode === "quoted" && (c.raw_price_str || "—")}
                              </div>
                              <div className="cell-sub">
                                {viewMode === "quoted"
                                  ? `${c.raw_currency || ""} ${c.raw_unit_basis || ""}`.trim()
                                  : c.raw_price_str
                                    ? `${c.raw_price_str} (${c.raw_unit_basis?.replace("per_", "/") || "?"})`
                                    : c.freight_basis === "extra_unknown" ? "Freight extra" : "Not quoted"}
                              </div>
                              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
                                <StatusBadge status={c.status} />
                                {isBestQual && (
                                  <span className="mono" style={{ fontSize: 9, color: "#065f46", fontWeight: 500 }}>LOW Q</span>
                                )}
                              </div>
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {data.unmatched_rows.length > 0 && (
              <div className="section-card" style={{ marginTop: 16 }}>
                <div className="eyebrow" style={{ color: "#9a3412" }}>Unmatched Vendor Rows ({data.unmatched_rows.length})</div>
                {data.unmatched_rows.map((u) => (
                  <div key={u.id} className="mono" style={{ fontSize: 11.5, marginTop: 6 }}>
                    Vendor {u.vendor_code} ({u.original_filename}): {u.raw_item_text} — {u.raw_price_str} ({u.match_reason})
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </main>

      <footer className="wordmark-footer">
        <div>
          <div className="eyebrow">Kill the Quote Spreadsheet · Prototype</div>
          <div style={{ fontSize: 12, marginTop: 4 }}>
            Email plumbing is simulated. AI extraction, verification, and calculations run on real PostgreSQL data.
          </div>
        </div>
      </footer>
      </div>

      {/* Antigravity-IDE-style docked collapsible Agent Sidebar (ONLY inside an RFx) */}
      {inWorkspace && data && (
        <AgentSidebar
          rfxId={data.rfx.id}
          displayRef={data.rfx.display_ref}
          activeStage={activeTab}
          vendors={data.all_invited_vendors || data.vendors}
          collapsed={sidebarCollapsed}
          width={sidebarWidth}
          refreshSignal={sidebarRefresh}
          externalLogs={sidebarLogs}
          onPushLog={pushSidebarLog}
          onClearLogs={() => setSidebarLogs([])}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
          onResizeWidth={setSidebarWidth}
          onNavigateStage={(st, subTab) => {
            setActiveTab(st);
            if (st === "resolve" && (subTab === "issues" || subTab === "revisions")) {
              setResolveSub(subTab);
            }
          }}
          onMutated={async () => {
            await loadData(data.rfx.id);
            setSidebarRefresh((n) => n + 1);
          }}
        />
      )}
      </div>

      {drawerOpen && (
        <EvidenceDrawer
          loading={drawerLoading}
          data={drawerData}
          error={drawerError}
          onClose={() => setDrawerOpen(false)}
        />
      )}

      {fxModalOpen && data && (
        <CurrencyConverterModal
          rfxId={data.rfx.id}
          displayRef={data.rfx.display_ref}
          onClose={() => setFxModalOpen(false)}
          onSaved={async (msg) => {
            setToast(msg);
            await loadData(data.rfx.id);
          }}
        />
      )}

      {selectedVendorDocs && (
        <div className="drawer-scrim" onClick={() => setSelectedVendorDocs(null)}>
          <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <div className="eyebrow" style={{ color: "#bdbbff" }}>Vendor Packet</div>
                <h2 style={{ margin: "6px 0 0", fontSize: 18, fontWeight: 500 }}>{selectedVendorDocs.name}</h2>
              </div>
              <button className="btn-ghost-dark" onClick={() => setSelectedVendorDocs(null)}>Close</button>
            </div>
            <div className="drawer-body">
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Stored Documents (PostgreSQL BYTEA)</div>
                {selectedVendorDocs.documents.map((d) => (
                  <div key={d.version_id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "8px 0", borderBottom: "1px solid var(--hairline)" }}>
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 500 }}>{d.original_filename}</div>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)" }}>
                        {d.doc_kind}{d.cert_type ? ` · ${d.cert_type}` : ""} · v{d.version_num}
                        {d.cert_valid_until ? ` · valid until ${d.cert_valid_until}` : ""}
                      </div>
                    </div>
                    <a className="btn-outline" href={d.download_url} target="_blank" rel="noreferrer">Open</a>
                  </div>
                ))}
              </div>
              <div className="section-card">
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 8 }}>Extracted Commercial Header Terms</div>
                {selectedVendorDocs.header_terms.map((ht, i) => (
                  <div key={i} style={{ padding: "6px 0", borderBottom: "1px solid var(--hairline)", fontSize: 12 }}>
                    <span className="eyebrow" style={{ color: "#2e2689", marginRight: 8 }}>{ht.term_type}</span>
                    {ht.raw_value}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
export default App;
