import { useCallback, useEffect, useState } from "react";
import { ArrowDown, ArrowRight, ArrowUp, CheckCircle2, Download, Loader2, Lock, Plus, RotateCcw, Trash2 } from "lucide-react";
import { SkeletonCard } from "./LoadingState";

interface QuestionRow {
  id: string;
  q_num: number;
  category: string;
  question_text: string;
  is_mandatory: boolean;
  requires_attachment: boolean;
  required_cert_type: string | null;
}

export function QuestionnaireStageView({
  rfxId,
  displayRef,
  onContinueToSuppliers,
}: {
  rfxId: string;
  displayRef?: string;
  onContinueToSuppliers: (message?: string) => Promise<void> | void;
}) {
  const [questions, setQuestions] = useState<QuestionRow[]>([]);
  const [lockedAt, setLockedAt] = useState<string | null>(null);
  const [lockedBy, setLockedBy] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [locking, setLocking] = useState(false);
  const [cat, setCat] = useState("Commercial & Tax");
  const [text, setText] = useState("");
  const [mandatory, setMandatory] = useState(false);
  const [attach, setAttach] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const isLocked = Boolean(lockedAt);

  const flash = (msg: string) => {
    setErrMsg(null);
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/full`);
      if (res.ok) {
        const data = await res.json();
        setQuestions(data.questions || []);
        setLockedAt(data.rfx?.questionnaire_locked_at || null);
        setLockedBy(data.rfx?.questionnaire_locked_by || null);
      }
    } finally {
      setLoading(false);
    }
  }, [rfxId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleApiError = async (res: Response) => {
    const body = await res.json().catch(() => null);
    setErrMsg(body?.detail || `Request failed (${res.status}).`);
    await load();
  };

  const addQuestion = async () => {
    if (!text.trim() || isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: cat.trim() || "General",
        question_text: text.trim(),
        is_mandatory: mandatory,
        requires_attachment: attach,
      }),
    });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    setText("");
    setMandatory(false);
    setAttach(false);
    await load();
    flash("Question added and synced to the downloadable Excel template.");
  };

  const toggleField = async (qid: string, field: "is_mandatory" | "requires_attachment", value: boolean) => {
    if (isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions/${qid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [field]: value }),
    });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    await load();
  };

  const updateText = async (qid: string, newText: string) => {
    if (!newText.trim() || isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions/${qid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question_text: newText.trim() }),
    });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    await load();
    flash("Question updated.");
  };

  const deleteQuestion = async (qid: string) => {
    if (isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions/${qid}`, { method: "DELETE" });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    await load();
    flash("Question removed.");
  };

  const move = async (idx: number, dir: -1 | 1) => {
    if (isLocked) return;
    const arr = [...questions];
    const swap = idx + dir;
    if (swap < 0 || swap >= arr.length) return;
    const tmp = arr[idx];
    arr[idx] = arr[swap];
    arr[swap] = tmp;
    const res = await fetch(`/api/rfx/${rfxId}/questions/reorder`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ordered_question_ids: arr.map((q) => q.id) }),
    });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    await load();
  };

  const resetDefaults = async () => {
    if (isLocked) return;
    const res = await fetch(`/api/rfx/${rfxId}/questions/reset-defaults`, { method: "POST" });
    if (!res.ok) {
      await handleApiError(res);
      return;
    }
    const rows = await res.json().catch(() => []);
    await load();
    flash(`Reset to ${Array.isArray(rows) ? rows.length : "org"} default questionnaire question(s).`);
  };

  const handleLockAndContinue = async () => {
    if (isLocked) {
      await onContinueToSuppliers();
      return;
    }
    setLocking(true);
    setErrMsg(null);
    try {
      const res = await fetch(`/api/rfx/${rfxId}/questionnaire/lock-and-invite`, {
        method: "POST",
      });
      if (!res.ok) {
        await handleApiError(res);
        return;
      }
      const out = await res.json();
      setLockedAt(out.questionnaire_locked_at || new Date().toISOString());
      setLockedBy(out.questionnaire_locked_by || "buyer");
      const n = Number(out.emails_created_count || 0);
      await onContinueToSuppliers(
        n > 0
          ? `Questionnaire locked (read-only). Generated ${n} stubbed Outbox invite email(s).`
          : "Questionnaire locked (read-only). Invite suppliers below to auto-generate Outbox emails."
      );
    } finally {
      setLocking(false);
    }
  };

  const mandatoryCount = questions.filter((q) => q.is_mandatory).length;
  const proofCount = questions.filter((q) => q.requires_attachment).length;

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="section-card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <div>
          <div className="eyebrow" style={{ color: isLocked ? "#9a3412" : "#2e2689", display: "inline-flex", alignItems: "center", gap: 5 }}>
            {isLocked && <Lock size={11} />}
            Stage 2 of 6 · {displayRef || "RFx"} {isLocked ? "Questionnaire (Locked · Read-Only)" : "Qualification & Standards"}
          </div>
          <h2 style={{ margin: "4px 0 4px", fontSize: 22, fontWeight: 500 }}>
            Vendor Questionnaire &amp; Standard Excel Template
          </h2>
          <div className="mono" style={{ fontSize: 11.5, color: "var(--body-muted)" }}>
            {questions.length} total questions · {mandatoryCount} mandatory gates · {proofCount} requiring proof attachment · synced live to .xlsx template
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {!isLocked && (
            <button className="btn-outline" onClick={() => void resetDefaults()} disabled={locking}>
              <RotateCcw size={12} /> Reset Org Defaults
            </button>
          )}
          <a
            className="btn-outline"
            href={`/api/rfx/${rfxId}/template.xlsx`}
            style={{ textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 5 }}
          >
            <Download size={12} /> Download Excel Template (.xlsx)
          </a>
          <button
            className="btn-primary"
            disabled={locking || loading}
            onClick={() => void handleLockAndContinue()}
            title={isLocked ? "View Suppliers & Outbox emails" : "Locks questionnaire permanently and generates Outbox invite emails"}
          >
            {locking ? (
              <>
                <Loader2 size={12} className="spin" /> Locking &amp; Preparing Invites…
              </>
            ) : isLocked ? (
              <>
                View Suppliers &amp; Invites <ArrowRight size={12} />
              </>
            ) : (
              <>
                <Lock size={12} /> Lock &amp; Suppliers &amp; Invites <ArrowRight size={12} />
              </>
            )}
          </button>
        </div>
      </div>

      {isLocked && (
        <div
          className="section-card"
          style={{
            background: "#fff6e0",
            borderColor: "#f59e0b",
            display: "flex",
            gap: 10,
            alignItems: "center",
          }}
        >
          <Lock size={16} color="#9a3412" style={{ flexShrink: 0 }} />
          <div style={{ fontSize: 12.5, color: "#78350f" }}>
            <strong>Questionnaire Locked (Read-Only).</strong> Locked{" "}
            {lockedAt ? new Date(lockedAt).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}
            {lockedBy ? ` by ${lockedBy}` : ""}. Because Suppliers &amp; Invites has started for {displayRef || "this RFx"}, no further edits, additions, reordering, or deletions are permitted (enforced by backend API).
          </div>
        </div>
      )}

      {toast && (
        <div className="mono" style={{ fontSize: 11.5, color: "#065f46", background: "#e4fbf7", border: "1px solid #99f6e4", padding: "8px 12px", borderRadius: 4 }}>
          <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} />
          {toast}
        </div>
      )}

      {errMsg && (
        <div className="mono" style={{ fontSize: 11.5, color: "#991b1b", background: "#fee2e2", border: "1px solid #fca5a5", padding: "8px 12px", borderRadius: 4 }}>
          {errMsg}
        </div>
      )}

      {/* Add new custom question (hidden once locked) */}
      {!isLocked && (
        <div className="section-card" style={{ background: "#f8fafc", display: "grid", gap: 8 }}>
          <div className="eyebrow" style={{ color: "var(--body-muted)" }}>Add Custom Question</div>
          <div style={{ display: "grid", gridTemplateColumns: "200px 1fr", gap: 8 }}>
            <input
              value={cat}
              onChange={(e) => setCat(e.target.value)}
              placeholder="Category (e.g. Logistics)"
              style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }}
            />
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Write a clear qualification or commercial question (e.g., Confirm who bears highway tolls and transit insurance)…"
              style={{ border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "8px 10px", fontSize: 13 }}
            />
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", gap: 14, fontSize: 12.5 }}>
              <label style={{ display: "flex", gap: 5, alignItems: "center" }}>
                <input type="checkbox" checked={mandatory} onChange={(e) => setMandatory(e.target.checked)} />
                Mandatory qualification gate
              </label>
              <label style={{ display: "flex", gap: 5, alignItems: "center" }}>
                <input type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} />
                Requires certificate / proof attachment
              </label>
            </div>
            <button className="btn-primary" disabled={!text.trim()} onClick={() => void addQuestion()}>
              <Plus size={12} /> Add Question
            </button>
          </div>
        </div>
      )}

      {/* Questions list */}
      <div className="section-card" style={{ display: "grid", gap: 8 }}>
        {loading && (
          <div style={{ display: "grid", gap: 8 }}>
            <SkeletonCard rows={2} />
            <SkeletonCard rows={2} />
            <SkeletonCard rows={2} />
          </div>
        )}
        {!loading && questions.length === 0 && (
          <div style={{ padding: 24, textAlign: "center", color: "var(--body-muted)", fontSize: 13 }}>
            {isLocked
              ? "No questions were configured before locking."
              : <>No questions configured yet. Click <strong>Reset Org Defaults</strong> to load the 10 standard questions or add custom ones above.</>}
          </div>
        )}
        {questions.map((q, idx) => (
          <QuestionItemCard
            key={q.id}
            q={q}
            idx={idx}
            total={questions.length}
            locked={isLocked}
            onToggle={toggleField}
            onSaveText={updateText}
            onMove={move}
            onDelete={deleteQuestion}
          />
        ))}
      </div>
    </div>
  );
}

