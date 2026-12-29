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
- **Phase 2:** Complete & Verified (24/24 live OpenAI calls succeeded, 0 silent errors).
- **Phase 3:** **Complete & Verified** (24/24 tests passing, **`144/144` (100.0%)** normalized INR/pc match within ±₹0.05, `4/4` missing null, `2/2` ambiguous flagged, `5/5` qualification outcomes exact, **0 silent errors**, `frontend` TypeScript + Vite build clean).
  - Backend running on `http://127.0.0.1:8000`; Frontend running on `http://127.0.0.1:5173`.
  - Vendor D real angled phone photo remains noted as a pending demo asset (currently extracted from clean printable PDF).

## Next Phase (Phase 4 — await user approval)
- INR-impact-ranked Issue Queue (missing lines, unstated bundles, spec deviation, freight unknown, USD FX, conditional discount, expired/missing certs, hidden row, prompt-injection alerts).
- 4 buyer resolution actions (`Confirm`, `Correct`, `Set Assumption`, `Draft Clarification Email`) creating immutable `decisions` rows + `buyer_overrides` + automatic deterministic recalculation.
- Exact deterministic award scenario solver (subset enumeration over 5 vendors evaluating conditional 4.5% discount > USD 380k, qualified-only, max-N vendors, exclusions) + **Award Memo** with **PROVISIONAL** gate and comparable-only YoY savings (`26/30` lines).
