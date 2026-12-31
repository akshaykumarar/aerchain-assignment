import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowDown,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  ExternalLink,
  HelpCircle,
  ListChecks,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  RefreshCw,
  Send,
  Terminal,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { BulkDecisionModal, type DecisionKind } from "./BulkDecisionModal";
import { InlineSpinner, LoadingBanner } from "./LoadingState";
import { InteractivePromptCard, type InteractivePrompt } from "./InteractivePromptCard";

type FeedFilter = "chat" | "updates" | "actions" | "review";
interface ChatContextItem {
  kind: "action" | "checklist" | "review";
  id: string;
  title: string;
  subtitle: string;
  detail: string;
  promptPrefix: string;
  actionKey?: string;
  proposal?: ProposedAction;
}
type UploadPurpose = "quote" | "certificate" | "test_report" | "questionnaire" | "new_vendor" | "import_lines";
type StageKey = "setup" | "questionnaire" | "suppliers" | "resolve" | "compare" | "award";

export interface SidebarLogEntry {
  id: string;
  title: string;
  detail: string;
  status: "success" | "failure" | "info" | "warning";
  created_at: string;
  link?: { stage: StageKey; sub_tab?: "issues" | "revisions" | "approvals" | null; label: string };
}

interface AnalystTable {
  query_result_id: string;
  title: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

interface AnalystChart {
  query_result_id: string;
  chart_type: "bar" | "line";
  title: string;
  x_key: string;
  y_keys: string[];
  data: Record<string, unknown>[];
}

interface ProposedAction {
  proposal_id: string;
  action_kind: string;
  title: string;
  summary: string;
  target_id: string | null;
  action?: string | null;
  payload?: Record<string, unknown>;
  rationale: string;
}

interface UiDirective {
  kind: string;
  stage?: StageKey;
}

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at?: string;
  tool_calls?: { tool: string; args: Record<string, unknown> }[];
  charts?: AnalystChart[];
  tables?: AnalystTable[];
  basis?: {
    disqualified_vendors?: string[];
    open_blocker_material_issues?: number;
    is_provisional?: boolean;
    model_id?: string;
    needs_clarification?: boolean;
    follow_up_questions?: string[];
    proposed_actions?: ProposedAction[];
    interactive_prompts?: InteractivePrompt[];
    ui_directives?: UiDirective[];
  };
  needs_clarification?: boolean;
  follow_up_questions?: string[];
  proposed_actions?: ProposedAction[];
  interactive_prompts?: InteractivePrompt[];
  ui_directives?: UiDirective[];
  verified_numbers?: {
    total_checked?: number;
    verified_count?: number;
    unverified_numbers?: string[];
    all_verified?: boolean;
  };
}

interface ActivityEvent {
  id: string;
  kind: string;
  title: string;
  detail: string;
  actor: string;
  severity: "info" | "warning" | "blocker" | "success";
  created_at: string;
}

interface ChecklistItem {
  id: string;
  category: string;
  severity: "blocker" | "material" | "info" | "next_step" | "ready";
  title: string;
  detail: string;
  count: number;
  inr_at_stake: string | null;
  action_label: string;
  action_kind: "ask_agent" | "reingest" | "navigate";
  action_payload: Record<string, string>;
}

interface ReviewPointerOption {
  label: string;
  action: "bulk_decide" | "ask_agent";
  kind?: DecisionKind;
  issue_type?: string | null;
  prompt?: string;
}

interface ReviewPointer {
  id: string;
  severity: string;
  title: string;
  vendors: string[];
  inr_at_stake: string | null;
  ask_prompt: string;
  link: { stage: StageKey; sub_tab?: "issues" | "revisions" | "approvals" | null; label: string };
  bulk_kind?: DecisionKind;
  issue_type?: string | null;
  interactive_options?: ReviewPointerOption[];
}

interface ReviewSummary {
  total_open_issues: number;
  pending_revisions: number;
  pending_vendor_approvals: number;
  group_count: number;
  pointers: ReviewPointer[];
  summary_actions?: ReviewPointerOption[];
  review_links: { stage: StageKey; sub_tab?: "issues" | "revisions" | "approvals" | null; label: string }[];
}

interface ExplainModalData {
  badge: string;
  severity: "blocker" | "material" | "info" | "next_step" | "ready" | "action";
  title: string;
  whatItIs: string;
  whyItMatters: string;
  whatHappensNext: string[];
  inrAtStake?: string | null;
  vendors?: string[];
  payloadPreview?: Record<string, unknown>;
  samples?: { label: string; detail: string; amount?: string | null }[];
  loadingSamples?: boolean;
  primaryLabel?: string;
  onPrimary?: () => void;
  link?: { stage: StageKey; sub_tab?: "issues" | "revisions" | "approvals" | null; label: string };
}

const SLASH_COMMANDS: { cmd: string; desc: string; prompt: string }[] = [
  { cmd: "/review", desc: "Summarize review queue", prompt: "Summarize all review items (open issues, pending revisions, new-vendor approvals) as crisp grouped pointers with INR impact so I can approve or clarify with input." },
  { cmd: "/checklist", desc: "Review pending actions", prompt: "Walk me through the top pending actions on this RFx and what I should do first." },
  { cmd: "/compare", desc: "Compare vendor totals", prompt: "Compare total annual spend across all responded vendors, showing qualification status and missing lines." },
  { cmd: "/issues", desc: "Summarize open issues", prompt: "Summarize the top open blocker and material issues ranked by INR impact and propose next steps." },
  { cmd: "/revisions", desc: "Check revisions & emails", prompt: "List all quotation revisions, email-body conflicts, and unextracted uploads for this RFx." },
  { cmd: "/scorecard", desc: "Weighted vendor scorecard", prompt: "Run the weighted vendor scorecard and explain who ranks #1 and why." },
  { cmd: "/fx", desc: "Check / update FX rates", prompt: "Show current USD/EUR FX rates and ask what rate I would like to update them to." },
  { cmd: "/tco", desc: "TCO & flip thresholds", prompt: "Analyze TCO (tolls, credit, lead time) and ranking-stability flip thresholds." },
  { cmd: "/award", desc: "Evaluate final award", prompt: "Run the best qualified split scenario, highlight risks, and ask how I want to finalize the award." },
  { cmd: "/export", desc: "Download Excel template/exports", prompt: "Give me the standard Excel quote template link and share export options." },
];

const CHART_COLORS = ["#010120", "#fc4c02", "#ef2cc1", "#5b52d6", "#0d9488"];

function renderInline(line: string) {
  const tokens = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**")) return <strong key={i}>{tok.slice(2, -2)}</strong>;
    if (tok.startsWith("`") && tok.endsWith("`")) {
      return <code key={i} className="mono" style={{ background: "#f4f4f5", padding: "1px 4px", borderRadius: 3, fontSize: "0.88em" }}>{tok.slice(1, -1)}</code>;
    }
    return tok;
  });
}

function ProseBlock({ text }: { text: string }) {
  return (
    <div style={{ fontSize: 12.5, lineHeight: 1.5, display: "flex", flexDirection: "column", gap: 3 }}>
      {text.split("\n").map((raw, idx) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <div key={idx} style={{ height: 3 }} />;
        if (line.startsWith("### ")) return <h4 key={idx} style={{ margin: "5px 0 1px", fontSize: 13, fontWeight: 600 }}>{renderInline(line.slice(4))}</h4>;
        if (line.trimStart().startsWith("- ")) {
          return (
            <div key={idx} style={{ paddingLeft: 10, display: "flex", gap: 5 }}>
              <span>•</span>
              <span>{renderInline(line.trimStart().slice(2))}</span>
            </div>
          );
        }
        return <div key={idx}>{renderInline(line)}</div>;
      })}
    </div>
  );
}

function inferDocKind(filename: string): UploadPurpose {
  const low = filename.toLowerCase();
  if (low.includes("boq") || low.includes("spec") || low.includes("line_item") || low.includes("rfx_lines")) return "import_lines";
  if (low.includes("cert") || low.includes("iso") || low.includes("fsc") || low.includes("decl")) return "certificate";
  if (low.includes("nabl") || low.includes("ect") || low.includes("test")) return "test_report";
  if (low.includes("question")) return "questionnaire";
  return "quote";
}

function inferVendorId(filename: string, text: string, vendors: { id: string; vendor_code: string; name: string }[]): string {
  const hay = `${filename} ${text}`.toLowerCase();
  for (const v of vendors) {
    const firstWord = v.name.toLowerCase().split(/\s+/)[0];
    if (firstWord && firstWord.length >= 4 && hay.includes(firstWord)) return v.id;
    if (hay.includes(`vendor_${v.vendor_code.toLowerCase()}`)) return v.id;
  }
  return vendors[0]?.id || "";
}

