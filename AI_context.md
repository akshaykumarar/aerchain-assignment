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
- **Phase 2:** Backend, PostgreSQL schema (`aerchain` live on Neon), ingest/BYTEA, 5 format renderers, injection guard, deterministic verification, OpenAI client, FastAPI app, and `seed_demo.py` implemented and unit-tested.
  - **BLOCKER:** Live OpenAI `/v1/models` call returned `401 Incorrect API key provided` for current `.env` `OPENAI_API_KEY`. Real OpenAI extraction + `scripts/eval.py` accuracy report are pending an active API key.
  - **Pending user asset:** Vendor D real angled phone photo (`data/generated/vendor_d/vendor_d_rate_card_photo.jpg`).

## Next Steps
- Once `OPENAI_API_KEY` is updated in `.env`: run `.venv/bin/python scripts/seed_demo.py`, run `scripts/eval.py` (target 0 silent errors), inspect accuracy/error categories, then advance to Phase 3 (Normalization & Comparison Grid UI).
