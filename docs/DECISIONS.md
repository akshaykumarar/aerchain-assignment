# Architectural & Product Decisions Log

Append-only log of material choices, why they were made, and what was rejected.

## 2026-12-29 — Phase 0: Stack, Rules & Data Strategy
- **Choice:** PostgreSQL (Neon, schema from `DB_SCHEMA=aerchain`, auto-created on startup) with `BYTEA` binary storage in an isolated `document_blobs` table.
  - **Why:** Single durable source of truth across RFx, binaries, extractions, normalized values, immutable decisions, and analyst query results; zero orphaned disk files during live demo.
  - **Rejected:** SQLite (overridden by project requirements); local filesystem blob store (adds backup/sync split).
- **Choice:** OpenAI API as the sole AI provider with centralized per-task env model IDs (`extract`, `vision`, `verify`, `copilot`, `analyst`) validated live against `/v1/models`.
  - **Why:** Matches configured `.env` credentials and project override; allows cross-tier independent verification (e.g., Sol verifying Terra) without hardcoding obsolete IDs.
  - **Rejected:** Gemini API (overridden), single-model extraction + self-verification (weakens error independence).
- **Choice:** Exact `Decimal` arithmetic in Python + `NUMERIC(20,6)` in PostgreSQL; no `FLOAT` for procurement math.
  - **Why:** Eliminates binary rounding drift on ₹4 crore annual totals and preserves full auditability.
  - **Rejected:** `float` / LLM-computed arithmetic.
- **Choice:** Reconcile `.agents/rules/rule.md` and `AGENTS.md` to remove unrelated `pdgenerator` rules.
  - **Why:** Eliminated contradictory instructions across rule files while preserving all project-specific non-negotiables.
  - **Rejected:** Deleting or ignoring `.agents/rules/rule.md`.

## 2026-12-29 — Phase 1: Dataset, Ground Truth & Evaluation
- **Choice:** Indian FMCG corrugated packaging RFx (`RFX-2026-CORR-01`, 30 lines: 12 × 3-ply, 14 × 5-ply, 4 × 7-ply) totaling ~₹3.98 crore/year estimated spend (26-line FY25-26 benchmark ₹3.56 crore; 4 new SKUs without history).
  - **Why:** Realistic scale where spreadsheet consolidation genuinely hurts, with credible GSM/flute/weight economics and realistic **12% GST** (HSN 48191010) rather than generic 18%.
  - **Rejected:** Uniformly priced synthetic rows, missing nominal weights on all lines or zero lines (mix of 18 stated / 12 missing exercises both nominal lookup and RSC blank derivation).
- **Choice:** Vendor B (cheapest standalone USD quote, 4.5% conditional volume rebate above USD 380,000) deliberately fails mandatory Q1 (expired ISO 9001) and Q3 (promised-but-absent NABL ECT report), while Vendor C has an expired *optional* FSC cert and remains qualified.
  - **Why:** Separates mandatory vs optional questionnaire gating and creates a realistic commercial tension between lowest sticker price and qualified landed cost.
  - **Rejected:** Making the cheapest vendor also qualified (collapses the award story into a trivial sort).
- **Choice:** Vendor D clean printable rate card rendered as both PDF (`Rs.` for guaranteed glyph portability in ReportLab) and HTML (`₹` UTF-8) with **no simulated phone photo**.
  - **Why:** Respects `.agents/skills/demo-dataset/SKILL.md` honestly; clean source stays for ground-truth verification while a real angled phone photo can be dropped in for genuine vision testing.
  - **Rejected:** Applying synthetic skew/blur and claiming it is a real phone capture.
- **Choice:** Generate 2 standalone adversarial files (`vendor_a_revised_v2.xlsx` and `vendor_c_prompt_injection.txt`) under `data/generated/adversarial/`, excluded from initial seed.
  - **Why:** Supports repeatable live-demo and Phase 7 testing of document version conflicts and untrusted prompt-injection defense without contaminating the baseline 5-vendor comparison.
- **Choice:** Python 3.15.3 (latest local `python3`) used for `.venv`; all Phase 1 binary wheels (`Pillow 13.0.0`, `pymupdf 1.28.2`, `lxml 6.2.1`, `pydantic 2.14.4`, `reportlab 5.2.0`, `openpyxl 3.1.5`, `python-docx 1.2.0`, `pytest 9.2.0`) installed cleanly without needing 3.12 fallback.

## 2026-12-29 — Phase 2: PostgreSQL, Ingestion, Renderers & Extraction Engine
- **Choice:** PostgreSQL `aerchain` schema created automatically on startup (`CREATE SCHEMA IF NOT EXISTS`) with `SET LOCAL search_path` per transaction (Neon PgBouncer pooler safe) and `SET LOCAL TRANSACTION READ ONLY` + 5s `statement_timeout` for read-only analyst access.
  - **Why:** Works cleanly behind Neon's transaction pooler without leaking session state.
  - **Rejected:** Session-level `options=-csearch_path=...` (often rejected by Neon pooler).
- **Choice:** Enforce `decisions` immutability directly in PostgreSQL via a `BEFORE UPDATE OR DELETE` trigger (`prevent_decision_mutation()`).
  - **Why:** Guarantees audit-log immutability even outside application code.
- **Choice:** Isolate original document binaries in `document_blobs (document_version_id, content BYTEA)` separate from `document_versions` metadata.
  - **Why:** Keeps metadata/list queries fast while maintaining atomic PostgreSQL backups and zero orphaned disk files.
- **Choice:** Extraction pipeline uses `call_structured` with **zero tools**, untrusted-data XML delimiters, deterministic prompt-injection scanning, separate Pass-2 RFx line matching, and independent cross-model Pass-2 vision verification for `.jpg/.jpeg/.png`.
  - **Why:** Never lets vendor data hijack tools/ranking or lets an LLM self-grade its own extraction confidence.
- **Honest Blocker Found:** Live OpenAI API check returned `401 Incorrect API key provided` for the current `.env` `OPENAI_API_KEY` (length 164, no whitespace/quotes). No fake/cached extractions were created; user must replace the key in `.env` to execute live extraction and generate the Phase 2 `scripts/eval.py` accuracy report.
