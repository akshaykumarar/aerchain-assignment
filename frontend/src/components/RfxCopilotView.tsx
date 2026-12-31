import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Download, Lock, Plus, RotateCcw, Send, Sparkles, Trash2, ArrowUp, ArrowDown } from "lucide-react";
import { InlineSpinner, LoadingBanner, SkeletonCard } from "./LoadingState";

interface RfxFull {
  rfx: {
    id: string;
    rfx_number?: number;
    display_ref?: string;
    rfx_code: string;
    title: string;
    status: string;
    approved_at?: string | null;
    questionnaire_locked_at?: string | null;
    questionnaire_locked_by?: string | null;
    current_version_num: number;
    delivery_location: string;
    incoterm_freight_basis: string;
    tax_treatment: string;
    payment_terms: string;
    validity_days: number;
    contract_duration_months: number;
  };
  lines: {
    id: string;
    line_number: number;
    item_code: string;
    description: string;
    item_kind?: string;
    ply: number | null;
    length_mm: string | null;
    width_mm: string | null;
    height_mm: string | null;
    thickness_mm?: string | null;
    dimension_spec?: string;
    flute_type: string;
    gsm_label: string;
    print_spec: string;
    nominal_weight_kg: string | null;
    annual_qty: string;
    uom?: string;
  }[];
  questions: {
    id: string;
    q_num: number;
    category: string;
    question_text: string;
    is_mandatory: boolean;
    requires_attachment: boolean;
    required_cert_type: string | null;
  }[];
  versions: { version_num: number; change_note: string; approved_at: string | null }[];
}

interface ChatTurn {
  role: "user" | "assistant";
  text: string;
  questions?: { topic: string; question: string; why_material: string }[];
  ready?: boolean;
  model_id?: string;
}

