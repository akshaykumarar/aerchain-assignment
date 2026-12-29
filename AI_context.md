# AI Context — Kill the Quote Spreadsheet

## Source of Truth
- `AGENTS.md`, `.agents/rules/rule.md`, `.agents/skills/*/SKILL.md`, `DESIGN.md`, `docs/BRIEF.pdf`, `docs/DECISIONS.md`, `docs/NOTE.md`, `docs/DEMO_SCRIPT.md`.
- `.env` contains PostgreSQL (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSL_MODE`, `DB_SCHEMA=aerchain`) and `OPENAI_API_KEY`. `Settings.settings_customise_sources()` prioritizes project `.env` over stale shell env vars. Never print, log, or overwrite `.env`.

## Environment & Models
- Python **3.15.3** (`.venv`), Node `v24.24.0`, npm `11.21.3`.
- PostgreSQL (Neon, schema `aerchain`, `BYTEA` binaries in `document_blobs`, immutable `decisions` trigger, 6 read-only analytical views).
- Verified live OpenAI task roles: `extract=gpt-5.4-mini-2026-03-17`, `vision=gpt-4.1-mini-2025-04-14`, `verify=gpt-6-luna`, `copilot=gpt-6.2-sol`, `analyst=gpt-5.4-mini-2026-03-17`.

## Final Status (Phases 0–7 Complete & Verified)
- `32/32` automated tests passing (incl. live PostgreSQL & full codebase anti-hardcoding audit).
- `144/144` (100.0%) normalized INR/pc accuracy (±₹0.05), `4/4` missing null, `2/2` ambiguous flagged, `5/5` qualification exact, **`0` silent errors**.
- Live NL Analyst verified (`10/10` figures verified, exact `₹38,139,660.00` qualified split, Recharts chart, `XLSX`/`CSV`/`PDF` exports).
- All 6 `DESIGN.md` tabs live (`Co-pilot`, `Comms (Stubbed)`, `Comparison Grid`, `Issues`, `Analyst`, `Award Memo`) + floating circular `#000000` orb; zero browser console/HTTP errors.
- Running locally via `./start.sh` (loopback `127.0.0.1`, FastAPI `:8000` and Vite `:5173`; supports `--backend-only`, `--frontend-only`, and port overrides) and on servers via `./start-tmux.sh` (detached `tmux` session with backend bound to `0.0.0.0`).
- `requirements.txt` pins direct Python backend/document/test dependencies from `.venv`.
- `README.md` is product-focused only (no assignment/grading/eval references).
- `graphify` (`graphify-out/graph.json`) is scoped to **Python (`.py`) files only** (`46` files, `586` nodes, `1,465` edges). Use direct search/read for TS/TSX, SQL, and docs.
- Honest pending asset: physical angled phone photo for Vendor D (`data/generated/vendor_d/vendor_d_rate_card_photo.jpg`).
