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

## Implemented: Master Engineering Upgrade (Verified)
- **Currency fix + EUR:** Fixed root cause of USD save bug (`disabled={fxBusy || fxRationale.trim().length < 3}` in old modal silently blocked API calls). Added `EUR → INR`, default amount `100` for both USD & EUR, immutable `currency_rate_history`, `GET/PUT /api/rfx/{rfx_id}/currency`, `CurrencyConverterModal.tsx`, and EUR math across `normalization.py`, `recalc_service.py`, `issue_service.py`, `award_service.py`.
- **Data Sharing (`/share`):** `sharing_service.py`, `api/sharing.py`, `ShareDataView.tsx` supporting `DOCX`/`PDF`/`XLSX`/`PNG`/`JPEG`/`ZIP` (with original attachments from `document_blobs`), optional revision history toggle, stubbed email save, and `audit_events` logging.
- **Hidden `/sudo`:** `api/sudo.py`, `SudoPage.tsx` (no links anywhere in buyer navigation), real idempotent triggers persisted in `sudo_execution_logs`, seller submission ingestion, and backend-confirmed auto-dismissing toasts.
- **Sudo Seller Onboarding, AI Check & `/documentation` (Verified):**
  - Added `backend/app/services/sudo_seller_service.py` + routes in `backend/app/api/sudo.py`: `GET /api/sudo/vendors`, `POST /api/sudo/rfx/{rfx_id}/vendors`, `POST /api/sudo/rfx/{rfx_id}/vendors/{vendor_id}/ai-check`, `PATCH /api/sudo/rfx/{rfx_id}/vendors/{vendor_id}`, and `POST /api/sudo/rfx/{rfx_id}/vendors/{vendor_id}/smart-modify`.
  - Expanded `audit_events_event_type_check` idempotently in `backend/app/db/schema.sql` (`sudo_vendor_added`, `sudo_vendor_modified`) and applied migration to live PostgreSQL (`aerchain`).
  - Removed upper limit on `max_vendors` (`Field(None, ge=1)` in `issues_and_award.py`, no `max` attr in `AwardMemoView.tsx`) and updated `.vendor-strip` to `repeat(auto-fit, minmax(220px, 1fr))`.
  - Added `/documentation` (`docsContent.ts` + `DocumentationPage.tsx`) with sticky left-sidebar anchor links, live search (`/` focus, `Escape` clear), scroll spy, copyable `curl` triggers for all APIs, plain-text `/sudo` operator guide (*Creating Orders, Onboarding Sellers & Running Operations (`/sudo`)*), and zero `<a href="/sudo">` links. Single top-right document icon (`title="Documentation"`, `target="_blank"`) added in `App.tsx` (no `Docs` nav tab).
  - Made active RFx tiles in `RfxDashboard.tsx` fully clickable (mouse + keyboard) with `Delete` isolated via `stopPropagation()`.
  - Verified: `45/45` backend tests passing (`tests/test_sudo_vendors.py` `4/4`, anti-hardcoding audit clean, log `artifacts/logs/sudo_docs_tiles_verified.log`); frontend `tsc --noEmit` + `vite build` clean (`dist/assets/index-g_68DTtt.js`). Browser verified `/`, `/documentation` (search + anchor jump + zero `/sudo` links), and `/sudo` (`Modify (AI Check)`). Note: pre-existing `uvicorn` on `:8000` must be restarted to serve the newly added `/api/sudo/vendors` routes.
- **Seller dedup & revisions:** `revision_service.py`, `api/revisions.py`, `RevisionReviewView.tsx`, `quotation_revisions`, `accepted_amendments`, `dedup_events`. Revised quotes & partial text amendments never overwrite accepted quotes until explicit buyer approval (`accept`, `partial_accept`, `reject`, `clarify`).
- **Build & Eval:** `tsc --noEmit` + `vite build` passed cleanly (`dist/assets/index-CnCpy8Tu.js`, includes `generateIdempotencyKey()` fix for plain HTTP origins like `http://129.225.118.89:5173/`). Normalized eval: **`144/144` (100.0%)**, **`0` silent errors**. Full pytest log: `artifacts/logs/master_upgrade_pytest.log`.

## Implemented: Dual RFx Identification & Soft-Delete Policy (Verified)
- **Live PostgreSQL (`aerchain`) migrated idempotently:** Existing RFx backfilled as **`RFx #1343`** (`64ee761e-4a5c-450f-b437-a5bd3419fcd8`), `rfx_number_seq` at `1343 (is_called=true)` (next = `1344`), `0` `CASCADE`/`SET NULL` FKs remaining (`69` `ON DELETE RESTRICT`), `audit_events` immutable trigger enabled, and all 6 analytical views updated with `deleted_at IS NULL` filters + `rfx_number`.
- **Backend:** `backend/app/config.py` (`rfx_delete_password: SecretStr`), `backend/app/services/rfx_lifecycle_service.py`, `backend/app/api/rfx_lifecycle.py` (with Swagger docs + `POST /api/rfx/{rfx_id}/delete` proxy-safe alias alongside `DELETE /api/rfx/{rfx_id}`), and active-RFx soft-delete guards across `comparison`, `issues_and_award`, `analyst`, `copilot_and_comms`, `ingest_service`, `export_service`, `comms_service`, `rfx_copilot_service`, `analyst_service`, `recalc_service`, `issue_service`, `award_service`.
- **Frontend:** `frontend/src/components/RfxDashboard.tsx` + URL routing in `frontend/src/App.tsx` (`/`, `/deleted`, `/rfx/{uuid}` — UUID in URL only; visible content shows `RFx #1343`). `tsc --noEmit` & `vite build` passed cleanly using `/opt/homebrew/bin/node` (v26.15.1; note local `node@24` has a missing `libsimdjson.40.dylib` Homebrew mismatch).
- **Tests:** `37/37` passing (`5/5` new `tests/test_rfx_lifecycle.py` against an isolated temp schema + `32/32` existing regression suite). Normalized eval: **`144/144` (100.0%)**, `4/4` missing null, `2/2` ambiguous flagged, `5/5` qualification exact, **`0` silent errors**. Logs saved in `artifacts/logs/rfx_lifecycle_tests.log` and `artifacts/logs/full_suite_verified.log`.
- **Live Browser & Startup Verification:** `./start.sh` now falls back to `/opt/homebrew/bin/node` (v26.15.1) when `node@24` fails dylib load. Browser verified `/`, delete modal wrong-password `403` (logged immutably in `audit_events` with zero secret stored), `/deleted`, `/rfx/64ee761e-4a5c-450f-b437-a5bd3419fcd8` (UUID in URL only; `RFx #1343` visible across Comparison Grid, Co-pilot, Award Memo), and `/docs` Swagger (`8` `rfx-lifecycle` routes). Zero console errors or unexpected HTTP errors.
- **Non-secure HTTP compatibility:** `RfxDashboard.tsx` uses `generateIdempotencyKey()` (`crypto.randomUUID()` with `crypto.getRandomValues()` fallback) so plain HTTP remote origins (e.g. `http://129.225.118.89:5173/`) mount cleanly instead of throwing `TypeError: crypto.randomUUID is not a function`.
- **RFx reference consistency:** `issue_service.py` (clarification emails), `analyst_service.py` (NL analyst system prompt), and `award_service.py` (Award Memo payload) all emit `RFx #{rfx_number}` and enforce `deleted_at IS NULL`.