export function AgentSidebar({
  rfxId,
  displayRef,
  activeStage,
  vendors,
  collapsed,
  width,
  refreshSignal,
  externalLogs,
  onPushLog,
  onClearLogs,
  onToggleCollapse,
  onResizeWidth,
  onNavigateStage,
  onMutated,
}: {
  rfxId: string;
  displayRef: string;
  activeStage: string;
  vendors: { id: string; vendor_code: string; name: string }[];
  collapsed: boolean;
  width: number;
  refreshSignal: number;
  externalLogs: SidebarLogEntry[];
  onPushLog: (entry: Omit<SidebarLogEntry, "id" | "created_at">) => void;
  onClearLogs: () => void;
  onToggleCollapse: () => void;
  onResizeWidth: (w: number) => void;
  onNavigateStage: (stage: StageKey, subTab?: "issues" | "revisions" | "approvals" | null) => void;
  onMutated: () => Promise<void>;
}) {
  const [filter, setFilter] = useState<FeedFilter>("chat");
  const [activeContext, setActiveContext] = useState<ChatContextItem | null>(null);
  const [checklist, setChecklist] = useState<{ total_pending: number; blocker_count: number; items: ChecklistItem[] }>({
    total_pending: 0,
    blocker_count: 0,
    items: [],
  });
  const [reviewSummary, setReviewSummary] = useState<ReviewSummary | null>(null);
  const [backendOfflineMsg, setBackendOfflineMsg] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [actionStates, setActionStates] = useState<
    Record<string, { state: "idle" | "running" | "done" | "dismissed" | "error"; note?: string; completedAt?: string }>
  >(() => {
    try {
      const raw = window.localStorage.getItem(`rfx_agent_action_states_${rfxId}`);
      if (!raw) return {};
      const parsed = JSON.parse(raw) as Record<string, { state: "done" | "dismissed"; note?: string; completedAt?: string }>;
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  });
  useEffect(() => {
    try {
      const persistable: Record<string, { state: "done" | "dismissed"; note?: string; completedAt?: string }> = {};
      for (const [k, v] of Object.entries(actionStates)) {
        if (v.state === "done" || v.state === "dismissed") persistable[k] = { state: v.state, note: v.note, completedAt: v.completedAt };
      }
      window.localStorage.setItem(`rfx_agent_action_states_${rfxId}`, JSON.stringify(persistable));
    } catch {
      // ignore storage quota errors
    }
  }, [actionStates, rfxId]);
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(`rfx_agent_action_states_${rfxId}`);
      setActionStates(raw ? JSON.parse(raw) : {});
    } catch {
      setActionStates({});
    }
  }, [rfxId]);
  const [promptAnswers, setPromptAnswers] = useState<Record<string, string>>({});
  const [unreadUpdates, setUnreadUpdates] = useState(0);
  const [isAtBottom, setIsAtBottom] = useState(true);

  // Composer attachment state
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [uploadPurpose, setUploadPurpose] = useState<UploadPurpose>("quote");
  const [uploadVendorId, setUploadVendorId] = useState<string>("");
  const [newVendorName, setNewVendorName] = useState<string>("");
  const [dragActive, setDragActive] = useState(false);
  const [importPreview, setImportPreview] = useState<{ filename: string; lines: Record<string, unknown>[] } | null>(null);
  const [explainData, setExplainData] = useState<ExplainModalData | null>(null);
  const [bulkModal, setBulkModal] = useState<{ open: boolean; kind: DecisionKind; issueType?: string | null }>({ open: false, kind: "issues" });
  const [feedbackOpen, setFeedbackOpen] = useState<Record<string, boolean>>({});
  const [feedbackDraft, setFeedbackDraft] = useState<Record<string, string>>({});
  const [highlightMsgId, setHighlightMsgId] = useState<string | null>(null);

  useEffect(() => {
    if (!explainData) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setExplainData(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [explainData]);

  const openChecklistExplain = async (item: ChecklistItem) => {
    const isBlocker = item.severity === "blocker";
    const whyMap: Record<string, string> = {
      setup: "Without approved setup and line items, vendors cannot receive a complete RFx specification or quote template.",
      questionnaire: "Locking the questionnaire makes criteria immutable (409 enforced), triggers stubbed Outbox invites, and opens supplier/compare/resolve/award stages.",
      vendor: "Unlisted vendor responses are isolated until GSTIN/email/name cross-checks are approved, preventing duplicate vendor records.",
      upload: "An unextracted quote contributes zero comparable prices — re-ingesting reads the stored immutable binary without hitting SHA-256 deduplication.",
      revision: "Revised quotes or email-body conflicts are held separately so accepted prices never shift silently without your explicit approval.",
      issue: "Open blocker and material issues affect qualification, comparability, and total spend — keeping awards marked PROVISIONAL until resolved or acknowledged.",
      award: "Once responses are ready, evaluating the weighted scorecard (Commercial + Technical + Historical) lets you finalize a defensible, audit-logged award.",
    };
    const stepsMap: Record<string, string[]> = {
      reingest: [
        "Reads the original file bytes from immutable PostgreSQL storage (document_blobs).",
        "Marks prior stale/failed extracted rows on this version as superseded (nothing hard-deleted).",
        "Runs full extraction → email-body reconciliation → deterministic recalculation & issue sync.",
      ],
      ask_agent: [
        "Sends a focused summary prompt to the RFx Agent.",
        "Groups affected records with INR impact and presents interactive options (always with custom input).",
        "Any state-changing decision requires your explicit confirmation and logs immutably.",
      ],
      navigate: [
        "Switches the left workspace to the exact tab so you can inspect raw source rows and evidence.",
      ],
    };
    const link: ExplainModalData["link"] =
      item.category === "revision"
        ? { stage: "resolve", sub_tab: "revisions", label: "Open Revisions →" }
        : item.category === "issue"
          ? { stage: "resolve", sub_tab: "issues", label: "Open Issues →" }
          : item.category === "vendor"
            ? { stage: "suppliers", sub_tab: "approvals", label: "Open Suppliers →" }
            : item.category === "award"
              ? { stage: "award", sub_tab: null, label: "Open Award Memo →" }
              : item.category === "setup"
                ? { stage: "setup", sub_tab: null, label: "Open Setup →" }
                : item.category === "questionnaire"
                  ? { stage: "questionnaire", sub_tab: null, label: "Open Questionnaire →" }
                  : undefined;

    const base: ExplainModalData = {
      badge: `Pending Action · ${item.category}`,
      severity: item.severity,
      title: item.title,
      whatItIs: item.detail,
      whyItMatters: whyMap[item.category] || (isBlocker ? "Blocks clean progression or final non-provisional award." : "Helps ensure accurate apples-to-apples comparison."),
      whatHappensNext: stepsMap[item.action_kind] || stepsMap.ask_agent,
      inrAtStake: item.inr_at_stake,
      loadingSamples: item.category === "issue" || item.category === "revision",
      primaryLabel: item.action_label,
      onPrimary: () => {
        setExplainData(null);
        void handleChecklistAction(item);
      },
      link,
    };
    setExplainData(base);

    if (item.category === "issue") {
      try {
        const sev = item.severity === "blocker" ? "blocker" : "material";
        const res = await fetch(`/api/rfx/${rfxId}/issues?status=open&severity=${sev}`);
        if (res.ok) {
          const data = await res.json();
          const samples = (data.issues || []).slice(0, 6).map((iss: { title: string; description: string; inr_impact: string | null }) => ({
            label: iss.title,
            detail: iss.description,
            amount: iss.inr_impact,
          }));
          setExplainData((prev) => (prev && prev.title === item.title ? { ...prev, samples, loadingSamples: false } : prev));
          return;
        }
      } catch { /* show base details */ }
      setExplainData((prev) => (prev ? { ...prev, loadingSamples: false } : prev));
    } else if (item.category === "revision") {
      try {
        const res = await fetch(`/api/rfx/${rfxId}/revisions?status=pending_review`);
        if (res.ok) {
          const revs = await res.json();
          const samples = (revs || []).slice(0, 6).map((r: { vendor_code: string; new_filename: string; revision_kind: string; total_comparable_impact_inr: string | null }) => ({
            label: `Vendor ${r.vendor_code} · ${r.new_filename || r.revision_kind}`,
            detail: `Kind: ${String(r.revision_kind).replace(/_/g, " ")}`,
            amount: r.total_comparable_impact_inr,
          }));
          setExplainData((prev) => (prev && prev.title === item.title ? { ...prev, samples, loadingSamples: false } : prev));
          return;
        }
      } catch { /* show base details */ }
      setExplainData((prev) => (prev ? { ...prev, loadingSamples: false } : prev));
    }
  };

  const openPointerExplain = async (pt: ReviewPointer) => {
    const issueType = pt.id.startsWith("grp:") ? pt.id.split(":")[1] : "";
    const sev = pt.severity === "blocker" ? "blocker" : pt.severity === "material" ? "material" : "info";
    setExplainData({
      badge: `Review Group · ${sev}`,
      severity: sev,
      title: pt.title,
      whatItIs: `Grouped summary of ${pt.title}${pt.vendors.length ? ` across vendor(s): ${pt.vendors.join(", ")}` : ""}.`,
      whyItMatters:
        sev === "blocker"
          ? "Blocker items directly affect vendor qualification, document trust, or pricing validity — they must be resolved or acknowledged before finalizing a non-provisional award."
          : "Material items drive spend uncertainty, missing coverage, or freight/FX exposure across the comparison matrix.",
      whatHappensNext: [
        "Click 'Approve in Chat' to review a concise breakdown and decide using interactive options (or type a custom decision).",
        "Click the review page link to inspect every individual row, verbatim evidence, and audit log on the left workspace.",
      ],
      inrAtStake: pt.inr_at_stake,
      vendors: pt.vendors,
      loadingSamples: Boolean(issueType && issueType !== "pending_revisions" && issueType !== "pending_vendors"),
      primaryLabel: "Approve in Chat",
      onPrimary: () => {
        setExplainData(null);
        void sendQuestion(pt.ask_prompt);
      },
      link: pt.link,
    });

    if (issueType && issueType !== "pending_revisions" && issueType !== "pending_vendors") {
      try {
        const res = await fetch(`/api/rfx/${rfxId}/issues?status=open`);
        if (res.ok) {
          const data = await res.json();
          const matching = (data.issues || []).filter((i: { issue_type: string }) => i.issue_type === issueType);
          const samples = matching.slice(0, 8).map((iss: { title: string; description: string; inr_impact: string | null }) => ({
            label: iss.title,
            detail: iss.description,
            amount: iss.inr_impact,
          }));
          setExplainData((prev) => (prev && prev.title === pt.title ? { ...prev, samples, loadingSamples: false } : prev));
          return;
        }
      } catch { /* ignore */ }
      setExplainData((prev) => (prev ? { ...prev, loadingSamples: false } : prev));
    }
  };

  const openProposalExplain = (key: string, p: ProposedAction) => {
    setExplainData({
      badge: `Proposed Action · ${p.action_kind.replace(/_/g, " ")}`,
      severity: "action",
      title: p.title,
      whatItIs: p.summary,
      whyItMatters: `Rationale recorded in the immutable decision/audit trail: "${p.rationale}". Nothing executes until you explicitly confirm.`,
      whatHappensNext: [
        `Executes backend skill '${p.action_kind}'${p.action ? ` (sub-action: ${p.action})` : ""} strictly within ${displayRef}.`,
        "Logs the decision and audit event immutably in PostgreSQL.",
        "Refreshes the active Comparison Grid, Pending Actions Checklist, and live Updates log.",
      ],
      payloadPreview: p.payload && Object.keys(p.payload).length > 0 ? p.payload : undefined,
      primaryLabel: "Confirm & Execute",
      onPrimary: () => {
        setExplainData(null);
        void executeProposal(key, p);
      },
    });
  };

  const fileRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  // Start live-only cursor at session open — NO past history dump in Updates!
  const lastActivityTsRef = useRef<string>(new Date().toISOString());
  const seenActivityIdsRef = useRef<Set<string>>(new Set());
  const stopPollRef = useRef(false);

  const pushFailureOnce = useCallback((msg: string, detail: string) => {
    setBackendOfflineMsg(msg);
    onPushLog({ title: msg, detail, status: "failure" });
  }, [onPushLog]);

  const loadChecklist = useCallback(async () => {
    try {
      const res = await fetch(`/api/rfx/${rfxId}/agent/checklist`);
      if (res.status === 404) {
        stopPollRef.current = true;
        pushFailureOnce(
          "Agent checklist endpoint missing (HTTP 404)",
          "Restart the FastAPI backend on :8000 so the new /agent/* routes load, then click Refresh."
        );
        return;
      }
      if (!res.ok) {
        onPushLog({
          title: `Checklist fetch failed (HTTP ${res.status})`,
          detail: await res.text(),
          status: "failure",
        });
        return;
      }
      setBackendOfflineMsg(null);
      setChecklist(await res.json());
    } catch (e) {
      onPushLog({
        title: "Checklist network error",
        detail: e instanceof Error ? e.message : "Could not reach backend",
        status: "failure",
      });
    }
  }, [rfxId, onPushLog, pushFailureOnce]);

  const loadReviewSummary = useCallback(async () => {
    try {
      const res = await fetch(`/api/rfx/${rfxId}/agent/review-summary`);
      if (res.ok) {
        setReviewSummary(await res.json());
      } else if (res.status !== 404) {
        onPushLog({
          title: `Review summary failed (HTTP ${res.status})`,
          detail: "Could not group open review items.",
          status: "failure",
        });
      }
    } catch {
      /* surfaced by checklist fetch */
    }
  }, [rfxId, onPushLog]);

  const pollLiveActivity = useCallback(async () => {
    if (stopPollRef.current) return;
    try {
      const qs = `?after=${encodeURIComponent(lastActivityTsRef.current)}&limit=25`;
      const res = await fetch(`/api/rfx/${rfxId}/agent/activity${qs}`);
      if (res.status === 404) {
        stopPollRef.current = true;
        pushFailureOnce(
          "Live updates endpoint missing (HTTP 404)",
          "Restart the FastAPI backend on :8000 to enable live event streaming, then click Refresh."
        );
        return;
      }
      if (!res.ok) {
        onPushLog({
          title: `Live activity error (HTTP ${res.status})`,
          detail: await res.text(),
          status: "failure",
        });
        return;
      }
      const incoming: ActivityEvent[] = await res.json();
      if (!incoming.length) return;
      const newestTs = incoming[0]?.created_at;
      if (newestTs && newestTs > lastActivityTsRef.current) {
        lastActivityTsRef.current = newestTs;
      }
      const fresh = incoming.filter((ev) => !seenActivityIdsRef.current.has(ev.id));
      fresh.forEach((ev) => seenActivityIdsRef.current.add(ev.id));
      if (fresh.length > 0) {
        for (const ev of fresh.reverse()) {
          onPushLog({
            title: ev.title,
            detail: ev.detail,
            status: ev.severity === "blocker" ? "failure" : ev.severity === "success" ? "success" : ev.severity === "warning" ? "warning" : "info",
            link:
              ev.kind === "revision"
                ? { stage: "resolve", sub_tab: "revisions", label: "Open Revisions →" }
                : ev.kind === "pending_vendor"
                  ? { stage: "suppliers", sub_tab: "approvals", label: "Open Approvals →" }
                  : ev.kind === "award"
                    ? { stage: "award", sub_tab: null, label: "Open Award →" }
                    : undefined,
          });
        }
        if (collapsed || filter === "chat") setUnreadUpdates((u) => u + fresh.length);
      }
    } catch (e) {
      onPushLog({
        title: "Live activity connection failed",
        detail: e instanceof Error ? e.message : "Backend unreachable",
        status: "failure",
      });
    }
  }, [rfxId, collapsed, filter, onPushLog, pushFailureOnce]);

  // Initial load on RFx switch (live-only cursor — zero past history flood!)
  useEffect(() => {
    let active = true;
    stopPollRef.current = false;
    seenActivityIdsRef.current = new Set();
    lastActivityTsRef.current = new Date().toISOString();
    setMessages([]);
    setSessionId(null);
    setActionStates({});
    setPromptAnswers({});
    setUnreadUpdates(0);
    setError(null);
    setBackendOfflineMsg(null);
    setLoading(true);
    (async () => {
      try {
        const sr = await fetch(`/api/rfx/${rfxId}/analyst/sessions`);
        const sessions = sr.ok ? await sr.json() : [];
        if (!active) return;
        if (sessions.length > 0) {
          setSessionId(sessions[0].id);
          const mr = await fetch(`/api/analyst/sessions/${sessions[0].id}/messages`);
          if (mr.ok) {
            const loaded: ChatMessage[] = await mr.json();
            if (active) setMessages(loaded);
          }
        } else {
          const cr = await fetch(`/api/rfx/${rfxId}/analyst/sessions`, { method: "POST" });
          if (cr.ok) {
            const created = await cr.json();
            if (active) setSessionId(created.id);
          }
        }
        await Promise.all([loadChecklist(), loadReviewSummary()]);
        if (active) {
          onPushLog({
            title: `Live session attached · ${displayRef}`,
            detail: "Tracking all new actions, updates, successes, and failures from now on.",
            status: "info",
          });
        }
      } catch (e) {
        if (active) {
          const msg = e instanceof Error ? e.message : "Failed to initialize Agent";
          setError(msg);
          onPushLog({ title: "Agent initialization failed", detail: msg, status: "failure" });
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [rfxId]);

  // Immediate refresh when parent workspace mutates data
  useEffect(() => {
    if (refreshSignal === 0) return;
    void loadChecklist();
    void loadReviewSummary();
    void pollLiveActivity();
  }, [refreshSignal, loadChecklist, loadReviewSummary, pollLiveActivity]);

  // Auto-refresh latest status whenever user opens Actions or Review tab
  useEffect(() => {
    if (filter === "actions" || filter === "review") {
      if (!stopPollRef.current) {
        void loadChecklist();
        void loadReviewSummary();
      }
    }
  }, [filter, loadChecklist, loadReviewSummary]);

  // Quiet 8s live refresh ONLY when visible & endpoints exist (stops automatically on 404!)
  useEffect(() => {
    const id = window.setInterval(() => {
      if (stopPollRef.current || document.visibilityState === "hidden") return;
      void pollLiveActivity();
      if (filter === "actions" || filter === "review") {
        void loadChecklist();
        void loadReviewSummary();
      }
    }, 8000);
    return () => window.clearInterval(id);
  }, [pollLiveActivity, filter, loadChecklist, loadReviewSummary]);

  useEffect(() => {
    if (!collapsed && filter !== "chat") setUnreadUpdates(0);
  }, [collapsed, filter]);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
    setIsAtBottom(true);
  }, []);

  useEffect(() => {
    if (isAtBottom && !loading) {
      requestAnimationFrame(() => scrollToBottom("auto"));
    }
  }, [messages.length, loading, isAtBottom, scrollToBottom]);

  const manualRefresh = () => {
    stopPollRef.current = false;
    setBackendOfflineMsg(null);
    onPushLog({ title: "Manual refresh triggered", detail: "Checking checklist, review summary & live events…", status: "info" });
    void loadChecklist();
    void loadReviewSummary();
    void pollLiveActivity();
  };

  // Drag-resize handler
  const startResize = (e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = width;
    const onMove = (ev: MouseEvent) => {
      const next = Math.max(340, Math.min(640, startW + (startX - ev.clientX)));
      onResizeWidth(next);
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const handleFilePicked = (f: File) => {
    setAttachedFile(f);
    setUploadPurpose(inferDocKind(f.name));
    setUploadVendorId(inferVendorId(f.name, input, vendors));
  };

  const submitFileUpload = async () => {
    if (!attachedFile || busy) return;
    setBusy(true);
    setError(null);
    const fname = attachedFile.name;
    try {
      if (uploadPurpose === "import_lines") {
        const fd = new FormData();
        fd.append("file", attachedFile);
        const res = await fetch(`/api/rfx/${rfxId}/lines/import-preview`, { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Preview failed (${res.status})`);
        setImportPreview({ filename: fname, lines: data.lines || [] });
        setAttachedFile(null);
        onPushLog({ title: "BOQ preview extracted", detail: `${data.line_count} candidate line(s) from ${fname}`, status: "success" });
        setMessages((prev) => [
          ...prev,
          { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: `Extracted **${data.line_count} candidate RFx line(s)** from \`${fname}\`. Review and click **Confirm Import** below.` },
        ]);
      } else if (uploadPurpose === "new_vendor") {
        if (!newVendorName.trim()) throw new Error("Enter the new vendor legal name before submitting.");
        const fd = new FormData();
        fd.append("vendor_name", newVendorName.trim());
        fd.append("body_text", input.trim());
        fd.append("doc_kind", "quote");
        fd.append("file", attachedFile);
        const res = await fetch(`/api/rfx/${rfxId}/pending-vendors/submit`, { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Submit failed (${res.status})`);
        setAttachedFile(null);
        setNewVendorName("");
        setInput("");
        onPushLog({
          title: `New vendor staged: ${data.vendor_name}`,
          detail: `${fname} · cross-check risk: ${data.cross_check?.risk_level || "clear"}`,
          status: "success",
          link: { stage: "suppliers", sub_tab: "approvals", label: "Open Approvals →" },
        });
        setMessages((prev) => [
          ...prev,
          { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: `Staged new vendor **${data.vendor_name}** with \`${fname}\` for buyer approval (risk: **${data.cross_check?.risk_level || "clear"}**).` },
        ]);
      } else {
        if (!uploadVendorId) throw new Error("Select a vendor (or switch purpose to 'New Vendor Quote').");
        const fd = new FormData();
        fd.append("vendor_id", uploadVendorId);
        fd.append("doc_kind", uploadPurpose);
        fd.append("subject", input.trim().slice(0, 80) || "Vendor Upload via Agent");
        fd.append("body_text", input.trim());
        fd.append("run_extraction", "true");
        fd.append("async_job", "true");
        fd.append("file", attachedFile);
        const res = await fetch(`/api/rfx/${rfxId}/emails/reply-upload`, { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Upload failed (${res.status})`);
        setAttachedFile(null);
        setInput("");
        const vObj = vendors.find((v) => v.id === uploadVendorId);
        const note = data.is_duplicate
          ? `Duplicate skipped (SHA-256 match) for \`${fname}\`.`
          : data.queued
            ? `Saved \`${fname}\` (v${data.version_num}) for **${vObj?.name || "vendor"}** and **queued extraction** on the 2-worker pool (**Queue #${data.queue_position ?? 1}**). Track live in the **W:Q** header panel.`
            : data.revision_status === "pending_review"
              ? `Ingested \`${fname}\` (v${data.version_num}) for **${vObj?.name || "vendor"}** → **${data.conflicts_detected}** conflict/supplement(s) queued for review.`
              : `Ingested \`${fname}\` (v${data.version_num}) for **${vObj?.name || "vendor"}** → status **${data.revision_status}**, comparison updated.`;
        onPushLog({
          title: data.is_duplicate ? `Duplicate skipped: ${fname}` : data.queued ? `Queued upload: ${fname}` : `Upload processed: ${fname}`,
          detail: data.queued ? `Queue #${data.queue_position ?? 1} · ${vObj?.name || "vendor"} · v${data.version_num}` : `${vObj?.name || "vendor"} · v${data.version_num} · ${data.revision_status || "accepted"}`,
          status: data.revision_status === "pending_review" || data.is_duplicate ? "warning" : data.queued ? "info" : "success",
          link: data.revision_status === "pending_review"
            ? { stage: "resolve", sub_tab: "revisions", label: "Open Revisions →" }
            : { stage: "compare", sub_tab: null, label: "Open Compare →" },
        });
        setMessages((prev) => [...prev, { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: note }]);
      }
      await Promise.all([loadChecklist(), loadReviewSummary(), onMutated()]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Upload failed";
      setError(msg);
      onPushLog({ title: `Upload failed: ${fname}`, detail: msg, status: "failure" });
    } finally {
      setBusy(false);
    }
  };

  const commitImportLines = async () => {
    if (!importPreview || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/lines/import-commit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lines: importPreview.lines }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Import failed (${res.status})`);
      onPushLog({ title: `Imported ${data.imported_count} line(s)`, detail: importPreview.filename, status: "success", link: { stage: "setup", sub_tab: null, label: "Open Setup →" } });
      setMessages((prev) => [
        ...prev,
        { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: `Imported **${data.imported_count} line item(s)** from \`${importPreview.filename}\` into ${displayRef}.` },
      ]);
      setImportPreview(null);
      await Promise.all([loadChecklist(), loadReviewSummary(), onMutated()]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed to import lines";
      setError(msg);
      onPushLog({ title: "Line import failed", detail: msg, status: "failure" });
    } finally {
      setBusy(false);
    }
  };

  const sendQuestion = async (rawText: string) => {
    if (attachedFile) {
      await submitFileUpload();
      return;
    }
    const q = rawText.trim();
    if (!q || !sessionId || busy) return;
    const ctx = activeContext;
    const wireQuestion = ctx ? `${ctx.promptPrefix}\n\nUser message: ${q}` : q;
    setError(null);
    setInput("");
    setMessages((prev) => [
      ...prev,
      {
        id: `tmp-${Date.now()}`,
        role: "user",
        content: ctx ? `[Re: ${ctx.title}]\n${q}` : q,
        created_at: new Date().toISOString(),
      },
    ]);
    if (filter !== "chat") setFilter("chat");
    requestAnimationFrame(() => scrollToBottom("smooth"));
    setBusy(true);
    try {
      const res = await fetch(`/api/analyst/sessions/${sessionId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: wireQuestion }),
      });
      if (!res.ok) throw new Error(await res.text());
      const reply: ChatMessage = await res.json();
      setMessages((prev) => [...prev, reply]);
      const nav = (reply.ui_directives || reply.basis?.ui_directives || []).find((d) => d.kind === "navigate_stage" && d.stage);
      if (nav?.stage) onNavigateStage(nav.stage, null);
      const tcCount = reply.tool_calls?.length || 0;
      onPushLog({
        title: `Agent replied (${tcCount} tool call${tcCount === 1 ? "" : "s"})`,
        detail: q.slice(0, 90),
        status: "success",
      });
      await Promise.all([loadChecklist(), loadReviewSummary()]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Agent request failed";
      setError(msg);
      onPushLog({ title: "Agent request failed", detail: msg, status: "failure" });
    } finally {
      setBusy(false);
    }
  };

  const executeProposal = async (key: string, p: ProposedAction) => {
    setActionStates((prev) => ({ ...prev, [key]: { state: "running" } }));
    try {
      const res = await fetch(`/api/rfx/${rfxId}/agent/execute-action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action_kind: p.action_kind,
          target_id: p.target_id,
          action: p.action ?? null,
          rationale: p.rationale,
          payload: p.payload || {},
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Action failed (${res.status})`);
      setActionStates((prev) => ({
        ...prev,
        [key]: {
          state: "done",
          note: `Executed (${p.action_kind.replace(/_/g, " ")}) — logged immutably.`,
          completedAt: new Date().toISOString(),
        },
      }));
      setActiveContext((cur) => (cur?.actionKey === key ? null : cur));
      onPushLog({ title: `Action executed: ${p.title}`, detail: `${p.action_kind} succeeded`, status: "success" });
      await Promise.all([loadChecklist(), loadReviewSummary(), onMutated()]);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed";
      setActionStates((prev) => ({ ...prev, [key]: { state: "error", note: msg } }));
      onPushLog({ title: `Action failed: ${p.title}`, detail: msg, status: "failure" });
    }
  };

  const handleChecklistAction = async (item: ChecklistItem) => {
    if (item.action_kind === "reingest" && item.action_payload.document_version_id) {
      setBusy(true);
      setError(null);
      try {
        const res = await fetch(`/api/rfx/${rfxId}/documents/${item.action_payload.document_version_id}/reingest?async_job=true`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Re-ingest failed (${res.status})`);
        if (data.queued) {
          onPushLog({ title: `Queued re-ingest: ${item.action_payload.filename}`, detail: `Queue #${data.queue_position ?? 1} on background workers`, status: "info" });
          setMessages((prev) => [
            ...prev,
            { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: `Queued re-ingest for \`${item.action_payload.filename}\` (**Queue #${data.queue_position ?? 1}**). Check **W:Q** in the top bar for live worker progress.` },
          ]);
        } else {
          onPushLog({ title: `Re-ingested: ${item.action_payload.filename}`, detail: `Status: ${data.revision_status}`, status: "success" });
          setMessages((prev) => [
            ...prev,
            { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: `Re-ingested \`${item.action_payload.filename}\` → status **${data.revision_status}** (${data.extraction?.rows_extracted ?? 0} rows extracted).` },
          ]);
        }
        await Promise.all([loadChecklist(), loadReviewSummary(), onMutated()]);
      } catch (e) {
        const msg = e instanceof Error ? e.message : "Re-ingest failed";
        setError(msg);
        onPushLog({ title: `Re-ingest failed: ${item.action_payload.filename}`, detail: msg, status: "failure" });
      } finally {
        setBusy(false);
      }
      return;
    }
    if (item.action_payload.prompt) {
      await sendQuestion(item.action_payload.prompt);
    }
  };

  const slashMatches = useMemo(() => {
    const trimmed = input.trim();
    if (!trimmed.startsWith("/") || trimmed.includes(" ")) return [];
    const q = trimmed.toLowerCase();
    return SLASH_COMMANDS.filter((c) => c.cmd.startsWith(q));
  }, [input]);

  // Unresolved proposed actions across all assistant messages (resolved/dismissed are removed immediately)
  const unresolvedProposedActions = useMemo(() => {
    const out: { aKey: string; msgId: string; proposal: ProposedAction; state: "idle" | "running" | "error"; note?: string }[] = [];
    for (const m of messages) {
      if (m.role !== "assistant") continue;
      const acts = m.proposed_actions || m.basis?.proposed_actions || [];
      acts.forEach((p, pi) => {
        const aKey = `${m.id}:${p.proposal_id || pi}`;
        const rec = actionStates[aKey];
        const st = rec?.state || "idle";
        if (st === "idle" || st === "error" || st === "running") {
          out.push({ aKey, msgId: m.id, proposal: p, state: st, note: rec?.note });
        }
      });
    }
    return out;
  }, [messages, actionStates]);

  const totalOpenActions = checklist.items.length + unresolvedProposedActions.length;
  const activeReviewPointers = reviewSummary?.pointers || [];
  const totalOpenReviews = activeReviewPointers.length;

  const timelineItems = useMemo(() => {
    const out: ({ type: "msg"; ts: string; msg: ChatMessage } | { type: "log"; ts: string; log: SidebarLogEntry })[] = [];
    if (filter === "chat") {
      for (const m of messages) {
        out.push({ type: "msg", ts: m.created_at || "1970-01-01T00:00:00Z", msg: m });
      }
    } else if (filter === "updates") {
      for (const lg of externalLogs) {
        out.push({ type: "log", ts: lg.created_at, log: lg });
      }
    }
    out.sort((a, b) => a.ts.localeCompare(b.ts));
    return out;
  }, [messages, externalLogs, filter]);

  const failCount = externalLogs.filter((l) => l.status === "failure").length;

  // Detect any unanswered expected reply / confirmation from the latest assistant turn
  // so users never lose track of what the Agent is waiting for (even across scroll/filter/reload).
  const pendingExpected = useMemo(() => {
    let lastUserIdx = -1;
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === "user") {
        lastUserIdx = i;
        break;
      }
    }
    const items: {
      id: string;
      msgId: string;
      kind: "prompt" | "clarification" | "action";
      expectedLabel: string;
      text: string;
      quickOptions?: { label: string; value: string }[];
      inputMode?: InteractivePrompt["input_mode"];
    }[] = [];

    for (let i = lastUserIdx + 1; i < messages.length; i++) {
      const m = messages[i];
      if (m.role !== "assistant") continue;
      const prompts = m.interactive_prompts || m.basis?.interactive_prompts || [];
      prompts.forEach((pr, pi) => {
        const pKey = `${m.id}:${pr.id || pi}`;
        if (!promptAnswers[pKey]) {
          const modeMap: Record<InteractivePrompt["input_mode"], string> = {
            single_choice: "Single choice",
            multi_choice: "Multi choice",
            number: "Number",
            text: "Text reply",
            vendor_select: "Vendor",
            file_upload: "File upload",
          };
          items.push({
            id: `p:${pKey}`,
            msgId: m.id,
            kind: "prompt",
            expectedLabel: modeMap[pr.input_mode] || "Answer",
            text: pr.question,
            inputMode: pr.input_mode,
            quickOptions: (pr.options || []).slice(0, 3).map((o) => ({ label: o.label, value: `${pr.question} → ${o.value}` })),
          });
        }
      });

      const needsClar = Boolean(m.needs_clarification ?? m.basis?.needs_clarification);
      const fqs = m.follow_up_questions || m.basis?.follow_up_questions || [];
      if (needsClar && fqs.length > 0 && prompts.length === 0) {
        items.push({
          id: `c:${m.id}`,
          msgId: m.id,
          kind: "clarification",
          expectedLabel: "Clarification",
          text: fqs[0],
          quickOptions: fqs.slice(0, 3).map((fq) => ({ label: fq, value: fq })),
        });
      }

      const acts = m.proposed_actions || m.basis?.proposed_actions || [];
      acts.forEach((a, ai) => {
        const aKey = `${m.id}:${a.proposal_id || ai}`;
        const st = actionStates[aKey]?.state || "idle";
        if (st === "idle" || st === "error") {
          items.push({
            id: `a:${aKey}`,
            msgId: m.id,
            kind: "action",
            expectedLabel: "Confirm / Feedback",
            text: a.title,
          });
        }
      });
    }
    return items;
  }, [messages, promptAnswers, actionStates]);

  const jumpToMessage = useCallback((msgId: string) => {
    const pendingAct = pendingExpected.find((x) => x.msgId === msgId && x.kind === "action");
    if (pendingAct) {
      setFilter("actions");
      return;
    }
    if (filter !== "chat") setFilter("chat");
    setHighlightMsgId(msgId);
    window.setTimeout(() => {
      const el = scrollRef.current?.querySelector(`[data-msg-id="${msgId}"]`);
      if (el instanceof HTMLElement) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 40);
    window.setTimeout(() => setHighlightMsgId((cur) => (cur === msgId ? null : cur)), 2000);
  }, [filter, pendingExpected]);

  if (collapsed) {
    return (
      <aside className="rfx-agent-rail" aria-label="Agent Sidebar Collapsed">
        <button
          type="button"
          className="btn-ghost-dark"
          style={{ padding: "8px 6px", flexDirection: "column", gap: 6, width: "100%" }}
          onClick={onToggleCollapse}
          title="Open RFx Agent Sidebar (⌘J / Ctrl+J)"
        >
          <PanelRightOpen size={16} />
          <span className="eyebrow" style={{ writingMode: "vertical-rl", transform: "rotate(180deg)", fontSize: 10 }}>
            Agent
          </span>
          {(checklist.blocker_count > 0 || unreadUpdates > 0 || failCount > 0 || pendingExpected.length > 0) && (
            <span className="mono" style={{ background: failCount > 0 ? "#dc2626" : pendingExpected.length > 0 ? "#d97706" : "#fc4c02", color: "#fff", borderRadius: 4, fontSize: 10, padding: "2px 4px" }}>
              {checklist.blocker_count + unreadUpdates + failCount + pendingExpected.length}
            </span>
          )}
        </button>
      </aside>
    );
  }

  return (
    <>
      <div className="rfx-ide-resizer" onMouseDown={startResize} role="separator" aria-orientation="vertical" title="Drag to resize Agent sidebar" />
      <aside
        className={`rfx-agent-sidebar ${dragActive ? "drag-over" : ""}`}
        style={{ width }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          const f = e.dataTransfer.files?.[0];
          if (f) handleFilePicked(f);
        }}
      >
        {/* Header */}
        <div className="rfx-agent-header">
          <div style={{ minWidth: 0 }}>
            <div className="eyebrow" style={{ color: "#c8f6f9", display: "flex", alignItems: "center", gap: 6 }}>
              <span style={{ width: 6, height: 6, borderRadius: 9999, background: backendOfflineMsg ? "#ef4444" : "#10b981", display: "inline-block" }} />
              {displayRef} · Agent
            </div>
            <div style={{ fontSize: 11, color: "rgba(255,255,255,0.68)", marginTop: 1 }}>
              Stage: {activeStage} · {backendOfflineMsg ? "API 404 (Restart :8000)" : "Live Session Logs"}
            </div>
          </div>
          <div style={{ display: "flex", gap: 4 }}>
            <button type="button" className="btn-ghost-dark" style={{ padding: "5px 7px" }} onClick={manualRefresh} title="Refresh checklist, review summary & retry polling">
              <RefreshCw size={12} />
            </button>
            <button type="button" className="btn-ghost-dark" style={{ padding: "5px 7px" }} onClick={onToggleCollapse} title="Collapse Agent Sidebar (⌘J / Ctrl+J)">
              <PanelRightClose size={13} />
            </button>
          </div>
        </div>

        {/* Backend 404 / Offline Alert (never silently swallowed!) */}
        {backendOfflineMsg && (
          <div style={{ background: "#fee2e2", borderBottom: "1px solid #fca5a5", color: "#991b1b", padding: "7px 10px", fontSize: 11.5, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <span>
              <strong>{backendOfflineMsg}</strong> — Polling paused. Restart <code>:8000</code> and click Retry.
            </span>
            <button type="button" className="btn-outline" style={{ padding: "2px 7px", fontSize: 10 }} onClick={manualRefresh}>Retry</button>
          </div>
        )}

        {/* Primary Single-Purpose Tabs (no All tab) */}
        <div className="rfx-agent-filters" style={{ justifyContent: "space-between" }}>
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
            {(["chat", "updates", "actions", "review"] as FeedFilter[]).map((fk) => {
              const badge =
                fk === "updates" ? (externalLogs.length > 0 ? externalLogs.length : null)
                  : fk === "actions" ? (totalOpenActions > 0 ? totalOpenActions : null)
                    : fk === "review" ? (totalOpenReviews > 0 ? totalOpenReviews : null)
                      : null;
              return (
                <button
                  key={fk}
                  type="button"
                  className={`rfx-agent-filter ${filter === fk ? "active" : ""}`}
                  onClick={() => setFilter(fk)}
                >
                  {fk}
                  {badge !== null ? ` · ${badge}` : ""}
                </button>
              );
            })}
          </div>
          {filter === "updates" && externalLogs.length > 0 && (
            <button type="button" onClick={onClearLogs} className="rfx-agent-filter" title="Clear session logs" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
              <Trash2 size={10} /> Clear
            </button>
          )}
        </div>

        {/* Unified Stream / Dedicated Single-Purpose Tab View */}
        <div
          ref={scrollRef}
          className="rfx-agent-stream"
          onScroll={(e) => {
            const el = e.currentTarget;
            setIsAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight <= 60);
          }}
        >
          {loading && <LoadingBanner label="Loading RFx Agent" detail="Connecting live session logs & checklist…" />}
          {error && (
            <div className="section-card" style={{ padding: 10, background: "#fee2e2", color: "#991b1b", fontSize: 12 }}>
              <AlertTriangle size={12} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              {error}
            </div>
          )}

          {!loading && (filter === "chat" || filter === "updates") && timelineItems.length === 0 && (
            <div style={{ fontSize: 12, color: "var(--body-muted)", textAlign: "center", padding: "24px 12px" }}>
              {filter === "updates"
                ? "No new logs yet this session. Every success, failure, upload, and action performed will appear here live."
                : "Ask any question, click an item in Actions or Review to attach it as context, or drop a file below."}
            </div>
          )}

          {/* DEDICATED ACTIONS TAB — ONLY unresolved/pending actions; resolved items vanish immediately */}
          {filter === "actions" && (
            <div style={{ display: "grid", gap: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                <span className="eyebrow" style={{ color: "#2e2689" }}>
                  Open Actions ({totalOpenActions})
                </span>
                <button
                  type="button"
                  className="btn-outline"
                  style={{ fontSize: 10, padding: "2px 7px" }}
                  onClick={() => {
                    void loadChecklist();
                    void loadReviewSummary();
                  }}
                >
                  <RefreshCw size={10} /> Refresh
                </button>
              </div>
              {totalOpenActions === 0 ? (
                <div className="section-card" style={{ padding: 18, textAlign: "center", fontSize: 12, color: "#065f46", background: "#ecfdf5", borderColor: "#6ee7b7" }}>
                  <CheckCircle2 size={16} style={{ verticalAlign: "-3px", marginRight: 5 }} />
                  All caught up — no pending actions right now.
                </div>
              ) : (
                <>
                  {unresolvedProposedActions.map(({ aKey, proposal: p, state: st, note }) => (
                    <div
                      key={aKey}
                      onClick={() => {
                        setActiveContext({
                          kind: "action",
                          id: aKey,
                          title: p.title,
                          subtitle: p.action_kind.replace(/_/g, " "),
                          detail: p.summary,
                          actionKey: aKey,
                          proposal: p,
                          promptPrefix: `[Active Action Context: "${p.title}" (${p.action_kind}${p.action ? `:${p.action}` : ""})]\nSummary: ${p.summary}\nTarget ID: ${p.target_id || "none"}`,
                        });
                        setFilter("chat");
                      }}
                      style={{
                        padding: "9px 11px",
                        background: "#f8fafc",
                        border: "1px solid var(--hairline-strong)",
                        borderLeft: "3px solid #4f46e5",
                        borderRadius: 4,
                        cursor: "pointer",
                        display: "grid",
                        gap: 5,
                      }}
                      title="Click to open in Chat with this action as context"
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                        <span className="eyebrow" style={{ fontSize: 9.5, color: "#2e2689" }}>
                          Action Required · {p.action_kind.replace(/_/g, " ")}{p.action ? ` (${p.action})` : ""}
                        </span>
                        {st === "error" && <span className="status-pill ambiguous" style={{ fontSize: 9, padding: "1px 5px" }}>Failed</span>}
                      </div>
                      <div style={{ fontSize: 12, fontWeight: 500 }}>{p.title}</div>
                      <div style={{ fontSize: 11.5, color: "var(--body-muted)" }}>{p.summary}</div>
                      <div style={{ fontSize: 10, color: "#4f46e5" }}>Click card to discuss in Chat →</div>
                      {st === "idle" || st === "error" ? (
                        <div style={{ display: "grid", gap: 6, marginTop: 2 }} onClick={(e) => e.stopPropagation()}>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            <button type="button" className="btn-primary" style={{ padding: "4px 10px", fontSize: 10.5 }} onClick={() => void executeProposal(aKey, p)}>
                              Confirm &amp; Execute
                            </button>
                            <button
                              type="button"
                              className="btn-outline"
                              style={{ padding: "4px 8px", fontSize: 10.5 }}
                              onClick={() => setFeedbackOpen((prev) => ({ ...prev, [aKey]: !prev[aKey] }))}
                            >
                              <MessageSquare size={11} /> Feedback / Other Task
                            </button>
                            <button type="button" className="btn-outline" style={{ padding: "4px 8px", fontSize: 10.5 }} onClick={() => openProposalExplain(aKey, p)}>
                              <HelpCircle size={11} /> Explain
                            </button>
                            <button
                              type="button"
                              className="btn-outline"
                              style={{ padding: "4px 10px", fontSize: 10.5 }}
                              onClick={() => {
                                setActionStates((prev) => ({ ...prev, [aKey]: { state: "dismissed", completedAt: new Date().toISOString() } }));
                                setActiveContext((cur) => (cur?.actionKey === aKey ? null : cur));
                              }}
                            >
                              Dismiss
                            </button>
                          </div>
                          {feedbackOpen[aKey] && (
                            <div style={{ display: "flex", gap: 5, alignItems: "center" }}>
                              <input
                                type="text"
                                value={feedbackDraft[aKey] || ""}
                                onChange={(e) => setFeedbackDraft((prev) => ({ ...prev, [aKey]: e.target.value }))}
                                onKeyDown={(e) => {
                                  const txt = (feedbackDraft[aKey] || "").trim();
                                  if (e.key === "Enter" && txt && !busy) {
                                    e.preventDefault();
                                    setFeedbackOpen((prev) => ({ ...prev, [aKey]: false }));
                                    setFeedbackDraft((prev) => ({ ...prev, [aKey]: "" }));
                                    void sendQuestion(`Regarding proposed action "${p.title}" (${p.action_kind}):\nBuyer feedback / different instruction: "${txt}"\nPlease adjust and propose the new action(s) accordingly.`);
                                  }
                                }}
                                placeholder="Tell AI what to change or do instead…"
                                style={{ flex: 1, fontSize: 11.5, padding: "5px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#ffffff" }}
                              />
                              <button
                                type="button"
                                className="btn-primary"
                                disabled={busy || !(feedbackDraft[aKey] || "").trim()}
                                style={{ padding: "5px 9px", fontSize: 10.5 }}
                                onClick={() => {
                                  const txt = (feedbackDraft[aKey] || "").trim();
                                  if (!txt) return;
                                  setFeedbackOpen((prev) => ({ ...prev, [aKey]: false }));
                                  setFeedbackDraft((prev) => ({ ...prev, [aKey]: "" }));
                                  void sendQuestion(`Regarding proposed action "${p.title}" (${p.action_kind}):\nBuyer feedback / different instruction: "${txt}"\nPlease adjust and propose the new action(s) accordingly.`);
                                }}
                              >
                                Send to AI
                              </button>
                            </div>
                          )}
                        </div>
                      ) : (
                        <div style={{ marginTop: 4, fontSize: 11 }}><InlineSpinner size={11} /> Executing…</div>
                      )}
                      {note && st === "error" && (
                        <div className="mono" style={{ fontSize: 10.5, color: "#991b1b" }}>{note}</div>
                      )}
                    </div>
                  ))}

                  {checklist.items.map((it) => (
                    <div
                      key={it.id}
                      onClick={() => {
                        setActiveContext({
                          kind: "checklist",
                          id: it.id,
                          title: it.title,
                          subtitle: it.severity.replace("_", " "),
                          detail: it.detail,
                          promptPrefix: `[Active Pending Action Context: "${it.title}" (${it.category}, ${it.severity})]\nDetails: ${it.detail}${it.inr_at_stake ? `\nINR at stake: ₹${it.inr_at_stake}` : ""}`,
                        });
                        setFilter("chat");
                      }}
                      className="section-card"
                      style={{ padding: "9px 11px", cursor: "pointer", display: "grid", gap: 5 }}
                      title="Click to open in Chat with this action as context"
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
                        <span
                          className={`status-pill ${
                            it.severity === "blocker" ? "ambiguous" : it.severity === "material" ? "assumed" : it.severity === "ready" ? "buyer_confirmed" : "derived"
                          }`}
                          style={{ fontSize: 9, padding: "1px 5px" }}
                        >
                          {it.severity.replace("_", " ")}
                        </span>
                        <span style={{ fontSize: 12, fontWeight: 500 }}>{it.title}</span>
                      </div>
                      <div style={{ fontSize: 11, color: "var(--body-muted)" }}>
                        {it.detail}
                        {it.inr_at_stake && Number(it.inr_at_stake) > 0 && (
                          <strong className="mono" style={{ marginLeft: 5, color: "#000" }}>
                            ₹{Number(it.inr_at_stake).toLocaleString("en-IN")}
                          </strong>
                        )}
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }} onClick={(e) => e.stopPropagation()}>
                        <span style={{ fontSize: 10, color: "#4f46e5" }}>Click card for Chat context →</span>
                        <div style={{ display: "flex", gap: 4 }}>
                          <button type="button" className="btn-outline" style={{ padding: "3px 6px", fontSize: 10 }} onClick={() => void openChecklistExplain(it)}>
                            <HelpCircle size={10} /> Explain
                          </button>
                          <button type="button" className="btn-outline" style={{ padding: "3px 7px", fontSize: 10, whiteSpace: "nowrap" }} disabled={busy} onClick={() => void handleChecklistAction(it)}>
                            {it.action_label}
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}

          {/* DEDICATED REVIEW TAB — ONLY active unresolved review groups; resolved items vanish automatically */}
          {filter === "review" && (
            <div style={{ display: "grid", gap: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                <span className="eyebrow" style={{ color: "#2e2689" }}>
                  Open Review Items ({totalOpenReviews})
                </span>
                <button
                  type="button"
                  className="btn-outline"
                  style={{ fontSize: 10, padding: "2px 7px" }}
                  onClick={() => {
                    void loadReviewSummary();
                    void loadChecklist();
                  }}
                >
                  <RefreshCw size={10} /> Refresh
                </button>
              </div>
              {activeReviewPointers.length === 0 ? (
                <div className="section-card" style={{ padding: 18, textAlign: "center", fontSize: 12, color: "#065f46", background: "#ecfdf5", borderColor: "#6ee7b7" }}>
                  <CheckCircle2 size={16} style={{ verticalAlign: "-3px", marginRight: 5 }} />
                  All caught up — nothing left to review.
                </div>
              ) : (
                <>
                  {activeReviewPointers.map((pt) => (
                    <div
                      key={pt.id}
                      onClick={() => {
                        setActiveContext({
                          kind: "review",
                          id: pt.id,
                          title: pt.title,
                          subtitle: pt.severity,
                          detail: pt.vendors.length ? `Vendors: ${pt.vendors.join(", ")}` : "RFx review group",
                          promptPrefix: `[Active Review Context: "${pt.title}" (${pt.severity})]\nVendors: ${pt.vendors.join(", ") || "all"}${pt.inr_at_stake ? `\nINR at stake: ₹${pt.inr_at_stake}` : ""}`,
                        });
                        setFilter("chat");
                      }}
                      className="section-card"
                      style={{ padding: "9px 11px", cursor: "pointer", display: "grid", gap: 5, borderLeft: "3px solid #2e2689" }}
                      title="Click to open in Chat with this review item as context"
                    >
                      <div style={{ fontSize: 12, fontWeight: 500 }}>
                        {pt.title}
                        {pt.inr_at_stake && Number(pt.inr_at_stake) > 0 && (
                          <span className="mono" style={{ marginLeft: 6, fontSize: 10.5, color: "#9a3412" }}>
                            ₹{Number(pt.inr_at_stake).toLocaleString("en-IN")}
                          </span>
                        )}
                      </div>
                      {pt.vendors.length > 0 && (
                        <div className="mono" style={{ fontSize: 10, color: "var(--body-muted)" }}>
                          Vendors: {pt.vendors.join(", ")}
                        </div>
                      )}
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 2 }} onClick={(e) => e.stopPropagation()}>
                        <button type="button" className="btn-outline" style={{ padding: "2px 6px", fontSize: 9.5 }} onClick={() => void openPointerExplain(pt)}>
                          <HelpCircle size={10} /> Explain
                        </button>
                        {pt.interactive_options?.map((opt, oi) => (
                          <button
                            key={oi}
                            type="button"
                            className="btn-outline"
                            disabled={busy}
                            style={{ fontSize: 9.5, padding: "2px 6px", textTransform: "none", fontFamily: "var(--font-sans)" }}
                            onClick={() => {
                              if (opt.action === "bulk_decide" && opt.kind) {
                                setBulkModal({ open: true, kind: opt.kind, issueType: opt.issue_type || null });
                              } else if (opt.prompt) {
                                setActiveContext({
                                  kind: "review",
                                  id: pt.id,
                                  title: pt.title,
                                  subtitle: pt.severity,
                                  detail: pt.vendors.join(", ") || "RFx review group",
                                  promptPrefix: `[Active Review Context: "${pt.title}" (${pt.severity})]`,
                                });
                                void sendQuestion(opt.prompt);
                              }
                            }}
                          >
                            {opt.action === "bulk_decide" && <ListChecks size={9} />}
                            {opt.label}
                          </button>
                        ))}
                        <button
                          type="button"
                          className="btn-outline"
                          style={{ padding: "2px 6px", fontSize: 9.5, color: "#2e2689", borderColor: "#bdbbff" }}
                          onClick={() => onNavigateStage(pt.link.stage, pt.link.sub_tab ?? null)}
                          title={pt.link.label}
                        >
                          <ExternalLink size={10} />
                        </button>
                      </div>
                      <div style={{ fontSize: 10, color: "#4f46e5" }}>Click card to discuss in Chat →</div>
                    </div>
                  ))}
                  {reviewSummary && (reviewSummary.total_open_issues > 0 || reviewSummary.pending_revisions > 0) && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4, paddingTop: 4 }}>
                      {reviewSummary.total_open_issues > 0 && (
                        <button type="button" className="btn-primary" style={{ fontSize: 9.5, padding: "3px 8px" }} onClick={() => setBulkModal({ open: true, kind: "issues" })}>
                          <ListChecks size={10} /> Bulk Decide Issues ({reviewSummary.total_open_issues})
                        </button>
                      )}
                      {reviewSummary.pending_revisions > 0 && (
                        <button type="button" className="btn-outline" style={{ fontSize: 9.5, padding: "3px 7px", textTransform: "none", fontFamily: "var(--font-sans)" }} onClick={() => setBulkModal({ open: true, kind: "pending_revisions" })}>
                          Revisions ({reviewSummary.pending_revisions})
                        </button>
                      )}
                    </div>
                  )}
                </>
              )}
              <div style={{ borderTop: "1px solid var(--hairline)", paddingTop: 8, display: "flex", flexWrap: "wrap", gap: 4 }}>
                <button type="button" className="btn-outline" style={{ fontSize: 9.5, padding: "3px 7px", textTransform: "none", fontFamily: "var(--font-sans)" }} onClick={() => setBulkModal({ open: true, kind: "price_confirmations" })}>
                  Price Confirmations
                </button>
                <button type="button" className="btn-outline" style={{ fontSize: 9.5, padding: "3px 7px", textTransform: "none", fontFamily: "var(--font-sans)" }} onClick={() => setBulkModal({ open: true, kind: "unanswered_questions" })}>
                  Unanswered Qs
                </button>
              </div>
            </div>
          )}

          {timelineItems.map((entry) => {
            if (entry.type === "log") {
              const lg = entry.log;
              const isFail = lg.status === "failure";
              const isOk = lg.status === "success";
              const isWarn = lg.status === "warning";
              return (
                <div
                  key={lg.id}
                  className="rfx-activity-card"
                  style={{
                    borderLeftColor: isFail ? "#dc2626" : isOk ? "#10b981" : isWarn ? "#f59e0b" : "#5b52d6",
                    background: isFail ? "#fef2f2" : isOk ? "#f0fdf4" : isWarn ? "#fffbeb" : "#f8fafc",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                    <span
                      className="eyebrow"
                      style={{
                        fontSize: 9.5,
                        color: isFail ? "#991b1b" : isOk ? "#065f46" : isWarn ? "#92400e" : "#2e2689",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 4,
                      }}
                    >
                      {isFail ? <XCircle size={10} /> : isOk ? <CheckCircle2 size={10} /> : <Activity size={10} />}
                      {lg.status.toUpperCase()} · {lg.title}
                    </span>
                    <span className="mono" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>
                      {new Date(lg.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                    </span>
                  </div>
                  <div style={{ fontSize: 11.5, color: isFail ? "#7f1d1d" : "#3f3f46", marginTop: 2 }}>{lg.detail}</div>
                  {lg.link && (
                    <button
                      type="button"
                      onClick={() => onNavigateStage(lg.link!.stage, lg.link!.sub_tab ?? null)}
                      style={{
                        marginTop: 4,
                        background: "transparent",
                        border: "none",
                        padding: 0,
                        fontSize: 11,
                        color: "#2e2689",
                        textDecoration: "underline",
                        cursor: "pointer",
                      }}
                    >
                      {lg.link.label}
                    </button>
                  )}
                </div>
              );
            }

            const m = entry.msg;
            const actions = m.proposed_actions || m.basis?.proposed_actions || [];
            const prompts = m.interactive_prompts || m.basis?.interactive_prompts || [];
            return (
              <div
                key={m.id}
                data-msg-id={m.id}
                className="section-card"
                style={{
                  padding: "10px 12px",
                  background: m.role === "user" ? "#f4f4f5" : "#ffffff",
                  borderLeft: m.role === "user" ? "3px solid #000000" : "3px solid #bdbbff",
                  outline: highlightMsgId === m.id ? "2px solid #d97706" : "none",
                  transition: "outline-color 200ms ease",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, marginBottom: 4 }}>
                  <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>
                    {m.role === "user" ? "You" : "Agent"}
                  </span>
                  {m.role === "assistant" && m.verified_numbers && (m.verified_numbers.total_checked || 0) > 0 && (
                    <span className={`status-pill ${m.verified_numbers.all_verified ? "buyer_confirmed" : "ambiguous"}`} style={{ fontSize: 9, padding: "1px 5px" }}>
                      {m.verified_numbers.verified_count}/{m.verified_numbers.total_checked} verified
                    </span>
                  )}
                </div>

                <ProseBlock text={m.content} />

                {m.charts?.map((ch, cIdx) => (
                  <div key={cIdx} style={{ marginTop: 8, padding: 8, border: "1px solid var(--hairline)", borderRadius: 4 }}>
                    <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)", marginBottom: 4 }}>{ch.title}</div>
                    <div style={{ width: "100%", height: 170 }}>
                      <ResponsiveContainer width="100%" height="100%">
                        {ch.chart_type === "line" ? (
                          <LineChart data={ch.data}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#ebebeb" />
                            <XAxis dataKey={ch.x_key} tick={{ fontSize: 10 }} />
                            <YAxis tick={{ fontSize: 10 }} />
                            <Tooltip />
                            {ch.y_keys.map((yk, i) => <Line key={yk} type="monotone" dataKey={yk} stroke={CHART_COLORS[i % CHART_COLORS.length]} strokeWidth={2} />)}
                          </LineChart>
                        ) : (
                          <BarChart data={ch.data}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#ebebeb" />
                            <XAxis dataKey={ch.x_key} tick={{ fontSize: 10 }} />
                            <YAxis tick={{ fontSize: 10 }} />
                            <Tooltip />
                            {ch.y_keys.map((yk, i) => <Bar key={yk} dataKey={yk} fill={CHART_COLORS[i % CHART_COLORS.length]} radius={[3, 3, 0, 0]} />)}
                          </BarChart>
                        )}
                      </ResponsiveContainer>
                    </div>
                  </div>
                ))}

                {m.tables?.map((tbl) => (
                  <div key={tbl.query_result_id} style={{ marginTop: 8 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4, flexWrap: "wrap", marginBottom: 4 }}>
                      <span className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>
                        {tbl.title} ({tbl.rows.length})
                      </span>
                      <div style={{ display: "flex", gap: 4 }}>
                        {(["xlsx", "csv", "pdf"] as const).map((fmt) => (
                          <a key={fmt} className="btn-outline" style={{ padding: "2px 6px", fontSize: 9.5 }} href={`/api/analyst/exports/${tbl.query_result_id}?fmt=${fmt}`} download>
                            <Download size={9} /> {fmt}
                          </a>
                        ))}
                      </div>
                    </div>
                    <div style={{ overflowX: "auto", maxHeight: 190, border: "1px solid var(--hairline)", borderRadius: 4 }}>
                      <table className="comp-grid" style={{ fontSize: 10.5 }}>
                        <thead>
                          <tr>{tbl.columns.slice(0, 6).map((c) => <th key={c}>{c}</th>)}</tr>
                        </thead>
                        <tbody>
                          {tbl.rows.slice(0, 15).map((r, ri) => (
                            <tr key={ri}>
                              {tbl.columns.slice(0, 6).map((c) => (
                                <td key={c} className="mono">{r[c] === null || r[c] === undefined ? "—" : String(r[c])}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ))}

                {prompts.map((pr, pi) => {
                  const pKey = `${m.id}:${pr.id || pi}`;
                  return (
                    <InteractivePromptCard
                      key={pKey}
                      prompt={pr}
                      vendors={vendors}
                      disabled={busy}
                      submittedAnswer={promptAnswers[pKey]}
                      onPickFile={() => fileRef.current?.click()}
                      onSubmit={(ans) => {
                        setPromptAnswers((prev) => ({ ...prev, [pKey]: ans }));
                        void sendQuestion(ans);
                      }}
                    />
                  );
                })}

                {/* Actions live ONLY inside the Actions tab; Chat shows a tiny unresolved link chip */}
                {(() => {
                  const openInMsg = actions.filter((p, pi) => {
                    const st = actionStates[`${m.id}:${p.proposal_id || pi}`]?.state || "idle";
                    return st === "idle" || st === "error" || st === "running";
                  });
                  if (openInMsg.length === 0) return null;
                  return (
                    <button
                      type="button"
                      className="btn-outline"
                      onClick={() => setFilter("actions")}
                      style={{
                        marginTop: 8,
                        fontSize: 10.5,
                        padding: "3px 8px",
                        color: "#2e2689",
                        borderColor: "#bdbbff",
                        background: "#f5f3ff",
                        textTransform: "none",
                        fontFamily: "var(--font-sans)",
                      }}
                    >
                      → {openInMsg.length} pending action{openInMsg.length > 1 ? "s" : ""} moved to Actions tab
                    </button>
                  );
                })()}

                {(m.follow_up_questions || m.basis?.follow_up_questions || []).length > 0 && prompts.length === 0 && (() => {
                  const needsClar = Boolean(m.needs_clarification ?? m.basis?.needs_clarification);
                  const fqs = (m.follow_up_questions || m.basis?.follow_up_questions || []).slice(0, 3);
                  return (
                    <div
                      style={{
                        marginTop: 8,
                        padding: needsClar ? "8px 10px" : 0,
                        background: needsClar ? "#fffdf5" : "transparent",
                        border: needsClar ? "1px solid #f59e0b" : "none",
                        borderLeft: needsClar ? "3px solid #d97706" : "none",
                        borderRadius: 4,
                      }}
                    >
                      {needsClar && (
                        <div className="eyebrow" style={{ color: "#92400e", fontSize: 9.5, marginBottom: 4 }}>
                          Waiting for your answer · Choose or reply below
                        </div>
                      )}
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        {fqs.map((fq, fi) => (
                          <button
                            key={fi}
                            type="button"
                            className="btn-outline"
                            disabled={busy}
                            onClick={() => void sendQuestion(fq)}
                            style={{ fontSize: 10.5, textTransform: "none", fontFamily: "var(--font-sans)", padding: "3px 7px", whiteSpace: "normal", textAlign: "left", background: needsClar ? "#ffffff" : undefined }}
                          >
                            {fq}
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })()}

                {m.tool_calls && m.tool_calls.length > 0 && (
                  <details style={{ marginTop: 6 }}>
                    <summary className="mono" style={{ fontSize: 9.5, color: "var(--body-muted)", cursor: "pointer" }}>
                      <Terminal size={9} style={{ verticalAlign: "-1px", marginRight: 3 }} />
                      {m.tool_calls.length} tool call(s)
                    </summary>
                    <pre className="mono" style={{ background: "#010120", color: "#e2e8f0", padding: 6, borderRadius: 4, fontSize: 9.5, overflowX: "auto", marginTop: 4 }}>
                      {JSON.stringify(m.tool_calls, null, 2)}
                    </pre>
                  </details>
                )}
              </div>
            );
          })}

          {importPreview && (
            <div className="section-card" style={{ padding: 10, background: "#f5f3ff", borderColor: "#bdbbff" }}>
              <div className="eyebrow" style={{ color: "#2e2689" }}>Confirm RFx Line Import ({importPreview.lines.length} lines)</div>
              <div className="mono" style={{ fontSize: 10.5, marginTop: 4, maxHeight: 120, overflowY: "auto" }}>
                {importPreview.lines.map((l, i) => (
                  <div key={i}>• {String(l.description)} — {String(l.annual_qty)} {String(l.uom)}</div>
                ))}
              </div>
              <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
                <button type="button" className="btn-primary" style={{ padding: "4px 10px", fontSize: 10.5 }} disabled={busy} onClick={() => void commitImportLines()}>
                  Confirm Import
                </button>
                <button type="button" className="btn-outline" style={{ padding: "4px 10px", fontSize: 10.5 }} onClick={() => setImportPreview(null)}>
                  Cancel
                </button>
              </div>
            </div>
          )}

          {busy && <LoadingBanner dark label="Working…" detail="Running skills, SQL, calculations & updating live logs…" />}
        </div>

        {!isAtBottom && (
          <button type="button" className="chat-scroll-btn" style={{ bottom: 96, right: 16, width: 34, height: 34 }} onClick={() => scrollToBottom("smooth")} title="Scroll to bottom">
            <ArrowDown size={15} />
          </button>
        )}

        {/* Pinned Pending Expected Answer Banner (so user is never lost across scroll/filters/reloads) */}
        {pendingExpected.length > 0 && !busy && (
          <div
            style={{
              background: "#fffbeb",
              borderTop: "2px solid #d97706",
              borderBottom: "1px solid #fcd34d",
              padding: "7px 10px",
              display: "grid",
              gap: 5,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <span className="eyebrow" style={{ color: "#92400e", fontSize: 9.5 }}>
                Pending Your Answer ({pendingExpected.length}) · {pendingExpected[0].expectedLabel}
              </span>
              <button
                type="button"
                className="btn-outline"
                style={{ fontSize: 9.5, padding: "1px 6px", color: "#92400e", borderColor: "#f59e0b", background: "#ffffff" }}
                onClick={() => jumpToMessage(pendingExpected[0].msgId)}
              >
                Jump ↑
              </button>
            </div>
            <div style={{ fontSize: 11.5, color: "#451a03", fontWeight: 500, lineHeight: 1.35 }}>
              {pendingExpected[0].text}
            </div>
            {pendingExpected[0].inputMode === "file_upload" && (
              <div>
                <button
                  type="button"
                  className="btn-outline"
                  style={{ fontSize: 10, padding: "2px 7px", background: "#ffffff" }}
                  onClick={() => fileRef.current?.click()}
                >
                  <Paperclip size={10} /> Attach Expected File
                </button>
              </div>
            )}
            {pendingExpected[0].quickOptions && pendingExpected[0].quickOptions.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                {pendingExpected[0].quickOptions.map((opt, oi) => (
                  <button
                    key={oi}
                    type="button"
                    className="btn-outline"
                    disabled={busy}
                    style={{ fontSize: 10, padding: "2px 6px", textTransform: "none", fontFamily: "var(--font-sans)", background: "#ffffff", maxWidth: "100%", whiteSpace: "normal", textAlign: "left" }}
                    onClick={() => {
                      if (pendingExpected[0].kind === "prompt") {
                        const pk = pendingExpected[0].id.replace(/^p:/, "");
                        setPromptAnswers((prev) => ({ ...prev, [pk]: opt.value }));
                      }
                      void sendQuestion(opt.value);
                    }}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Active Clicked Action / Review Context Chip pinned above Composer */}
        {activeContext && (
          <div
            style={{
              background: "#eef2ff",
              borderTop: "2px solid #4f46e5",
              borderBottom: "1px solid #c7d2fe",
              padding: "6px 10px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <div style={{ minWidth: 0, flex: 1 }}>
              <div className="eyebrow" style={{ fontSize: 9, color: "#3730a3" }}>
                Chat Context ({activeContext.kind}) · {activeContext.subtitle}
              </div>
              <div style={{ fontSize: 11.5, fontWeight: 500, color: "#1e1b4b", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {activeContext.title}
              </div>
            </div>
            <div style={{ display: "flex", gap: 4, flexShrink: 0 }}>
              {activeContext.proposal && activeContext.actionKey && (
                <button
                  type="button"
                  className="btn-primary"
                  style={{ fontSize: 9.5, padding: "2px 7px" }}
                  disabled={busy}
                  onClick={() => void executeProposal(activeContext.actionKey!, activeContext.proposal!)}
                >
                  Execute
                </button>
              )}
              <button
                type="button"
                className="btn-outline"
                style={{ fontSize: 9.5, padding: "2px 5px", background: "#ffffff" }}
                onClick={() => setActiveContext(null)}
                title="Clear active context"
              >
                <X size={10} />
              </button>
            </div>
          </div>
        )}

        {/* Composer */}
        <div className="rfx-agent-composer">
          {slashMatches.length > 0 && (
            <div className="rfx-slash-menu">
              {slashMatches.map((sc) => (
                <button key={sc.cmd} type="button" className="rfx-slash-item" onClick={() => setInput(sc.prompt)}>
                  <span className="mono" style={{ fontWeight: 600 }}>{sc.cmd}</span>
                  <span style={{ color: "var(--body-muted)", fontSize: 11 }}>{sc.desc}</span>
                </button>
              ))}
            </div>
          )}

          {attachedFile && (
            <div style={{ background: "#f8fafc", border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: 7, marginBottom: 6, display: "grid", gap: 5 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                <span className="mono" style={{ fontSize: 11, fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  <Paperclip size={11} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                  {attachedFile.name}
                </span>
                <button type="button" onClick={() => setAttachedFile(null)} style={{ background: "transparent", border: "none", cursor: "pointer", padding: 2 }}>
                  <X size={12} />
                </button>
              </div>
              <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                <select className="btn-outline" style={{ fontSize: 10.5, padding: "3px 6px", textTransform: "none" }} value={uploadPurpose} onChange={(e) => setUploadPurpose(e.target.value as UploadPurpose)}>
                  <option value="quote">Vendor Quote</option>
                  <option value="certificate">Certificate</option>
                  <option value="test_report">Test Report</option>
                  <option value="questionnaire">Questionnaire</option>
                  <option value="new_vendor">New Vendor Quote</option>
                  <option value="import_lines">Import RFx Lines (BOQ)</option>
                </select>
                {uploadPurpose !== "import_lines" && uploadPurpose !== "new_vendor" && (
                  <select className="btn-outline" style={{ fontSize: 10.5, padding: "3px 6px", textTransform: "none", flex: 1, minWidth: 110 }} value={uploadVendorId} onChange={(e) => setUploadVendorId(e.target.value)}>
                    <option value="">Pick vendor…</option>
                    {vendors.map((v) => (
                      <option key={v.id} value={v.id}>{v.vendor_code} — {v.name}</option>
                    ))}
                  </select>
                )}
                {uploadPurpose === "new_vendor" && (
                  <input type="text" placeholder="New vendor name *" value={newVendorName} onChange={(e) => setNewVendorName(e.target.value)} style={{ flex: 1, minWidth: 120, fontSize: 11, padding: "3px 6px", border: "1px solid var(--hairline-strong)", borderRadius: 4 }} />
                )}
              </div>
            </div>
          )}

          <div style={{ display: "flex", gap: 6, alignItems: "flex-end" }}>
            <input
              ref={fileRef}
              type="file"
              accept=".xlsx,.pdf,.docx,.jpg,.jpeg,.png,.eml,.txt,.csv"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleFilePicked(f);
                e.target.value = "";
              }}
            />
            <button type="button" className="btn-outline" style={{ padding: "8px 9px" }} title="Attach quote, certificate, new-vendor quote, or BOQ file" onClick={() => fileRef.current?.click()}>
              <Paperclip size={14} />
            </button>
            <textarea
              rows={2}
              value={input}
              disabled={loading}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void sendQuestion(input);
                }
              }}
              placeholder={
                attachedFile
                  ? "Optional email body / note to reconcile with file…"
                  : pendingExpected.length > 0
                    ? `Reply to pending ${pendingExpected[0].expectedLabel.toLowerCase()}…`
                    : "Ask, run any action, type /review, or drop a file…"
              }
              style={{ flex: 1, resize: "none", border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "7px 9px", fontSize: 12.5, fontFamily: "var(--font-sans)", lineHeight: 1.4 }}
            />
            <button type="button" className="btn-primary" disabled={busy || loading || (!input.trim() && !attachedFile)} onClick={() => void sendQuestion(input)} style={{ padding: "8px 11px" }} title={attachedFile ? "Upload & Process" : "Send"}>
              {busy ? <InlineSpinner size={13} /> : <Send size={13} />}
            </button>
          </div>
        </div>
      </aside>

      {explainData && (
        <div
          className="drawer-scrim"
          style={{ zIndex: 90, alignItems: "center", justifyContent: "center" }}
          onClick={() => setExplainData(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={explainData.title}
            onClick={(e) => e.stopPropagation()}
            style={{
              width: "min(560px, 92vw)",
              maxHeight: "82vh",
              display: "flex",
              flexDirection: "column",
              background: "#ffffff",
              border: "1px solid var(--hairline-strong)",
              borderRadius: 4,
              overflow: "hidden",
              boxShadow: "var(--shadow-float)",
            }}
          >
            <div className="drawer-header" style={{ padding: "14px 16px" }}>
              <div>
                <div className="eyebrow" style={{ color: "#c8f6f9" }}>{explainData.badge}</div>
                <h3 style={{ margin: "4px 0 0", fontSize: 16, fontWeight: 500, color: "#ffffff" }}>
                  {explainData.title}
                </h3>
              </div>
              <button type="button" className="btn-ghost-dark" style={{ padding: "5px 9px" }} onClick={() => setExplainData(null)}>
                <X size={13} /> Close
              </button>
            </div>

            <div style={{ padding: 16, overflowY: "auto", display: "grid", gap: 12, fontSize: 12.5 }}>
              {(explainData.inrAtStake && Number(explainData.inrAtStake) > 0) || (explainData.vendors && explainData.vendors.length > 0) ? (
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap", padding: "8px 10px", background: "#f8fafc", border: "1px solid var(--hairline)", borderRadius: 4 }}>
                  {explainData.inrAtStake && Number(explainData.inrAtStake) > 0 && (
                    <span className="mono" style={{ fontSize: 12 }}>
                      <strong>INR at Stake:</strong> ₹{Number(explainData.inrAtStake).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                    </span>
                  )}
                  {explainData.vendors && explainData.vendors.length > 0 && (
                    <span className="mono" style={{ fontSize: 11.5, color: "var(--body-muted)" }}>
                      <strong>Vendors:</strong> {explainData.vendors.join(", ")}
                    </span>
                  )}
                </div>
              ) : null}

              <div>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 3 }}>What this task is</div>
                <div style={{ lineHeight: 1.5 }}>{explainData.whatItIs}</div>
              </div>

              <div>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 3 }}>Why it matters</div>
                <div style={{ lineHeight: 1.5 }}>{explainData.whyItMatters}</div>
              </div>

              <div>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 4 }}>What happens when you act</div>
                <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4, lineHeight: 1.45 }}>
                  {explainData.whatHappensNext.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>

              {explainData.payloadPreview && (
                <div>
                  <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 4 }}>Exact Action Parameters</div>
                  <pre className="mono" style={{ margin: 0, padding: 8, background: "#010120", color: "#e2e8f0", borderRadius: 4, fontSize: 11, overflowX: "auto" }}>
                    {JSON.stringify(explainData.payloadPreview, null, 2)}
                  </pre>
                </div>
              )}

              {explainData.loadingSamples && (
                <div style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--body-muted)", fontSize: 12 }}>
                  <InlineSpinner size={12} /> Loading affected records from PostgreSQL…
                </div>
              )}

              {!explainData.loadingSamples && explainData.samples && explainData.samples.length > 0 && (
                <div>
                  <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 4 }}>
                    Sample Affected Records (Top {explainData.samples.length})
                  </div>
                  <div style={{ border: "1px solid var(--hairline)", borderRadius: 4, overflow: "hidden" }}>
                    {explainData.samples.map((smp, i) => (
                      <div key={i} style={{ padding: "7px 10px", borderBottom: i === explainData.samples!.length - 1 ? "none" : "1px solid var(--hairline)", display: "flex", justifyContent: "space-between", gap: 8, alignItems: "flex-start" }}>
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 500, fontSize: 12 }}>{smp.label}</div>
                          <div style={{ fontSize: 11, color: "var(--body-muted)", marginTop: 1 }}>{smp.detail}</div>
                        </div>
                        {smp.amount && Number(smp.amount) > 0 && (
                          <span className="mono" style={{ fontSize: 11, color: "#9a3412", whiteSpace: "nowrap" }}>
                            ₹{Number(smp.amount).toLocaleString("en-IN")}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div style={{ padding: "12px 16px", borderTop: "1px solid var(--hairline)", background: "#fafafa", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <div>
                {explainData.link && (
                  <button
                    type="button"
                    className="btn-outline"
                    style={{ color: "#2e2689", borderColor: "#bdbbff" }}
                    onClick={() => {
                      const lnk = explainData.link!;
                      setExplainData(null);
                      onNavigateStage(lnk.stage, lnk.sub_tab ?? null);
                    }}
                  >
                    <ExternalLink size={11} /> {explainData.link.label}
                  </button>
                )}
              </div>
              <div style={{ display: "flex", gap: 6 }}>
                <button type="button" className="btn-outline" onClick={() => setExplainData(null)}>Close</button>
                {explainData.onPrimary && (
                  <button type="button" className="btn-primary" onClick={explainData.onPrimary}>
                    {explainData.primaryLabel || "Proceed"}
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {bulkModal.open && (
        <BulkDecisionModal
          rfxId={rfxId}
          initialKind={bulkModal.kind}
          initialIssueType={bulkModal.issueType}
          onClose={() => setBulkModal({ open: false, kind: "issues" })}
          onSubmitted={(msg, isQueued) => {
            onPushLog({ title: isQueued ? "Bulk decisions queued" : "Bulk decisions applied", detail: msg, status: isQueued ? "info" : "success" });
            setMessages((prev) => [...prev, { id: `sys-${Date.now()}`, role: "assistant", created_at: new Date().toISOString(), content: msg }]);
            void Promise.all([loadChecklist(), loadReviewSummary(), onMutated()]);
          }}
          onSendToAi={(prompt) => void sendQuestion(prompt)}
        />
      )}
    </>
  );
}
