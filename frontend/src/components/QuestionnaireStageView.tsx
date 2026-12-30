import { useCallback, useEffect, useState } from "react";
import { ArrowDown, ArrowRight, ArrowUp, CheckCircle2, Download, Plus, RotateCcw, Trash2 } from "lucide-react";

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
  onContinueToSuppliers: () => void;
}) {
  const [questions, setQuestions] = useState<QuestionRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [cat, setCat] = useState("Commercial & Tax");
  const [text, setText] = useState("");
  const [mandatory, setMandatory] = useState(false);
  const [attach, setAttach] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const flash = (msg: string) => {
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
      }
    } finally {
      setLoading(false);
    }
  }, [rfxId]);

  useEffect(() => {
    void load();
  }, [load]);

  const addQuestion = async () => {
    if (!text.trim()) return;
    await fetch(`/api/rfx/${rfxId}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: cat.trim() || "General",
        question_text: text.trim(),
        is_mandatory: mandatory,
        requires_attachment: attach,
      }),
    });
    setText("");
    setMandatory(false);
    setAttach(false);
    await load();
    flash("Question added and synced to the downloadable Excel template.");
  };

  const toggleField = async (qid: string, field: "is_mandatory" | "requires_attachment", value: boolean) => {
    await fetch(`/api/rfx/${rfxId}/questions/${qid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [field]: value }),
    });
    await load();
  };

  const updateText = async (qid: string, newText: string) => {
    if (!newText.trim()) return;
    await fetch(`/api/rfx/${rfxId}/questions/${qid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question_text: newText.trim() }),
    });
    await load();
    flash("Question updated.");
  };

  const deleteQuestion = async (qid: string) => {
    await fetch(`/api/rfx/${rfxId}/questions/${qid}`, { method: "DELETE" });
    await load();
    flash("Question removed.");
  };

  const move = async (idx: number, dir: -1 | 1) => {
    const arr = [...questions];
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

  const resetDefaults = async () => {
    await fetch(`/api/rfx/${rfxId}/questions/reset-defaults`, { method: "POST" });
    await load();
    flash("Reset to the 10 org-default questionnaire questions.");
  };

  const mandatoryCount = questions.filter((q) => q.is_mandatory).length;
  const proofCount = questions.filter((q) => q.requires_attachment).length;

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="section-card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
        <div>
          <div className="eyebrow" style={{ color: "#2e2689" }}>Stage 2 of 6 · {displayRef || "RFx"} Qualification &amp; Standards</div>
          <h2 style={{ margin: "4px 0 4px", fontSize: 22, fontWeight: 500 }}>Vendor Questionnaire &amp; Standard Excel Template</h2>
          <div className="mono" style={{ fontSize: 11.5, color: "var(--body-muted)" }}>
            {questions.length} total questions · {mandatoryCount} mandatory gates · {proofCount} requiring proof attachment · synced live to .xlsx template
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn-outline" onClick={() => void resetDefaults()}>
            <RotateCcw size={12} /> Reset Org Defaults
          </button>
          <a
            className="btn-outline"
            href={`/api/rfx/${rfxId}/template.xlsx`}
            style={{ textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 5 }}
          >
            <Download size={12} /> Download Excel Template (.xlsx)
          </a>
          <button className="btn-primary" onClick={onContinueToSuppliers}>
            Next: Suppliers &amp; Invites <ArrowRight size={12} />
          </button>
        </div>
      </div>

      {toast && (
        <div className="mono" style={{ fontSize: 11.5, color: "#065f46", background: "#e4fbf7", border: "1px solid #99f6e4", padding: "8px 12px", borderRadius: 4 }}>
          <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} />
          {toast}
        </div>
      )}

      {/* Add new custom question */}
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

      {/* Questions list */}
      <div className="section-card" style={{ display: "grid", gap: 8 }}>
        {loading && <div className="mono" style={{ fontSize: 12, color: "var(--body-muted)" }}>Loading questionnaire…</div>}
        {!loading && questions.length === 0 && (
          <div style={{ padding: 24, textAlign: "center", color: "var(--body-muted)", fontSize: 13 }}>
            No questions configured yet. Click <strong>Reset Org Defaults</strong> to load the 10 standard questions or add custom ones above.
          </div>
        )}
        {questions.map((q, idx) => (
          <QuestionItemCard
            key={q.id}
            q={q}
            idx={idx}
            total={questions.length}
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
  onToggle,
  onSaveText,
  onMove,
  onDelete,
}: {
  q: QuestionRow;
  idx: number;
  total: number;
  onToggle: (qid: string, field: "is_mandatory" | "requires_attachment", value: boolean) => Promise<void>;
  onSaveText: (qid: string, text: string) => Promise<void>;
  onMove: (idx: number, dir: -1 | 1) => Promise<void>;
  onDelete: (qid: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(q.question_text);

  return (
    <div style={{ border: "1px solid var(--hairline)", borderRadius: 4, padding: 12, display: "flex", justifyContent: "space-between", gap: 14, alignItems: "flex-start" }}>
      <div style={{ flex: 1 }}>
        <div className="mono" style={{ fontSize: 10.5, color: "#2e2689", display: "flex", gap: 8, alignItems: "center" }}>
          <strong>Q{q.q_num}</strong>
          <span>{q.category}</span>
          {q.required_cert_type && (
            <span style={{ background: "#f4f4f5", padding: "1px 5px", borderRadius: 3 }}>Proof: {q.required_cert_type}</span>
          )}
        </div>
        {editing ? (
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
            <button
              onClick={() => setEditing(true)}
              style={{ background: "transparent", border: "none", color: "#2e2689", fontSize: 11, cursor: "pointer", textDecoration: "underline", padding: 0 }}
            >
              Edit
            </button>
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 6, flexShrink: 0, alignItems: "flex-end", fontSize: 11.5 }}>
        <div style={{ display: "flex", gap: 10 }}>
          <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={q.is_mandatory} onChange={(e) => void onToggle(q.id, "is_mandatory", e.target.checked)} />
            Mandatory
          </label>
          <label style={{ display: "flex", gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={q.requires_attachment} onChange={(e) => void onToggle(q.id, "requires_attachment", e.target.checked)} />
            Proof
          </label>
        </div>
        <div style={{ display: "flex", gap: 4 }}>
          <button className="btn-outline" style={{ padding: "3px 6px" }} disabled={idx === 0} onClick={() => void onMove(idx, -1)} title="Move up"><ArrowUp size={11} /></button>
          <button className="btn-outline" style={{ padding: "3px 6px" }} disabled={idx === total - 1} onClick={() => void onMove(idx, 1)} title="Move down"><ArrowDown size={11} /></button>
          <button className="btn-outline" style={{ padding: "3px 6px", color: "#991b1b" }} onClick={() => void onDelete(q.id)} title="Remove question"><Trash2 size={11} /></button>
        </div>
      </div>
    </div>
  );
}
