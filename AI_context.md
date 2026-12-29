# AI Context — Kill the Quote Spreadsheet

## Source of Truth
- `AGENTS.md`, `.agents/rules/rule.md`, `.agents/skills/*/SKILL.md`, `DESIGN.md`, `docs/BRIEF.pdf`, `docs/DECISIONS.md`.
- `.env` contains PostgreSQL (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSL_MODE`, `DB_SCHEMA=aerchain`) and `OPENAI_API_KEY`. Never print, log, or overwrite `.env`.

## Environment
- Active venv: `.venv` on **Python 3.15.3** (`/opt/homebrew/bin/python3`).
- Installed packages: `openpyxl`, `python-docx`, `reportlab`, `Pillow`, `pymupdf`, `pydantic`, `pytest`.
- Node `v24.24.0`, npm `11.21.3`.

## Current Progress
- **Phase 0:** Complete and approved.
- **Phase 1:** Complete (7/7 tests passing).
- **Phase 2:** **Complete & Verified** (17/17 tests passing, 24/24 live OpenAI calls succeeded, **0 silent errors** in `scripts/eval_db_report.py`).
  - Benchmarked live model roles: `extract=gpt-5.4-mini-2026-03-17`, `vision=gpt-4.1-mini-2025-04-14`, `verify=gpt-6-luna`, `copilot=gpt-6.2-sol`, `analyst=gpt-6.2-sol`.
  - Fixed `Settings.settings_customise_sources()` so project `.env` overrides stale shell `OPENAI_API_KEY`, and sanitized `\x00` before PostgreSQL `JSONB`/`TEXT` inserts.
  - Known minor findings (honest, non-silent): Vendor A & B triggered conservative LLM `prompt_injection` alerts (e.g. hidden draft row `"OLD DRAFT - IGNORE"`); Vendor D real angled phone photo still pending (currently extracted from clean printable PDF).

## Next Phase (Phase 3 — await user approval)
- Pure `Decimal` normalization engine (`backend/app/services/normalization.py`) with unit tests (per-100, per-bundle stated/unstated, per-kg w/ nominal vs RSC blank weight + sensitivity band, USD × FX, GST 12% back-out, Vendor E `"same as last year"` lookup & missing line 30, rate-card rule expansion for D & E).
- Questionnaire qualification linkage (`claimed_only` → cross-link extracted `ISO_9001` / `ECT_TEST` / `FSC` certificate docs + expiry check!).
- `DESIGN.md`-aligned React + Vite + TypeScript Comparison Grid UI + canonical status pills (color + icon + text label) + 2-click Evidence Drawer.