function QuestionItemCard({
  q,
  idx,
  total,
  locked,
  onToggle,
  onSaveText,
  onMove,
  onDelete,
}: {
  q: QuestionRow;
  idx: number;
  total: number;
  locked: boolean;
  onToggle: (qid: string, field: "is_mandatory" | "requires_attachment", value: boolean) => Promise<void>;
  onSaveText: (qid: string, text: string) => Promise<void>;
  onMove: (idx: number, dir: -1 | 1) => Promise<void>;
  onDelete: (qid: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(q.question_text);

  return (
    <div
      style={{
        border: "1px solid var(--hairline)",
        borderRadius: 4,
        padding: 12,
        display: "flex",
        justifyContent: "space-between",
        gap: 14,
        alignItems: "flex-start",
        background: locked ? "#fafafa" : "#ffffff",
      }}
    >
      <div style={{ flex: 1 }}>
        <div className="mono" style={{ fontSize: 10.5, color: "#2e2689", display: "flex", gap: 8, alignItems: "center" }}>
          <strong>Q{q.q_num}</strong>
          <span>{q.category}</span>
          {q.required_cert_type && (
            <span style={{ background: "#f4f4f5", padding: "1px 5px", borderRadius: 3 }}>Proof: {q.required_cert_type}</span>
          )}
        </div>
        {!locked && editing ? (
          <div style={{ display: "flex", gap: 6, marginTop: 6 }}>
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              style={{ flex: 1, border: "1px solid var(--hairline-strong)", borderRadius: 4, padding: "6px 8px", fontSize: 13 }}
            />
            <button
              className="btn-primary"
              style={{ padding: "5px 10px", fontSize: 11.5 }}
              onClick={async () => {
                await onSaveText(q.id, draft);
                setEditing(false);
              }}
            >
              Save
            </button>
            <button className="btn-outline" style={{ padding: "5px 8px", fontSize: 11.5 }} onClick={() => { setDraft(q.question_text); setEditing(false); }}>
              Cancel
            </button>
          </div>
        ) : (
          <div style={{ fontSize: 13.5, marginTop: 4, lineHeight: 1.45 }}>
            {q.question_text}{" "}
            {!locked && (
              <button
                onClick={() => setEditing(true)}
                style={{ background: "transparent", border: "none", color: "#2e2689", fontSize: 11, cursor: "pointer", textDecoration: "underline", padding: 0 }}
              >
                Edit
              </button>
            )}
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 6, flexShrink: 0, alignItems: "flex-end", fontSize: 11.5 }}>
        <div style={{ display: "flex", gap: 10, opacity: locked ? 0.78 : 1 }}>
          <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={q.is_mandatory} disabled={locked} onChange={(e) => void onToggle(q.id, "is_mandatory", e.target.checked)} />
            Mandatory
          </label>
          <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={q.requires_attachment} disabled={locked} onChange={(e) => void onToggle(q.id, "requires_attachment", e.target.checked)} />
            Proof
          </label>
        </div>
        {!locked && (
          <div style={{ display: "flex", gap: 4 }}>
            <button className="btn-outline" style={{ padding: "3px 6px" }} disabled={idx === 0} onClick={() => void onMove(idx, -1)} title="Move up"><ArrowUp size={11} /></button>
            <button className="btn-outline" style={{ padding: "3px 6px" }} disabled={idx === total - 1} onClick={() => void onMove(idx, 1)} title="Move down"><ArrowDown size={11} /></button>
            <button className="btn-outline" style={{ padding: "3px 6px", color: "#991b1b" }} onClick={() => void onDelete(q.id)} title="Remove question"><Trash2 size={11} /></button>
          </div>
        )}
      </div>
    </div>
  );
}