export function RfxCopilotView({
  rfxId,
  onApproved,
  onProceedToQuestionnaire,
}: {
  rfxId: string;
  onApproved: () => Promise<void>;
  onProceedToQuestionnaire?: () => void;
}) {
  const [full, setFull] = useState<RfxFull | null>(null);
  const [rightTab, setRightTab] = useState<"terms" | "lines" | "questions">("terms");
  const [termsDraft, setTermsDraft] = useState<Record<string, string>>({});
  const [chat, setChat] = useState<ChatTurn[]>([
    {
      role: "assistant",
      text: "Describe your packaging requirement or ask me to audit the current RFx for missing information that materially affects vendor quote comparability (GSM, box weights, delivery location, freight basis, GST treatment, payment terms).",
    },
  ]);
  const [msgInput, setMsgInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saveNote, setSaveNote] = useState<string | null>(null);
  const [newQCat, setNewQCat] = useState("Commercial & Terms");
  const [newQText, setNewQText] = useState("");
  const [newQMand, setNewQMand] = useState(false);
  const [newQAttach, setNewQAttach] = useState(false);

  const isLocked = Boolean(full?.rfx.questionnaire_locked_at);
  const setupDone = Boolean(
    full &&
      full.lines.length >= 1 &&
      (full.rfx.approved_at ||
        full.rfx.status === "approved" ||
        full.rfx.status === "awarded" ||
        full.rfx.status === "closed")
  );

  const addQuestion = async () => {
    if (!newQText.trim() || isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: newQCat.trim() || "General",
        question_text: newQText.trim(),
        is_mandatory: newQMand,
        requires_attachment: newQAttach,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      setSaveNote(err?.detail || "Questionnaire is locked.");
      return;
    }
    setNewQText("");
    setNewQMand(false);
    setNewQAttach(false);
    setSaveNote("Added questionnaire question.");
    await load();
  };

  const deleteQuestion = async (qid: string) => {
    if (isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions/${qid}`, { method: "DELETE" });
    if (!res.ok) {
      const err = await res.json().catch(() => null);
      setSaveNote(err?.detail || "Questionnaire is locked.");
      return;
    }
    setSaveNote("Question removed (soft-deleted).");
    await load();
  };

  const moveQuestion = async (idx: number, dir: -1 | 1) => {
    if (!full || isLocked) return;
    const arr = [...full.questions];
    const swap = idx + dir;
    if (swap < 0 || swap >= arr.length) return;
    const tmp = arr[idx];
    arr[idx] = arr[swap];
    arr[swap] = tmp;
    await fetch(`/api/rfx/${rfxId}/questions/reorder`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ordered_question_ids: arr.map((q) => q.id) }),
    });
    await load();
  };

  const resetQuestions = async () => {
    if (isLocked) return;
    const resetRes = await fetch(`/api/rfx/${rfxId}/questions/reset-defaults`, { method: "POST" });
    if (!resetRes.ok) {
      const err = await resetRes.json().catch(() => null);
      setSaveNote(err?.detail || "Questionnaire is locked.");
      return;
    }
    const rows = await resetRes.json().catch(() => []);
    setSaveNote(`Questionnaire reset to ${Array.isArray(rows) ? rows.length : "org"} default question(s).`);
    await load();
  };

  const load = async (initial = false) => {
    if (initial) setLoading(true);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/full`);
      const data: RfxFull = await res.json();
      setFull(data);
      setTermsDraft({
        title: data.rfx.title,
        delivery_location: data.rfx.delivery_location,
        incoterm_freight_basis: data.rfx.incoterm_freight_basis,
        tax_treatment: data.rfx.tax_treatment,
        payment_terms: data.rfx.payment_terms,
      });
    } finally {
      if (initial) setLoading(false);
    }
  };

  useEffect(() => {
    void load(true);
  }, [rfxId]);

  const sendChat = async (text: string) => {
    if (!text.trim() || busy) return;
    setChat((prev) => [...prev, { role: "user", text }]);
    setMsgInput("");
    setBusy(true);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/copilot/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });
      const out = await res.json();
      setChat((prev) => [
        ...prev,
        {
          role: "assistant",
          text: out.assistant_reply,
          questions: out.material_missing_questions,
          ready: out.ready_to_approve,
          model_id: out.model_id,
        },
      ]);
    } finally {
      setBusy(false);
    }
  };

  const saveTerms = async () => {
    await fetch(`/api/rfx/${rfxId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(termsDraft),
    });
    setSaveNote("Commercial terms saved to PostgreSQL.");
    await load();
  };

  const toggleQuestion = async (qid: string, field: "is_mandatory" | "requires_attachment", nextVal: boolean) => {
    await fetch(`/api/rfx/${rfxId}/questions/${qid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [field]: nextVal }),
    });
    await load();
  };

  const handleApprove = async () => {
    if (!full || full.lines.length === 0) {
      setSaveNote("Add at least 1 RFx line item before completing Setup.");
      return;
    }
    const res = await fetch(`/api/rfx/${rfxId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ change_note: "Setup completed & approved via Stage 1 Setup" }),
    });
    const out = await res.json();
    setSaveNote(`RFx approved & locked as version v${out.version_num} (immutable decision ${out.decision_id.slice(0, 8)}…).`);
    await load();
    await onApproved();
  };

  if (loading && !full) {
    return (
      <div style={{ display: "grid", gap: 14 }}>
        <LoadingBanner label="Loading RFx Setup" detail="Fetching commercial terms, line items, questionnaire & snapshot versions…" />
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 14 }}>
          <SkeletonCard rows={5} />
          <SkeletonCard rows={6} />
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(340px, 0.95fr) minmax(420px, 1.35fr)", gap: 14, alignItems: "start" }}>
      {/* Left: Conversational RFx Co-pilot */}
      <div className="section-card" style={{ display: "flex", flexDirection: "column", gap: 12, minHeight: "68vh" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span className="eyebrow" style={{ color: "#2e2689" }}>
            <Sparkles size={11} style={{ marginRight: 4, verticalAlign: "-1px" }} />
            RFx Co-pilot (OpenAI)
          </span>
          <button
            className="btn-outline"
            onClick={() => void sendChat("Audit this RFx for any missing specs or terms that materially affect quote comparability.")}
            disabled={busy}
          >
            Audit Missing Info
          </button>
        </div>

        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 10, maxHeight: "52vh", overflowY: "auto" }}>
          {chat.map((t, i) => (
            <div
              key={i}
              style={{
                background: t.role === "user" ? "#f4f4f5" : "#f8fafc",
                borderLeft: t.role === "user" ? "3px solid #000000" : "3px solid #bdbbff",
                padding: "10px 12px",
                borderRadius: 4,
                fontSize: 13,
              }}
            >
              <div className="eyebrow" style={{ fontSize: 9.5, color: "var(--body-muted)", marginBottom: 4 }}>
                {t.role === "user" ? "Buyer" : `Co-pilot${t.model_id ? ` · ${t.model_id}` : ""}`}
              </div>
              <div>{t.text}</div>
              {t.questions && t.questions.length > 0 && (
                <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
                  {t.questions.map((q, qi) => (
                    <div key={qi} style={{ background: "#fff6e0", border: "1px solid #fcd34d", padding: "6px 8px", borderRadius: 4, fontSize: 12 }}>
                      <strong className="mono" style={{ fontSize: 10.5, color: "#854d0e" }}>{q.topic}:</strong>{" "}
                      {q.question}
                      <div style={{ fontSize: 11, color: "#78350f", marginTop: 2 }}>Why material: {q.why_material}</div>
                    </div>
                  ))}
                </div>
              )}
              {t.ready && (
                <div className="status-pill buyer_confirmed" style={{ marginTop: 8 }}>
                  <CheckCircle2 size={10} /> Ready for buyer approval
                </div>
              )}
            </div>
          ))}
          {busy && <LoadingBanner label="Checking Comparability Gaps" detail="Auditing RFx terms, specs & weights via OpenAI…" />}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendChat(msgInput);
          }}
          style={{ display: "flex", gap: 8 }}
        >
          <input
            type="text"
            value={msgInput}
            onChange={(e) => setMsgInput(e.target.value)}
            placeholder="Describe requirement or ask a scoping question…"
            style={{ flex: 1, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }}
          />
          <button className="btn-primary" type="submit" disabled={busy || !msgInput.trim()}>
            {busy ? <InlineSpinner size={12} /> : <Send size={12} />} {busy ? "Auditing…" : "Send"}
          </button>
        </form>
      </div>

      {/* Right: Editable Structured RFx */}
      <div className="section-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <div>
            <div className="eyebrow" style={{ color: "var(--body-muted)" }}>
              {full?.rfx.display_ref || full?.rfx.rfx_code} · v{full?.rfx.current_version_num ?? 1} · {full?.rfx.status.toUpperCase()}
            </div>
            <div style={{ fontWeight: 500, fontSize: 16 }}>Editable Structured RFx</div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <a
              className="btn-outline"
              href={`/api/rfx/${rfxId}/template.xlsx`}
              style={{ textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 5 }}
            >
              <Download size={12} /> Vendor Excel Template
            </a>
            {setupDone && onProceedToQuestionnaire ? (
              <button className="btn-primary" onClick={onProceedToQuestionnaire}>
                Next: {isLocked ? "View Questionnaire (Read-Only)" : "Questionnaire"} <ArrowRight size={12} />
              </button>
            ) : (
              <button
                className="btn-primary"
                disabled={!full || full.lines.length === 0}
                title={full && full.lines.length === 0 ? "At least 1 RFx line item is required to complete setup." : undefined}
                onClick={() => void handleApprove()}
              >
                <Lock size={12} /> Complete Setup &amp; Next: Questionnaire
              </button>
            )}
          </div>
        </div>

        {saveNote && <div className="mono" style={{ fontSize: 11, color: "#065f46", background: "#e4fbf7", padding: "6px 8px", borderRadius: 4 }}>{saveNote}</div>}

        <div className="toggle-rail" style={{ alignSelf: "flex-start" }}>
          <button className={`toggle-pill ${rightTab === "terms" ? "active" : ""}`} onClick={() => setRightTab("terms")}>Commercial Terms</button>
          <button className={`toggle-pill ${rightTab === "lines" ? "active" : ""}`} onClick={() => setRightTab("lines")}>Line Items ({full?.lines.length ?? 0})</button>
          <button className={`toggle-pill ${rightTab === "questions" ? "active" : ""}`} onClick={() => setRightTab("questions")}>Questionnaire ({full?.questions.length ?? 0})</button>
        </div>

        {full && rightTab === "terms" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {[
              ["title", "RFx Title"],
              ["delivery_location", "Delivery Location"],
              ["incoterm_freight_basis", "Freight / Incoterm Basis"],
              ["tax_treatment", "Tax / GST Treatment"],
              ["payment_terms", "Payment Terms"],
            ].map(([key, label]) => (
              <label key={key} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="eyebrow" style={{ color: "var(--body-muted)" }}>{label}</span>
                <input
                  type="text"
                  value={termsDraft[key] || ""}
                  onChange={(e) => setTermsDraft((prev) => ({ ...prev, [key]: e.target.value }))}
                  style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }}
                />
              </label>
            ))}
            <button className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => void saveTerms()}>
              Save Commercial Terms
            </button>
            {full.versions.length > 0 && (
              <div className="mono" style={{ fontSize: 10.5, color: "var(--body-muted)", marginTop: 6 }}>
                Snapshots: {full.versions.map((v) => `v${v.version_num}`).join(" · ")}
              </div>
            )}
          </div>
        )}

        {full && rightTab === "lines" && (
          <div className="grid-shell" style={{ maxHeight: "55vh", overflowY: "auto" }}>
            <table className="comp-grid" style={{ fontSize: 11.5 }}>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Description</th>
                  <th>Spec</th>
                  <th>Wt (kg)</th>
                  <th>Annual Qty</th>
                </tr>
              </thead>
              <tbody>
                {full.lines.map((l) => {
                  const isBox = !l.item_kind || l.item_kind === "corrugated_box";
                  const specLabel =
                    isBox && l.length_mm && l.width_mm && l.height_mm
                      ? `${l.ply}P ${l.flute_type} · ${Number(l.length_mm)}×${Number(l.width_mm)}×${Number(l.height_mm)} mm · ${l.gsm_label}`
                      : l.dimension_spec || (l.thickness_mm ? `${Number(l.thickness_mm)} mm thickness` : l.uom || "unit");
                  return (
                  <tr key={l.id}>
                    <td className="mono">{l.line_number}</td>
                    <td><strong>{l.description}</strong></td>
                    <td className="mono" style={{ fontSize: 10 }}>{specLabel}</td>
                    <td className="mono">
                      {!isBox ? <span style={{ color: "var(--body-muted)" }}>— ({l.uom || "unit"})</span> : l.nominal_weight_kg ?? <span style={{ color: "#9a3412" }}>RSC est.</span>}
                    </td>
                    <td className="mono">{Number(l.annual_qty).toLocaleString("en-IN")} {l.uom && l.uom !== "piece" ? l.uom : ""}</td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {full && rightTab === "questions" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8, maxHeight: "58vh", overflowY: "auto" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span className="mono" style={{ fontSize: 10.5, color: isLocked ? "#9a3412" : "var(--body-muted)" }}>
                {isLocked
                  ? "Locked (Read-Only) — Suppliers & Invites has started."
                  : "Synced directly to the downloadable Vendor Excel Template (.xlsx)"}
              </span>
              {!isLocked && (
                <button className="btn-outline" style={{ padding: "4px 8px", fontSize: 11 }} onClick={() => void resetQuestions()}>
                  <RotateCcw size={11} /> Reset to Org Defaults
                </button>
              )}
            </div>
            {!isLocked && (
              <div style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: 8, background: "#f8fafc", display: "grid", gap: 6 }}>
                <div style={{ display: "grid", gridTemplateColumns: "150px 1fr", gap: 6 }}>
                  <input value={newQCat} onChange={(e) => setNewQCat(e.target.value)} placeholder="Category" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
                  <input value={newQText} onChange={(e) => setNewQText(e.target.value)} placeholder="Add a custom question (e.g., Confirm interstate toll liability or palletization specs)…" style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 12 }} />
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <div style={{ display: "flex", gap: 12, fontSize: 11.5 }}>
                    <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
                      <input type="checkbox" checked={newQMand} onChange={(e) => setNewQMand(e.target.checked)} /> Mandatory
                    </label>
                    <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
                      <input type="checkbox" checked={newQAttach} onChange={(e) => setNewQAttach(e.target.checked)} /> Requires proof doc
                    </label>
                  </div>
                  <button className="btn-primary" style={{ padding: "4px 10px", fontSize: 11.5 }} disabled={!newQText.trim()} onClick={() => void addQuestion()}>
                    <Plus size={11} /> Add Question
                  </button>
                </div>
              </div>
            )}
            {full.questions.map((q, idx) => (
              <div key={q.id} style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: 10, display: "flex", justifyContent: "space-between", gap: 10, background: isLocked ? "#fafafa" : "#ffffff" }}>
                <div style={{ flex: 1 }}>
                  <div className="mono" style={{ fontSize: 10.5, color: "#2e2689" }}>Q{q.q_num} · {q.category}</div>
                  <div style={{ fontSize: 12.5, marginTop: 2 }}>{q.question_text}</div>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 4, flexShrink: 0, fontSize: 11, alignItems: "flex-end" }}>
                  <div style={{ display: "flex", gap: 8, opacity: isLocked ? 0.75 : 1 }}>
                    <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
                      <input type="checkbox" checked={q.is_mandatory} disabled={isLocked} onChange={(e) => void toggleQuestion(q.id, "is_mandatory", e.target.checked)} />
                      Mandatory
                    </label>
                    <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
                      <input type="checkbox" checked={q.requires_attachment} disabled={isLocked} onChange={(e) => void toggleQuestion(q.id, "requires_attachment", e.target.checked)} />
                      Proof doc
                    </label>
                  </div>
                  {!isLocked && (
                    <div style={{ display: "flex", gap: 4 }}>
                      <button className="btn-outline" style={{ padding: "2px 5px" }} disabled={idx === 0} onClick={() => void moveQuestion(idx, -1)} title="Move up"><ArrowUp size={11} /></button>
                      <button className="btn-outline" style={{ padding: "2px 5px" }} disabled={idx === full.questions.length - 1} onClick={() => void moveQuestion(idx, 1)} title="Move down"><ArrowDown size={11} /></button>
                      <button className="btn-outline" style={{ padding: "2px 5px", color: "#991b1b" }} onClick={() => void deleteQuestion(q.id)} title="Delete question"><Trash2 size={11} /></button>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {full.questions.length === 0 && (
              <div style={{ padding: 14, textAlign: "center", fontSize: 12.5, color: "var(--body-muted)" }}>
                No questions yet — click “Reset to Org Defaults” or add a custom question above.
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
