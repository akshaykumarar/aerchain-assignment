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
import { AlertTriangle, ArrowDown, CheckCircle2, Download, Send, Sparkles, Terminal } from "lucide-react";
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
  };
  needs_clarification?: boolean;
  follow_up_questions?: string[];
  verified_numbers?: {
    total_checked?: number;
    verified_count?: number;
    unverified_numbers?: string[];
    all_verified?: boolean;
  };
}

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

export function AnalystView({ rfxId, compact = false }: { rfxId: string; compact?: boolean }) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AnalystMessage[]>([]);
  const [input, setInput] = useState("");
  const [loadingSession, setLoadingSession] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [unreadCount, setUnreadCount] = useState(0);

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

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: compact ? 12 : 16 }}>
      <div className="section-card" style={{ background: "#010120", color: "#ffffff", borderColor: "var(--hairline-dark)", padding: compact ? "14px 16px" : undefined }}>
        <div className="eyebrow" style={{ color: "#c8f6f9" }}>Grounded Analyst · Live PostgreSQL Read-Only Views</div>
        <div style={{ fontSize: compact ? 12.5 : 14, color: "rgba(255,255,255,0.8)", marginTop: 4 }}>
          Evaluates TCO, historical reliability, qualification gaps, and asks follow-ups when your goal needs clarification.
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
          {STARTER_PROMPTS.slice(0, compact ? 3 : 4).map((p) => (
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
