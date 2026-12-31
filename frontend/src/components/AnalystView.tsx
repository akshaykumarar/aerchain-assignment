import { useCallback, useEffect, useRef, useState } from "react";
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
import { AlertTriangle, ArrowDown, CheckCircle2, Download, Send, Sparkles, Terminal, XCircle } from "lucide-react";
import { InlineSpinner, LoadingBanner } from "./LoadingState";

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
  action_kind: "draft_clarification" | "resolve_issue" | "decide_revision" | "reingest_document";
  title: string;
  summary: string;
  target_id: string;
  action?: string | null;
  rationale: string;
  status?: string;
}

interface AnalystMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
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
  };
  needs_clarification?: boolean;
  follow_up_questions?: string[];
  proposed_actions?: ProposedAction[];
  verified_numbers?: {
    total_checked?: number;
    verified_count?: number;
    unverified_numbers?: string[];
    all_verified?: boolean;
  };
}

const STAGE_PROMPTS: Record<string, string[]> = {
  compare: [
    "Which lines have the biggest price spread between the cheapest and most expensive quotes, and why?",
    "Compare total annual spend across all responded vendors, showing who is qualified and any missing lines.",
    "What if we split cheapest per line, only among qualified vendors? Include a chart.",
  ],
  resolve: [
    "Summarize the highest-INR-impact open issues and propose clarification drafts for the top blockers.",
    "Check quotation revisions and email-body conflicts — should we accept, ignore, or clarify any?",
    "Which mandatory questionnaire or certificate gaps are disqualifying vendors right now?",
  ],
  suppliers: [
    "List all inbound vendor emails, attachment versions, and any email-body vs. document conflicts.",
    "Which invited vendors have not responded yet, and what does past vendor history say about them?",
    "Are there any revisions pending review or failed uploads that should be re-ingested?",
  ],
  award: [
    "What if we split cheapest per line, only among vendors who cleared the quality questionnaire? Include a chart.",
    "Compare each vendor's single-source total vs the best qualified split, flagging missing coverage.",
    "Who is the best overall vendor factoring Commercial, Technical, and Historical scores?",
  ],
};

const STARTER_PROMPTS = [
  "What if we split cheapest per line, only among vendors who cleared the quality questionnaire? Include a chart.",
  "Compare total annual spend across all invited vendors, showing who is qualified and any missing lines.",
  "Which lines have the biggest price spread between the cheapest and most expensive quotes, and why?",
  "Compare each vendor's single-source total vs the best qualified split, flagging missing coverage.",
];

const CHART_COLORS = ["#010120", "#fc4c02", "#ef2cc1", "#5b52d6", "#0d9488"];

function renderInlineMarkdown(line: string) {
  const tokens = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**")) {
      return <strong key={i}>{tok.slice(2, -2)}</strong>;
    }
    if (tok.startsWith("`") && tok.endsWith("`")) {
      return <code key={i} className="mono" style={{ background: "#f4f4f5", padding: "1px 4px", borderRadius: 3, fontSize: "0.9em" }}>{tok.slice(1, -1)}</code>;
    }
    return tok;
  });
}

function FormattedProse({ text }: { text: string }) {
  return (
    <div style={{ fontSize: 13.5, lineHeight: 1.55, display: "flex", flexDirection: "column", gap: 4 }}>
      {text.split("\n").map((raw, idx) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <div key={idx} style={{ height: 4 }} />;
        if (line.startsWith("### ")) {
          return <h4 key={idx} style={{ margin: "6px 0 2px", fontSize: 14, fontWeight: 500 }}>{renderInlineMarkdown(line.slice(4))}</h4>;
        }
        if (line.trimStart().startsWith("- ")) {
          const indent = line.length - line.trimStart().length;
          return (
            <div key={idx} style={{ paddingLeft: 12 + indent * 4, display: "flex", gap: 6 }}>
              <span>•</span>
              <span>{renderInlineMarkdown(line.trimStart().slice(2))}</span>
            </div>
          );
        }
        return <div key={idx}>{renderInlineMarkdown(line)}</div>;
      })}
    </div>
  );
}

