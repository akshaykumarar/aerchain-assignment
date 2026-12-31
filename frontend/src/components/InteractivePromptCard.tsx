import { useState } from "react";
import { Check, Upload } from "lucide-react";

export interface InteractivePromptOption {
  label: string;
  value: string;
  hint?: string;
  recommended?: boolean;
}

export interface InteractivePrompt {
  id: string;
  question: string;
  why_it_matters?: string;
  input_mode: "single_choice" | "multi_choice" | "number" | "text" | "vendor_select" | "file_upload";
  options?: InteractivePromptOption[];
  allow_custom?: boolean;
  custom_placeholder?: string;
  submit_label?: string;
}

export function InteractivePromptCard({
  prompt,
  vendors,
  disabled,
  submittedAnswer,
  onSubmit,
  onPickFile,
}: {
  prompt: InteractivePrompt;
  vendors: { id: string; vendor_code: string; name: string }[];
  disabled?: boolean;
  submittedAnswer?: string;
  onSubmit: (answerText: string) => void;
  onPickFile?: () => void;
}) {
  const [selectedSingle, setSelectedSingle] = useState<string>(
    prompt.options?.find((o) => o.recommended)?.value || ""
  );
  const [selectedMulti, setSelectedMulti] = useState<string[]>([]);
  const [customVal, setCustomVal] = useState("");

  if (submittedAnswer) {
    return (
      <div
        style={{
          marginTop: 8,
          padding: "8px 10px",
          background: "#e4fbf7",
          border: "1px solid #6ee7b7",
          borderRadius: 4,
          fontSize: 12,
          color: "#065f46",
          display: "flex",
          alignItems: "center",
          gap: 6,
        }}
      >
        <Check size={13} />
        <span>
          <strong>Answered:</strong> {submittedAnswer}
        </span>
      </div>
    );
  }

  const toggleMulti = (val: string) => {
    setSelectedMulti((prev) =>
      prev.includes(val) ? prev.filter((x) => x !== val) : [...prev, val]
    );
  };

  const handleSubmit = () => {
    const custom = customVal.trim();
    if (prompt.input_mode === "multi_choice") {
      const parts = [...selectedMulti];
      if (custom) parts.push(custom);
      if (!parts.length) return;
      onSubmit(`${prompt.question} → ${parts.join(", ")}`);
      return;
    }
    const chosen = custom || selectedSingle;
    if (!chosen) return;
    onSubmit(`${prompt.question} → ${chosen}`);
  };

  const canSubmit =
    prompt.input_mode === "multi_choice"
      ? selectedMulti.length > 0 || customVal.trim().length > 0
      : Boolean(customVal.trim() || selectedSingle);

  const opts = prompt.options || [];
  const expectedModeLabel: Record<InteractivePrompt["input_mode"], string> = {
    single_choice: "Single choice",
    multi_choice: "Multiple choice",
    number: "Number",
    text: "Text reply",
    vendor_select: "Select vendor",
    file_upload: "File attachment",
  };

  return (
    <div
      style={{
        marginTop: 8,
        padding: "10px 12px",
        background: "#fffdf5",
        border: "1px solid #f59e0b",
        borderLeft: "3px solid #d97706",
        borderRadius: 4,
        display: "grid",
        gap: 8,
      }}
    >
      <div>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, flexWrap: "wrap" }}>
          <div className="eyebrow" style={{ color: "#92400e" }}>Waiting for your answer</div>
          <span className="mono" style={{ fontSize: 9.5, color: "#78350f", background: "#fef3c7", border: "1px solid #fcd34d", borderRadius: 4, padding: "1px 5px" }}>
            Expected: {expectedModeLabel[prompt.input_mode]}
          </span>
        </div>
        <div style={{ fontSize: 12.5, fontWeight: 500, color: "#1c1917", marginTop: 3 }}>
          {prompt.question}
        </div>
        {prompt.why_it_matters && (
          <div style={{ fontSize: 11.5, color: "#78350f", marginTop: 2 }}>
            {prompt.why_it_matters}
          </div>
        )}
      </div>

      {prompt.input_mode === "single_choice" && opts.length > 0 && (
        <div style={{ display: "grid", gap: 5 }}>
          {opts.map((o) => {
            const active = selectedSingle === o.value && !customVal.trim();
            return (
              <button
                key={o.value}
                type="button"
                disabled={disabled}
                onClick={() => {
                  setSelectedSingle(o.value);
                  setCustomVal("");
                }}
                style={{
                  textAlign: "left",
                  padding: "6px 9px",
                  borderRadius: 4,
                  border: `1px solid ${active ? "#000000" : "var(--hairline-strong)"}`,
                  background: active ? "#f4f4f5" : "#ffffff",
                  cursor: disabled ? "not-allowed" : "pointer",
                  fontSize: 12,
                }}
              >
                <div style={{ fontWeight: active ? 600 : 500 }}>
                  {o.label}
                  {o.recommended && (
                    <span className="eyebrow" style={{ marginLeft: 6, fontSize: 9.5, color: "#065f46" }}>
                      Recommended
                    </span>
                  )}
                </div>
                {o.hint && (
                  <div style={{ fontSize: 11, color: "var(--body-muted)", marginTop: 1 }}>{o.hint}</div>
                )}
              </button>
            );
          })}
        </div>
      )}

      {prompt.input_mode === "multi_choice" && opts.length > 0 && (
        <div style={{ display: "grid", gap: 5 }}>
          {opts.map((o) => {
            const checked = selectedMulti.includes(o.value);
            return (
              <label
                key={o.value}
                style={{
                  display: "flex",
                  gap: 8,
                  alignItems: "flex-start",
                  padding: "6px 9px",
                  borderRadius: 4,
                  border: `1px solid ${checked ? "#000000" : "var(--hairline-strong)"}`,
                  background: checked ? "#f4f4f5" : "#ffffff",
                  fontSize: 12,
                  cursor: "pointer",
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={() => toggleMulti(o.value)}
                />
                <span>
                  <strong>{o.label}</strong>
                  {o.hint && <span style={{ display: "block", fontSize: 11, color: "var(--body-muted)" }}>{o.hint}</span>}
                </span>
              </label>
            );
          })}
        </div>
      )}

      {prompt.input_mode === "vendor_select" && (
        <select
          className="btn-outline"
          disabled={disabled}
          value={selectedSingle}
          onChange={(e) => setSelectedSingle(e.target.value)}
          style={{ textTransform: "none", fontFamily: "var(--font-sans)", fontSize: 12, width: "100%" }}
        >
          <option value="">Select vendor…</option>
          {vendors.map((v) => (
            <option key={v.id} value={`Vendor ${v.vendor_code} (${v.name})`}>
              Vendor {v.vendor_code} — {v.name}
            </option>
          ))}
        </select>
      )}

      {prompt.input_mode === "file_upload" && onPickFile && (
        <button
          type="button"
          className="btn-outline"
          disabled={disabled}
          onClick={onPickFile}
          style={{ justifyContent: "center" }}
        >
          <Upload size={12} /> Attach File in Chat Composer
        </button>
      )}

      {/* ALWAYS provide a custom input box on every interactive prompt */}
      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <input
          type={prompt.input_mode === "number" ? "number" : "text"}
          step="any"
          disabled={disabled}
          value={customVal}
          onChange={(e) => setCustomVal(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && canSubmit && !disabled) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder={prompt.custom_placeholder || "Or type a custom answer…"}
          style={{
            flex: 1,
            padding: "6px 8px",
            border: "1px solid var(--hairline-strong)",
            borderRadius: 4,
            fontSize: 12,
            background: "#ffffff",
          }}
        />
        <button
          type="button"
          className="btn-primary"
          disabled={disabled || !canSubmit}
          onClick={handleSubmit}
          style={{ padding: "6px 12px", fontSize: 11 }}
        >
          {prompt.submit_label || "Submit"}
        </button>
      </div>
    </div>
  );
}
