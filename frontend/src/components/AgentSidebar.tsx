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
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  RefreshCw,
  Send,
  Terminal,
  X,
} from "lucide-react";
import { InlineSpinner, LoadingBanner } from "./LoadingState";
import { InteractivePromptCard, type InteractivePrompt } from "./InteractivePromptCard";

type FeedFilter = "all" | "chat" | "updates" | "actions";
type UploadPurpose = "quote" | "certificate" | "test_report" | "questionnaire" | "new_vendor" | "import_lines";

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
  stage?: "setup" | "questionnaire" | "suppliers" | "resolve" | "compare" | "award";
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
    follow_up_questions?: string[];
    proposed_actions?: ProposedAction[];
    interactive_prompts?: InteractivePrompt[];
    ui_directives?: UiDirective[];
  };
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

const SLASH_COMMANDS: { cmd: string; desc: string; prompt: string }[] = [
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
  onToggleCollapse: () => void;
  onResizeWidth: (w: number) => void;
  onNavigateStage: (stage: "setup" | "questionnaire" | "suppliers" | "resolve" | "compare" | "award") => void;
  onMutated: () => Promise<void>;
}) {
  const [filter, setFilter] = useState<FeedFilter>("all");
  const [checklistOpen, setChecklistOpen] = useState(true);
  const [checklist, setChecklist] = useState<{ total_pending: number; blocker_count: number; items: ChecklistItem[] }>({
    total_pending: 0,
    blocker_count: 0,
    items: [],
  });
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [actionStates, setActionStates] = useState<Record<string, { state: "idle" | "running" | "done" | "dismissed" | "error"; note?: string }>>({});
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

  const fileRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const lastActivityTsRef = useRef<string | null>(null);
  const seenActivityIdsRef = useRef<Set<string>>(new Set());

  const loadChecklist = useCallback(async () => {
    try {
      const res = await fetch(`/api/rfx/${rfxId}/agent/checklist`);
      if (res.ok) setChecklist(await res.json());
    } catch {
      /* soft poll error */
    }
  }, [rfxId]);

  const loadActivity = useCallback(async (incremental = false) => {
    try {
      const qs = incremental && lastActivityTsRef.current
        ? `?after=${encodeURIComponent(lastActivityTsRef.current)}&limit=30`
        : "?limit=35";
      const res = await fetch(`/api/rfx/${rfxId}/agent/activity${qs}`);
      if (!res.ok) return;
      const incoming: ActivityEvent[] = await res.json();
      if (!incoming.length) return;
      const fresh = incoming.filter((ev) => !seenActivityIdsRef.current.has(ev.id));
      fresh.forEach((ev) => seenActivityIdsRef.current.add(ev.id));
      if (incoming[0]?.created_at) {
        if (!lastActivityTsRef.current || incoming[0].created_at > lastActivityTsRef.current) {
          lastActivityTsRef.current = incoming[0].created_at;
        }
      }
      if (!incremental) {
        setActivity(incoming);
      } else if (fresh.length > 0) {
        setActivity((prev) => [...fresh, ...prev].slice(0, 80));
        if (collapsed || filter === "chat") setUnreadUpdates((u) => u + fresh.length);
      }
    } catch {
      /* soft poll error */
    }
  }, [rfxId, collapsed, filter]);

  // Initial load on RFx switch
  useEffect(() => {
    let active = true;
    seenActivityIdsRef.current = new Set();
    lastActivityTsRef.current = null;
    setMessages([]);
    setActivity([]);
    setSessionId(null);
    setActionStates({});
    setPromptAnswers({});
    setUnreadUpdates(0);
    setError(null);
    setLoading(true);
    (async () => {
      try {
        const [sr] = await Promise.all([
          fetch(`/api/rfx/${rfxId}/analyst/sessions`),
          loadChecklist(),
          loadActivity(false),
        ]);
        const sessions = await sr.json();
        if (!active) return;
        if (sessions.length > 0) {
          setSessionId(sessions[0].id);
          const mr = await fetch(`/api/analyst/sessions/${sessions[0].id}/messages`);
          const loaded: ChatMessage[] = await mr.json();
          if (active) setMessages(loaded);
        } else {
          const cr = await fetch(`/api/rfx/${rfxId}/analyst/sessions`, { method: "POST" });
          const created = await cr.json();
          if (active) setSessionId(created.id);
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Failed to initialize Agent");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [rfxId]);

  // Refresh checklist + incremental activity when parent signals mutation
  useEffect(() => {
    if (refreshSignal === 0) return;
    void loadChecklist();
    void loadActivity(true);
  }, [refreshSignal, loadChecklist, loadActivity]);

  // Lightweight 4s incremental poll (pauses when tab hidden)
  useEffect(() => {
    const id = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      void loadActivity(true);
      void loadChecklist();
    }, 4000);
    return () => window.clearInterval(id);
  }, [loadActivity, loadChecklist]);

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
        setMessages((prev) => [
          ...prev,
          { id: `sys-${Date.now()}`, role: "assistant", content: `Extracted **${data.line_count} candidate RFx line(s)** from \`${fname}\`. Review and click **Confirm Import** below to append them.` },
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
        setMessages((prev) => [
          ...prev,
          { id: `sys-${Date.now()}`, role: "assistant", content: `Staged new vendor **${data.vendor_name}** with \`${fname}\` for cross-check & buyer approval (risk: **${data.cross_check?.risk_level || "clear"}**).` },
        ]);
      } else {
        if (!uploadVendorId) throw new Error("Select a vendor (or switch purpose to 'New Vendor Quote').");
        const fd = new FormData();
        fd.append("vendor_id", uploadVendorId);
        fd.append("doc_kind", uploadPurpose);
        fd.append("subject", input.trim().slice(0, 80) || "Vendor Upload via Agent");
        fd.append("body_text", input.trim());
        fd.append("run_extraction", "true");
        fd.append("file", attachedFile);
        const res = await fetch(`/api/rfx/${rfxId}/emails/reply-upload`, { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || `Upload failed (${res.status})`);
        setAttachedFile(null);
        setInput("");
        const vObj = vendors.find((v) => v.id === uploadVendorId);
        const note = data.is_duplicate
          ? `Duplicate skipped (SHA-256 matched prior version) for \`${fname}\`.`
          : data.revision_status === "pending_review"
            ? `Ingested \`${fname}\` (v${data.version_num}) for **${vObj?.name || "vendor"}** → email-body check flagged **${data.conflicts_detected}** item(s) for review.`
            : `Ingested \`${fname}\` (v${data.version_num}) for **${vObj?.name || "vendor"}** → status **${data.revision_status}**, comparison recalculated.`;
        setMessages((prev) => [...prev, { id: `sys-${Date.now()}`, role: "assistant", content: note }]);
      }
      await Promise.all([loadChecklist(), loadActivity(true), onMutated()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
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
      setMessages((prev) => [
        ...prev,
        { id: `sys-${Date.now()}`, role: "assistant", content: `Imported **${data.imported_count} line item(s)** from \`${importPreview.filename}\` into ${displayRef}.` },
      ]);
      setImportPreview(null);
      await Promise.all([loadChecklist(), loadActivity(true), onMutated()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to import lines");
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
    setError(null);
    setInput("");
    setMessages((prev) => [...prev, { id: `tmp-${Date.now()}`, role: "user", content: q, created_at: new Date().toISOString() }]);
    requestAnimationFrame(() => scrollToBottom("smooth"));
    setBusy(true);
    try {
      const res = await fetch(`/api/analyst/sessions/${sessionId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      if (!res.ok) throw new Error(await res.text());
      const reply: ChatMessage = await res.json();
      setMessages((prev) => [...prev, reply]);
      const nav = (reply.ui_directives || reply.basis?.ui_directives || []).find((d) => d.kind === "navigate_stage" && d.stage);
      if (nav?.stage) onNavigateStage(nav.stage);
      await Promise.all([loadChecklist(), loadActivity(true)]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Agent request failed");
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
      setActionStates((prev) => ({ ...prev, [key]: { state: "done", note: `Executed (${p.action_kind.replace(/_/g, " ")}) — logged immutably.` } }));
      await Promise.all([loadChecklist(), loadActivity(true), onMutated()]);
    } catch (e) {
      setActionStates((prev) => ({ ...prev, [key]: { state: "error", note: e instanceof Error ? e.message : "Failed" } }));
    }
  };

  const handleChecklistAction = async (item: ChecklistItem) => {
    if (item.action_kind === "reingest" && item.action_payload.document_version_id) {
      setBusy(true);
      setError(null);
      try {
        const res = await fetch(`/api/rfx/${rfxId}/documents/${item.action_payload.document_version_id}/reingest`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data?.detail || "Re-ingest failed");
        setMessages((prev) => [
          ...prev,
          { id: `sys-${Date.now()}`, role: "assistant", content: `Re-ingested \`${item.action_payload.filename}\` → status **${data.revision_status}** (${data.extraction?.rows_extracted ?? 0} rows extracted).` },
        ]);
        await Promise.all([loadChecklist(), loadActivity(true), onMutated()]);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Re-ingest failed");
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

  const timelineItems = useMemo(() => {
    const out: ({ type: "msg"; ts: string; msg: ChatMessage } | { type: "act"; ts: string; ev: ActivityEvent })[] = [];
    if (filter === "all" || filter === "chat" || filter === "actions") {
      for (const m of messages) {
        if (filter === "actions") {
          const hasAct = (m.proposed_actions || m.basis?.proposed_actions || []).length > 0;
          if (!hasAct) continue;
        }
        out.push({ type: "msg", ts: m.created_at || "1970-01-01T00:00:00Z", msg: m });
      }
    }
    if (filter === "all" || filter === "updates") {
      for (const ev of activity.slice(0, filter === "all" ? 18 : 60)) {
        out.push({ type: "act", ts: ev.created_at, ev });
      }
    }
    out.sort((a, b) => a.ts.localeCompare(b.ts));
    return out;
  }, [messages, activity, filter]);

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
          {(checklist.blocker_count > 0 || unreadUpdates > 0) && (
            <span className="mono" style={{ background: "#fc4c02", color: "#fff", borderRadius: 4, fontSize: 10, padding: "2px 4px" }}>
              {checklist.blocker_count + unreadUpdates}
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
              <span style={{ width: 6, height: 6, borderRadius: 9999, background: "#10b981", display: "inline-block" }} />
              {displayRef} · Agent
            </div>
            <div style={{ fontSize: 11, color: "rgba(255,255,255,0.68)", marginTop: 1 }}>
              Stage: {activeStage} · Live Sync
            </div>
          </div>
          <div style={{ display: "flex", gap: 4 }}>
            <button
              type="button"
              className="btn-ghost-dark"
              style={{ padding: "5px 7px" }}
              onClick={() => {
                void loadChecklist();
                void loadActivity(false);
              }}
              title="Refresh live checklist & updates"
            >
              <RefreshCw size={12} />
            </button>
            <button
              type="button"
              className="btn-ghost-dark"
              style={{ padding: "5px 7px" }}
              onClick={onToggleCollapse}
              title="Collapse Agent Sidebar (⌘J / Ctrl+J)"
            >
              <PanelRightClose size={13} />
            </button>
          </div>
        </div>

        {/* Filter Tabs */}
        <div className="rfx-agent-filters">
          {(["all", "chat", "updates", "actions"] as FeedFilter[]).map((fk) => (
            <button
              key={fk}
              type="button"
              className={`rfx-agent-filter ${filter === fk ? "active" : ""}`}
              onClick={() => setFilter(fk)}
            >
              {fk}
              {fk === "updates" && unreadUpdates > 0 ? ` · ${unreadUpdates}` : ""}
            </button>
          ))}
        </div>

        {/* Collapsible Live Pending Actions Checklist */}
        <div className="rfx-checklist-box">
          <button
            type="button"
            className="rfx-checklist-toggle"
            onClick={() => setChecklistOpen((o) => !o)}
          >
            <span className="eyebrow" style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              {checklistOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
              Pending Actions ({checklist.total_pending})
            </span>
            {checklist.blocker_count > 0 ? (
              <span className="status-pill ambiguous" style={{ fontSize: 9.5, padding: "1px 6px" }}>
                {checklist.blocker_count} Blocker{checklist.blocker_count > 1 ? "s" : ""}
              </span>
            ) : (
              <span className="status-pill buyer_confirmed" style={{ fontSize: 9.5, padding: "1px 6px" }}>
                <CheckCircle2 size={10} /> Clean
              </span>
            )}
          </button>
          {checklistOpen && (
            <div className="rfx-checklist-list">
              {checklist.items.length === 0 ? (
                <div style={{ fontSize: 11.5, color: "var(--body-muted)", padding: "4px 2px" }}>
                  No pending actions right now.
                </div>
              ) : (
                checklist.items.map((it) => (
                  <div key={it.id} className="rfx-checklist-row">
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
                        <span
                          className={`status-pill ${
                            it.severity === "blocker" ? "ambiguous" : it.severity === "material" ? "assumed" : it.severity === "ready" ? "buyer_confirmed" : "derived"
                          }`}
                          style={{ fontSize: 9, padding: "1px 5px" }}
                        >
                          {it.severity.replace("_", " ")}
                        </span>
                        <span style={{ fontSize: 11.5, fontWeight: 500 }}>{it.title}</span>
                      </div>
                      <div style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 1 }}>
                        {it.detail}
                        {it.inr_at_stake && Number(it.inr_at_stake) > 0 && (
                          <strong className="mono" style={{ marginLeft: 5, color: "#000" }}>
                            ₹{Number(it.inr_at_stake).toLocaleString("en-IN")}
                          </strong>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-outline"
                      style={{ padding: "3px 7px", fontSize: 10, whiteSpace: "nowrap" }}
                      disabled={busy}
                      onClick={() => void handleChecklistAction(it)}
                    >
                      {it.action_label}
                    </button>
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        {/* Unified Stream */}
        <div
          ref={scrollRef}
          className="rfx-agent-stream"
          onScroll={(e) => {
            const el = e.currentTarget;
            setIsAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight <= 60);
          }}
        >
          {loading && <LoadingBanner label="Loading RFx Agent" detail="Syncing chat history, checklist & live updates…" />}
          {error && (
            <div className="section-card" style={{ padding: 10, background: "#fee2e2", color: "#991b1b", fontSize: 12 }}>
              <AlertTriangle size={12} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              {error}
            </div>
          )}

          {!loading && timelineItems.length === 0 && (
            <div style={{ fontSize: 12, color: "var(--body-muted)", textAlign: "center", padding: "24px 12px" }}>
              Ask any question, run any RFx action in plain text, click a Pending Action above, or drop a file below. Type <code>/</code> for quick commands.
            </div>
          )}

          {timelineItems.map((entry) => {
            if (entry.type === "act") {
              const ev = entry.ev;
              return (
                <div key={ev.id} className="rfx-activity-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                    <span className="eyebrow" style={{ fontSize: 9.5, color: ev.severity === "blocker" ? "#9a3412" : ev.severity === "success" ? "#065f46" : "#2e2689", display: "inline-flex", alignItems: "center", gap: 4 }}>
                      <Activity size={10} /> {ev.title}
                    </span>
                    <span className="mono" style={{ fontSize: 9.5, color: "var(--body-muted)" }}>
                      {new Date(ev.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </span>
                  </div>
                  <div style={{ fontSize: 11.5, color: "#3f3f46", marginTop: 2 }}>{ev.detail}</div>
                </div>
              );
            }

            const m = entry.msg;
            const actions = m.proposed_actions || m.basis?.proposed_actions || [];
            const prompts = m.interactive_prompts || m.basis?.interactive_prompts || [];
            return (
              <div
                key={m.id}
                className="section-card"
                style={{
                  padding: "10px 12px",
                  background: m.role === "user" ? "#f4f4f5" : "#ffffff",
                  borderLeft: m.role === "user" ? "3px solid #000000" : "3px solid #bdbbff",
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

                {/* Charts */}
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

                {/* Result Tables + Exports */}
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

                {/* Interactive Prompts (ALWAYS includes custom input!) */}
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

                {/* Proposed Actions (Confirm & Execute / Cancel) */}
                {actions.map((p, pi) => {
                  const aKey = `${m.id}:${p.proposal_id || pi}`;
                  const st = actionStates[aKey]?.state || "idle";
                  return (
                    <div key={aKey} style={{ marginTop: 8, padding: "8px 10px", background: st === "done" ? "#e4fbf7" : "#f8fafc", border: "1px solid var(--hairline-strong)", borderRadius: 4 }}>
                      <div className="eyebrow" style={{ fontSize: 9.5, color: "#2e2689" }}>
                        Action · {p.action_kind.replace(/_/g, " ")}{p.action ? ` (${p.action})` : ""}
                      </div>
                      <div style={{ fontSize: 12, fontWeight: 500, marginTop: 2 }}>{p.title}</div>
                      <div style={{ fontSize: 11.5, color: "var(--body-muted)", marginTop: 2 }}>{p.summary}</div>
                      {st === "idle" || st === "error" ? (
                        <div style={{ display: "flex", gap: 6, marginTop: 6 }}>
                          <button type="button" className="btn-primary" style={{ padding: "4px 10px", fontSize: 10.5 }} onClick={() => void executeProposal(aKey, p)}>
                            Confirm &amp; Execute
                          </button>
                          <button type="button" className="btn-outline" style={{ padding: "4px 10px", fontSize: 10.5 }} onClick={() => setActionStates((prev) => ({ ...prev, [aKey]: { state: "dismissed" } }))}>
                            Cancel
                          </button>
                        </div>
                      ) : st === "running" ? (
                        <div style={{ marginTop: 6, fontSize: 11 }}><InlineSpinner size={11} /> Executing…</div>
                      ) : (
                        <span className={`status-pill ${st === "done" ? "buyer_confirmed" : "missing"}`} style={{ marginTop: 6, fontSize: 9.5 }}>
                          {st === "done" ? "Executed" : "Cancelled"}
                        </span>
                      )}
                      {actionStates[aKey]?.note && (
                        <div className="mono" style={{ fontSize: 10.5, marginTop: 4, color: st === "error" ? "#991b1b" : "#065f46" }}>
                          {actionStates[aKey]?.note}
                        </div>
                      )}
                    </div>
                  );
                })}

                {/* Quick follow-up chips */}
                {(m.follow_up_questions || m.basis?.follow_up_questions || []).length > 0 && prompts.length === 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 8 }}>
                    {(m.follow_up_questions || m.basis?.follow_up_questions || []).slice(0, 3).map((fq, fi) => (
                      <button
                        key={fi}
                        type="button"
                        className="btn-outline"
                        disabled={busy}
                        onClick={() => void sendQuestion(fq)}
                        style={{ fontSize: 10.5, textTransform: "none", fontFamily: "var(--font-sans)", padding: "3px 7px", whiteSpace: "normal", textAlign: "left" }}
                      >
                        {fq}
                      </button>
                    ))}
                  </div>
                )}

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

          {busy && <LoadingBanner dark label="Working…" detail="Running skills, SQL, calculations & updating timeline…" />}
        </div>

        {!isAtBottom && (
          <button
            type="button"
            className="chat-scroll-btn"
            style={{ bottom: 96, right: 16, width: 34, height: 34 }}
            onClick={() => scrollToBottom("smooth")}
            title="Scroll to bottom"
          >
            <ArrowDown size={15} />
          </button>
        )}

        {/* Composer */}
        <div className="rfx-agent-composer">
          {slashMatches.length > 0 && (
            <div className="rfx-slash-menu">
              {slashMatches.map((sc) => (
                <button
                  key={sc.cmd}
                  type="button"
                  className="rfx-slash-item"
                  onClick={() => setInput(sc.prompt)}
                >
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
                <select
                  className="btn-outline"
                  style={{ fontSize: 10.5, padding: "3px 6px", textTransform: "none" }}
                  value={uploadPurpose}
                  onChange={(e) => setUploadPurpose(e.target.value as UploadPurpose)}
                >
                  <option value="quote">Vendor Quote</option>
                  <option value="certificate">Certificate</option>
                  <option value="test_report">Test Report</option>
                  <option value="questionnaire">Questionnaire</option>
                  <option value="new_vendor">New Vendor Quote</option>
                  <option value="import_lines">Import RFx Lines (BOQ)</option>
                </select>
                {uploadPurpose !== "import_lines" && uploadPurpose !== "new_vendor" && (
                  <select
                    className="btn-outline"
                    style={{ fontSize: 10.5, padding: "3px 6px", textTransform: "none", flex: 1, minWidth: 110 }}
                    value={uploadVendorId}
                    onChange={(e) => setUploadVendorId(e.target.value)}
                  >
                    <option value="">Pick vendor…</option>
                    {vendors.map((v) => (
                      <option key={v.id} value={v.id}>{v.vendor_code} — {v.name}</option>
                    ))}
                  </select>
                )}
                {uploadPurpose === "new_vendor" && (
                  <input
                    type="text"
                    placeholder="New vendor name *"
                    value={newVendorName}
                    onChange={(e) => setNewVendorName(e.target.value)}
                    style={{ flex: 1, minWidth: 120, fontSize: 11, padding: "3px 6px", border: "1px solid var(--hairline-strong)", borderRadius: 4 }}
                  />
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
            <button
              type="button"
              className="btn-outline"
              style={{ padding: "8px 9px" }}
              title="Attach quote, certificate, new-vendor quote, or BOQ file"
              onClick={() => fileRef.current?.click()}
            >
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
              placeholder={attachedFile ? "Optional email body / note to reconcile with file…" : "Ask, run any action, type /, or drop a file…"}
              style={{
                flex: 1,
                resize: "none",
                border: "1px solid var(--hairline-strong)",
                borderRadius: 4,
                padding: "7px 9px",
                fontSize: 12.5,
                fontFamily: "var(--font-sans)",
                lineHeight: 1.4,
              }}
            />
            <button
              type="button"
              className="btn-primary"
              disabled={busy || loading || (!input.trim() && !attachedFile)}
              onClick={() => void sendQuestion(input)}
              style={{ padding: "8px 11px" }}
              title={attachedFile ? "Upload & Process" : "Send"}
            >
              {busy ? <InlineSpinner size={13} /> : <Send size={13} />}
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