export function AnalystView({
  rfxId,
  compact = false,
  stage,
  onActionExecuted,
}: {
  rfxId: string;
  compact?: boolean;
  stage?: string;
  onActionExecuted?: () => Promise<void>;
}) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AnalystMessage[]>([]);
  const [input, setInput] = useState("");
  const [loadingSession, setLoadingSession] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [unreadCount, setUnreadCount] = useState(0);
  const [actionStates, setActionStates] = useState<
    Record<string, { state: "idle" | "running" | "done" | "dismissed" | "error"; note?: string; completedAt?: string }>
  >(() => {
    try {
      const raw = window.localStorage.getItem(`rfx_agent_action_states_${rfxId}`);
      return raw ? JSON.parse(raw) : {};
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
  const [feedbackOpen, setFeedbackOpen] = useState<Record<string, boolean>>({});
  const [feedbackDraft, setFeedbackDraft] = useState<Record<string, string>>({});

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const didInitialScrollRef = useRef(false);
  const prevMsgLenRef = useRef(0);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
    setIsAtBottom(true);
    setUnreadCount(0);
  }, []);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    const atBot = dist <= 64;
    setIsAtBottom(atBot);
    if (atBot) setUnreadCount(0);
  }, []);

  useEffect(() => {
    let active = true;
    didInitialScrollRef.current = false;
    prevMsgLenRef.current = 0;
    setSessionId(null);
    setMessages([]);
    setError(null);
    setLoadingSession(true);
    setUnreadCount(0);
    setIsAtBottom(true);

    const init = async () => {
      try {
        const res = await fetch(`/api/rfx/${rfxId}/analyst/sessions`);
        const sessions = await res.json();
        if (!active) return;
        if (sessions.length > 0) {
          setSessionId(sessions[0].id);
          const mr = await fetch(`/api/analyst/sessions/${sessions[0].id}/messages`);
          const loaded: AnalystMessage[] = await mr.json();
          if (!active) return;
          setMessages(loaded);
        } else {
          const cr = await fetch(`/api/rfx/${rfxId}/analyst/sessions`, { method: "POST" });
          const created = await cr.json();
          if (!active) return;
          setSessionId(created.id);
        }
      } catch (e) {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Failed to initialize analyst session");
      } finally {
        if (active) setLoadingSession(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, [rfxId]);

  // Default to recent messages on initial session load & smart-scroll on new messages
  useEffect(() => {
    if (loadingSession) return;
    const el = scrollRef.current;
    if (!el) return;

    if (!didInitialScrollRef.current) {
      didInitialScrollRef.current = true;
      prevMsgLenRef.current = messages.length;
      if (messages.length > 0) {
        requestAnimationFrame(() => {
          scrollToBottom("auto");
          window.setTimeout(() => scrollToBottom("auto"), 120);
        });
      }
      return;
    }

    if (messages.length > prevMsgLenRef.current) {
      const latest = messages[messages.length - 1];
      const delta = messages.length - prevMsgLenRef.current;
      prevMsgLenRef.current = messages.length;
      if (latest?.role === "user" || isAtBottom) {
        requestAnimationFrame(() => scrollToBottom("smooth"));
      } else {
        setUnreadCount((c) => c + delta);
      }
    } else if (busy && isAtBottom) {
      requestAnimationFrame(() => scrollToBottom("smooth"));
    }
  }, [loadingSession, messages, busy, isAtBottom, scrollToBottom]);

  const sendQuestion = async (q: string) => {
    const trimmed = q.trim();
    if (!trimmed || !sessionId || busy) return;
    setError(null);
    setInput("");
    setMessages((prev) => [...prev, { id: `tmp-${Date.now()}`, role: "user", content: trimmed }]);
    requestAnimationFrame(() => scrollToBottom("smooth"));
    setBusy(true);
    try {
      const res = await fetch(`/api/analyst/sessions/${sessionId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed }),
      });
      if (!res.ok) throw new Error(await res.text());
      const reply: AnalystMessage = await res.json();
      setMessages((prev) => [...prev, reply]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analyst call failed");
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
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `Action failed (${res.status})`);
      setActionStates((prev) => ({
        ...prev,
        [key]: {
          state: "done",
          note: `Executed (${p.action_kind.replace(/_/g, " ")}) — audit logged.`,
          completedAt: new Date().toISOString(),
        },
      }));
      if (onActionExecuted) await onActionExecuted();
    } catch (e) {
      setActionStates((prev) => ({ ...prev, [key]: { state: "error", note: e instanceof Error ? e.message : "Failed" } }));
    }
  };

  const activePrompts = (stage && STAGE_PROMPTS[stage]) ? STAGE_PROMPTS[stage] : STARTER_PROMPTS;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: compact ? 12 : 16 }}>
      <div className="section-card" style={{ background: "#010120", color: "#ffffff", borderColor: "var(--hairline-dark)", padding: compact ? "14px 16px" : undefined }}>
        <div className="eyebrow" style={{ color: "#c8f6f9" }}>
          Procurement Agent{stage ? ` · ${stage.toUpperCase()}` : ""} · Live SQL + Actions
        </div>
        <div style={{ fontSize: compact ? 12.5 : 14, color: "rgba(255,255,255,0.8)", marginTop: 4 }}>
          Analyze prices, TCO, revisions &amp; emails, build charts/exports, and propose confirmation-gated actions across the full RFx.
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
          {activePrompts.slice(0, compact ? 3 : 4).map((p) => (
            <button
              key={p}
              className="btn-ghost-dark"
              style={{ textTransform: "none", fontFamily: "var(--font-sans)", fontSize: 12 }}
              disabled={busy}
              onClick={() => void sendQuestion(p)}
            >
              <Sparkles size={12} color="#bdbbff" /> {p}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="section-card" style={{ color: "#991b1b" }}>{error}</div>}

      <div className="analyst-chat-wrap">
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className="analyst-chat-scroll"
          style={{ maxHeight: compact ? "58vh" : "65vh" }}
        >
          {loadingSession && (
            <LoadingBanner
              label="Loading Analyst Conversation"
              detail="Fetching your latest analyst session and verified message history from PostgreSQL…"
            />
          )}
          {!loadingSession && messages.length === 0 && (
            <div className="section-card" style={{ color: "var(--body-muted)", textAlign: "center", padding: 36 }}>
              Ask any procurement question below — or click one of the starter prompts above to run live SQL, scorecard, &amp; scenario analysis.
            </div>
          )}
          {!loadingSession && messages.map((m) => (
          <div
            key={m.id}
            className="section-card"
            style={{
              background: m.role === "user" ? "#f4f4f5" : "#ffffff",
              borderLeft: m.role === "user" ? "3px solid #000000" : "3px solid #bdbbff",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 8 }}>
              <span className="eyebrow" style={{ color: "var(--body-muted)" }}>
                {m.role === "user" ? "Category Buyer" : `Grounded Analyst (${m.basis?.model_id || "OpenAI"})`}
              </span>
              {m.role === "assistant" && m.verified_numbers && (
                <span className={`status-pill ${m.verified_numbers.all_verified ? "buyer_confirmed" : "ambiguous"}`}>
                  {m.verified_numbers.all_verified ? <CheckCircle2 size={10} /> : <AlertTriangle size={10} />}
                  {m.verified_numbers.verified_count}/{m.verified_numbers.total_checked} figures verified
                </span>
              )}
            </div>

            <FormattedProse text={m.content} />

            {m.verified_numbers && !m.verified_numbers.all_verified && m.verified_numbers.unverified_numbers?.length ? (
              <div className="mono" style={{ fontSize: 10.5, color: "#9a3412", background: "#fff0e6", padding: "6px 8px", borderRadius: 4, marginTop: 8 }}>
                Unmatched figures flagged for buyer review: {m.verified_numbers.unverified_numbers.join(", ")}
              </div>
            ) : null}

            {/* Result-bound Charts */}
            {m.charts?.map((ch, idx) => (
              <div key={idx} className="section-card" style={{ marginTop: 12, background: "#fafafa" }}>
                <div className="eyebrow" style={{ color: "var(--body-muted)", marginBottom: 10 }}>
                  {ch.title} · Bound to query {ch.query_result_id.slice(0, 8)}
                </div>
                <div style={{ width: "100%", height: 270 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    {ch.chart_type === "line" ? (
                      <LineChart data={ch.data}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                        <XAxis dataKey={ch.x_key} tick={{ fontSize: 11 }} />
                        <YAxis tick={{ fontSize: 11 }} />
                        <Tooltip />
                        {ch.y_keys.map((yk, i) => (
                          <Line key={yk} type="monotone" dataKey={yk} stroke={CHART_COLORS[i % CHART_COLORS.length]} strokeWidth={2} isAnimationActive={false} />
                        ))}
                      </LineChart>
                    ) : (
                      <BarChart data={ch.data}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                        <XAxis dataKey={ch.x_key} tick={{ fontSize: 11 }} />
                        <YAxis tick={{ fontSize: 11 }} />
                        <Tooltip />
                        {ch.y_keys.map((yk, i) => (
                          <Bar key={yk} dataKey={yk} fill={CHART_COLORS[i % CHART_COLORS.length]} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                        ))}
                      </BarChart>
                    )}
                  </ResponsiveContainer>
                </div>
              </div>
            ))}

            {/* Result-bound Tables + Real Exports */}
            {m.tables?.map((tbl) => (
              <div key={tbl.query_result_id} style={{ marginTop: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
                  <span className="eyebrow" style={{ color: "var(--body-muted)" }}>
                    {tbl.title} ({tbl.rows.length} rows)
                  </span>
                  <div style={{ display: "flex", gap: 6 }}>
                    {(["xlsx", "csv", "pdf"] as const).map((fmt) => (
                      <a
                        key={fmt}
                        className="btn-outline"
                        href={`/api/analyst/exports/${tbl.query_result_id}?fmt=${fmt}`}
                        download
                      >
                        <Download size={11} /> {fmt.toUpperCase()}
                      </a>
                    ))}
                  </div>
                </div>
                <div className="grid-shell" style={{ maxHeight: 280, overflowY: "auto" }}>
                  <table className="comp-grid" style={{ fontSize: 11.5 }}>
                    <thead>
                      <tr>
                        {tbl.columns.slice(0, 10).map((col) => <th key={col}>{col}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {tbl.rows.slice(0, 35).map((r, rIdx) => (
                        <tr key={rIdx}>
                          {tbl.columns.slice(0, 10).map((col) => (
                            <td key={col} className="mono">
                              {r[col] === null || r[col] === undefined ? "—" : String(r[col])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}

            {/* Human-in-the-Loop Proposed Action Cards */}
            {m.role === "assistant" && (() => {
              const actions = m.proposed_actions || m.basis?.proposed_actions || [];
              if (!actions.length) return null;
              return (
                <div style={{ marginTop: 10, display: "grid", gap: 8 }}>
                  {actions.map((p, pIdx) => {
                    const key = `${m.id}:${p.proposal_id || pIdx}`;
                    const rec = actionStates[key];
                    const st = rec?.state || "idle";

                    if (st === "done") {
                      return (
                        <details
                          key={key}
                          style={{
                            padding: "8px 12px",
                            background: "#ecfdf5",
                            border: "1px solid #6ee7b7",
                            borderLeft: "3px solid #059669",
                            borderRadius: 4,
                          }}
                        >
                          <summary style={{ listStyle: "none", cursor: "pointer", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 7, fontSize: 12.5, color: "#065f46" }}>
                              <CheckCircle2 size={14} style={{ color: "#059669", flexShrink: 0 }} />
                              <strong style={{ fontSize: 10, letterSpacing: "0.06em", textTransform: "uppercase" }}>Completed</strong>
                              <span style={{ fontWeight: 500 }}>{p.title}</span>
                            </span>
                            <span className="mono" style={{ fontSize: 10, color: "#047857" }}>
                              {rec?.completedAt ? new Date(rec.completedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Done"} · Details
                            </span>
                          </summary>
                          <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #a7f3d0", fontSize: 11.5, color: "#065f46", display: "grid", gap: 3 }}>
                            <div><strong>Action:</strong> {p.action_kind.replace(/_/g, " ")}{p.action ? ` (${p.action})` : ""}</div>
                            <div>{p.summary}</div>
                            {rec?.note && <div className="mono" style={{ fontSize: 10.5 }}>{rec.note}</div>}
                          </div>
                        </details>
                      );
                    }

                    if (st === "dismissed") {
                      return (
                        <details
                          key={key}
                          style={{
                            padding: "7px 12px",
                            background: "#f1f5f9",
                            border: "1px solid #cbd5e1",
                            borderLeft: "3px solid #64748b",
                            borderRadius: 4,
                          }}
                        >
                          <summary style={{ listStyle: "none", cursor: "pointer", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 7, fontSize: 12, color: "#475569" }}>
                              <XCircle size={14} style={{ color: "#64748b", flexShrink: 0 }} />
                              <strong style={{ fontSize: 10, letterSpacing: "0.06em", textTransform: "uppercase" }}>Dismissed</strong>
                              <span style={{ textDecoration: "line-through" }}>{p.title}</span>
                            </span>
                            <span className="mono" style={{ fontSize: 10, color: "#64748b" }}>
                              {rec?.completedAt ? new Date(rec.completedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Skipped"}
                            </span>
                          </summary>
                          <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px solid #cbd5e1", fontSize: 11.5, color: "#475569" }}>
                            {p.summary}
                          </div>
                        </details>
                      );
                    }

                    return (
                      <div key={key} style={{ padding: "10px 12px", background: "#f8fafc", border: "1px solid var(--hairline-strong)", borderLeft: "3px solid #4f46e5", borderRadius: 4 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                          <div>
                            <div className="eyebrow" style={{ color: "#2e2689" }}>
                              Action Required · {p.action_kind.replace(/_/g, " ")}{p.action ? ` (${p.action})` : ""}
                            </div>
                            <div style={{ fontSize: 13, fontWeight: 500, marginTop: 2 }}>{p.title}</div>
                          </div>
                          {st === "idle" || st === "error" ? (
                            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                              <button type="button" className="btn-primary" onClick={() => void executeProposal(key, p)}>
                                Confirm &amp; Execute
                              </button>
                              <button type="button" className="btn-outline" onClick={() => setFeedbackOpen((prev) => ({ ...prev, [key]: !prev[key] }))}>
                                Feedback / Other Task
                              </button>
                              <button type="button" className="btn-outline" onClick={() => setActionStates((prev) => ({ ...prev, [key]: { state: "dismissed", completedAt: new Date().toISOString() } }))}>
                                Dismiss
                              </button>
                            </div>
                          ) : (
                            <span className="status-pill derived"><InlineSpinner size={11} /> Executing…</span>
                          )}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--body-muted)", marginTop: 4 }}>{p.summary}</div>
                        {feedbackOpen[key] && (st === "idle" || st === "error") && (
                          <div style={{ display: "flex", gap: 6, marginTop: 6, alignItems: "center" }}>
                            <input
                              type="text"
                              value={feedbackDraft[key] || ""}
                              onChange={(e) => setFeedbackDraft((prev) => ({ ...prev, [key]: e.target.value }))}
                              placeholder="Tell AI what to change or perform a different task instead…"
                              style={{ flex: 1, fontSize: 12, padding: "5px 8px", border: "1px solid var(--hairline-strong)", borderRadius: 4, background: "#ffffff" }}
                            />
                            <button
                              type="button"
                              className="btn-primary"
                              disabled={busy || !(feedbackDraft[key] || "").trim()}
                              onClick={() => {
                                const txt = (feedbackDraft[key] || "").trim();
                                if (!txt) return;
                                setFeedbackOpen((prev) => ({ ...prev, [key]: false }));
                                setFeedbackDraft((prev) => ({ ...prev, [key]: "" }));
                                void sendQuestion(`Regarding proposed action "${p.title}" (${p.action_kind}):\nBuyer feedback / different instruction: "${txt}"\nPlease adjust and propose the new action(s) accordingly.`);
                              }}
                            >
                              Send to AI
                            </button>
                          </div>
                        )}
                        {rec?.note && st === "error" && (
                          <div className="mono" style={{ fontSize: 11, marginTop: 4, color: "#991b1b" }}>
                            {rec.note}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              );
            })()}

            {/* Basis & Caveats */}
            {m.role === "assistant" && m.basis && (
              <div style={{ marginTop: 10, padding: "8px 10px", background: "#f8fafc", border: "1px solid var(--hairline)", borderRadius: 4, fontSize: 11.5, color: "#3f3f46" }}>
                <strong>Basis &amp; Caveats:</strong>{" "}
                Disqualified vendors: {m.basis.disqualified_vendors?.length ? m.basis.disqualified_vendors.join(", ") : "None"} ·{" "}
                Open blocker/material issues: {m.basis.open_blocker_material_issues ?? 0}{" "}
                {m.basis.is_provisional ? "(results PROVISIONAL)" : ""}
              </div>
            )}

            {/* Contextual Clarifying Follow-Up Questions */}
            {m.role === "assistant" && (() => {
              const fqs = m.follow_up_questions || m.basis?.follow_up_questions || [];
              const needsClar = Boolean(m.needs_clarification ?? m.basis?.needs_clarification);
              if (!fqs.length) return null;
              return (
                <div
                  style={{
                    marginTop: 10,
                    padding: "10px 12px",
                    background: needsClar ? "#fffdf5" : "#f5f3ff",
                    border: `1px solid ${needsClar ? "#fcd34d" : "#ddd6fe"}`,
                    borderRadius: 4,
                  }}
                >
                  <div className="eyebrow" style={{ color: needsClar ? "#92400e" : "#4338ca", marginBottom: 6 }}>
                    {needsClar ? "Need Your Input to Narrow the Recommendation" : "Suggested Follow-Ups"}
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {fqs.map((fq, fIdx) => (
                      <button
                        key={fIdx}
                        type="button"
                        className="btn-outline"
                        disabled={busy}
                        onClick={() => void sendQuestion(fq)}
                        style={{
                          textAlign: "left",
                          fontSize: 11.5,
                          textTransform: "none",
                          fontFamily: "var(--font-sans)",
                          whiteSpace: "normal",
                          lineHeight: 1.35,
                          padding: "5px 9px",
                          background: "#ffffff",
                        }}
                      >
                        {fq}
                      </button>
                    ))}
                  </div>
                </div>
              );
            })()}

            {/* Collapsible Tool Trace */}
            {m.tool_calls && m.tool_calls.length > 0 && (
              <details style={{ marginTop: 8 }}>
                <summary className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", cursor: "pointer" }}>
                  <Terminal size={11} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                  Tool Trace ({m.tool_calls.length} real call{m.tool_calls.length > 1 ? "s" : ""})
                </summary>
                <pre className="mono" style={{ background: "#010120", color: "#e2e8f0", padding: 10, borderRadius: 4, fontSize: 10.5, overflowX: "auto", marginTop: 6 }}>
                  {JSON.stringify(m.tool_calls, null, 2)}
                </pre>
              </details>
            )}
          </div>
        ))}
        {busy && (
          <LoadingBanner
            dark
            label="Analyzing Live Data"
            detail="Querying PostgreSQL views, running scorecard/scenario math & verifying prose numbers…"
          />
        )}
        </div>

        {!loadingSession && !isAtBottom && messages.length > 0 && (
          <button
            type="button"
            className="chat-scroll-btn"
            aria-label="Scroll to latest messages"
            title="Scroll to bottom"
            onClick={() => scrollToBottom("smooth")}
          >
            <ArrowDown size={18} />
            {unreadCount > 0 && <span className="chat-scroll-badge">{unreadCount}</span>}
          </button>
        )}
      </div>

      {/* Pinned Waiting-for-Answer Strip */}
      {(() => {
        const last = messages[messages.length - 1];
        if (!last || last.role !== "assistant" || busy) return null;
        const needsClar = Boolean(last.needs_clarification ?? last.basis?.needs_clarification);
        const fqs = last.follow_up_questions || last.basis?.follow_up_questions || [];
        const pendingActs = (last.proposed_actions || last.basis?.proposed_actions || []).filter((p, idx) => {
          const st = actionStates[`${last.id}:${p.proposal_id || idx}`]?.state || "idle";
          return st === "idle" || st === "error";
        });
        if (!needsClar && pendingActs.length === 0) return null;
        return (
          <div style={{ background: "#fffbeb", border: "1px solid #f59e0b", borderLeft: "3px solid #d97706", borderRadius: 4, padding: "8px 12px", display: "grid", gap: 4 }}>
            <div className="eyebrow" style={{ color: "#92400e", fontSize: 9.5 }}>
              {pendingActs.length > 0
                ? `Waiting for your confirmation (${pendingActs.length} pending action${pendingActs.length > 1 ? "s" : ""})`
                : "Waiting for your answer to narrow the recommendation"}
            </div>
            <div style={{ fontSize: 12, color: "#451a03" }}>
              {pendingActs.length > 0 ? pendingActs[0].title : fqs[0]}
            </div>
          </div>
        );
      })()}

      {/* Prompt Input Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void sendQuestion(input);
        }}
        style={{ display: "flex", gap: 8, position: "sticky", bottom: 12, background: "#ffffff", padding: 10, border: "1px solid var(--hairline-strong)", borderRadius: 4, boxShadow: "var(--shadow-float)" }}
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={loadingSession}
          placeholder="Ask any question across this RFx's lines, vendors, scorecard, issues, or award scenarios…"
          style={{ flex: 1, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "10px 12px", fontSize: 13.5 }}
        />
        <button className="btn-primary" type="submit" disabled={busy || loadingSession || !input.trim()}>
          {busy ? <InlineSpinner size={13} /> : <Send size={13} />} {busy ? "Thinking…" : "Ask"}
        </button>
      </form>
    </div>
  );
}
