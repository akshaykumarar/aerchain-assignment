# System Architecture

## Overview
- **Backend (planned Phase 2+):** Python 3.15.3 + FastAPI + Pydantic v2 + `psycopg` (PostgreSQL).
- **Database:** PostgreSQL (`neondb`, schema `DB_SCHEMA` auto-created on startup via `CREATE SCHEMA IF NOT EXISTS`), exact `NUMERIC(20,6)` for financial columns, immutable binary storage in `document_blobs (BYTEA)`.
- **AI Provider:** OpenAI API only (`OPENAI_API_KEY` from `.env`). Centralized per-task model env config (`extract`, `vision`, `verify`, `copilot`, `analyst`), validated live against `/v1/models`.
- **Frontend (planned Phase 3+):** React + Vite + TypeScript following `DESIGN.md`.

## Core Non-Negotiables
1. Models read and interpret; deterministic Python (`Decimal`) calculates prices, weights, FX, taxes, discounts, totals, and rankings.
2. Full traceable chain: `document -> version -> extracted_value -> evidence -> normalized_value -> conversion_record -> comparison -> issue -> immutable decision -> award_allocation`.
3. Canonical statuses stored in PostgreSQL: `stated | derived | assumed | ambiguous | missing | buyer_confirmed`. Display labels: `Quoted | Derived | Assumed | Ambiguous | Missing | Confirmed` (color + icon + text).
4. `data/ground_truth/` is read strictly by `scripts/eval.py` and never imported by application code.
5. Vendor documents are untrusted data; extraction calls carry zero tools; prompt-injection attempts are ignored and flagged.

## Implemented Master Upgrade (Currency USD+EUR, Sharing, Hidden `/sudo`, Revision Control)
- **Currency (USD & EUR → INR):** `rfx` stores independent `fx_rate_usd_inr`, `fx_usd_default_amount=100`, `fx_rate_eur_inr`, `fx_eur_default_amount=100`, sources, and dates. Immutable `currency_rate_history` tracks every change. `GET/PUT /api/rfx/{rfx_id}/currency` persists changes, logs decisions/audit events, and triggers recalculation across `normalization.py`, `recalc_service.py`, `issue_service.py`, and `award_service.py`. Frontend `CurrencyConverterModal.tsx` fixes the silently disabled save bug and shows live previews + history.
- **Data Sharing & Exports (`/share`):** `backend/app/services/sharing_service.py` + `backend/app/api/sharing.py` + `ShareDataView.tsx` export accepted RFx packages in `DOCX`, `PDF`, `XLSX`, `PNG`, `JPEG`, and combined `ZIP` (preserving original `document_blobs`), plus stubbed email shares, all logged in `audit_events`.
- **Hidden `/sudo` Page:** `backend/app/api/sudo.py` + `frontend/src/components/SudoPage.tsx` (accessible solely by direct `/sudo` navigation; zero links in normal buyer UI). Executes idempotent, RFx-isolated backend operations persisted in `sudo_execution_logs` with backend-confirmed toast notifications.
- **Seller Deduplication & Revision Control:** `backend/app/services/revision_service.py` + `backend/app/api/revisions.py` + `RevisionReviewView.tsx`. New submissions arriving after an accepted quote are isolated as `pending_review` (`is_active=FALSE`) with side-by-side `Decimal` diffs, intra-quote duplicate line detection (`dedup_events`), and partial text amendment parsing. Active comparison/award values update **only** after explicit buyer approval (`accept`, `partial_accept` via immutable `accepted_amendments`, `reject`, or `clarify`).

## Implemented Dual RFx Identification & Soft-Deletion Architecture
Full plan: `artifacts/plan_rfx_id_and_soft_delete.md`.
- **Dual RFx Identification:** `id UUID` remains the PostgreSQL primary key and target of all foreign keys. `rfx_number BIGINT NOT NULL UNIQUE` is owned by `rfx_number_seq` (`START WITH 1343`, `NO CYCLE`, concurrency-safe, gaps permitted, zero reuse). `idempotency_key TEXT UNIQUE` prevents duplicate creation on retries. Web UI detail routes use `/rfx/{uuid}` (`rfx_id: UUID` API paths); visible UI content, emails, exports, and award reports display only `RFx #{rfx_number}`.
- **Application-Wide Soft Delete:** All mutable domain/child tables carry `deleted_at TIMESTAMPTZ` and `deleted_batch_id UUID`. All 69 live foreign keys enforce `ON DELETE RESTRICT` (zero `CASCADE`/`SET NULL`). Immutable tables (`decisions`, `document_blobs`, `model_execution_runs`, `audit_events`) are never updated or deleted; visibility is gated through active parent `rfx.deleted_at IS NULL`. All 6 read-only analytical views and backend routes exclude soft-deleted records.
- **Password-Gated Deletion & Selective Restore:** `backend/app/services/rfx_lifecycle_service.py` + `backend/app/api/rfx_lifecycle.py` implement `POST /api/rfx`, `GET /api/rfx`, `GET /api/rfx/deleted`, `GET /api/rfx/{rfx_id}`, `DELETE /api/rfx/{rfx_id}` (+ proxy-safe `POST /api/rfx/{rfx_id}/delete`), `POST /api/rfx/{rfx_id}/restore`, and `GET /api/rfx/{rfx_id}/audit-events`. Deletion validates `RFX_DELETE_PASSWORD` (`SecretStr`, constant-time `hmac.compare_digest`, fails closed when unset, never logged). Restore clears only rows tagged with the parent RFx's `deleted_batch_id`, leaving previously deleted children deleted.
- **Frontend Dashboard & Recovery:** `frontend/src/components/RfxDashboard.tsx` + history-API routing in `frontend/src/App.tsx` (`/`, `/deleted`, `/rfx/{uuid}`).

## Implemented Structure (Complete — Phases 0–7)
- `data/generators/`, `data/generated/`, `data/ground_truth/` — 30-line corrugated packaging RFx, FY25–26 price history, 10-Q questionnaire, 5 vendor quotation packets, certificates, adversarial fixtures (`v2` Excel + prompt-injection text), and eval-only ground truth.
- `backend/app/config.py` — Pydantic `BaseSettings` prioritizing `.env` over stale shell env vars, storing secrets in `SecretStr`.
- `backend/app/db/` — Auto-schema creation (`DB_SCHEMA=aerchain`), `schema.sql` (`NUMERIC(20,6)`, `document_blobs BYTEA`, immutable `decisions` trigger, 6 read-only analytical views), `migrate.py`.
- `backend/app/models/` — Canonical `ValueStatus` enum + strict Pydantic structured-output schemas.
- `backend/app/tools/openai_client.py` — OpenAI-only API wrapper with live `/v1/models` validation, benchmarked per-task roles (`extract=gpt-5.4-mini`, `vision=gpt-4.1-mini`, `verify=gpt-6-luna`, `copilot=gpt-6.2-sol`, `analyst=gpt-5.4-mini`), timeout/refusal handling, zero tools during extraction.
- `backend/app/services/` — `ingest_service`, `renderers/` (`.xlsx`/`.pdf`/`.docx`/`.jpg/.jpeg/.png`/`.eml`/`.txt`), `injection_guard`, `verification`, `extraction_service`, `normalization` (pure `Decimal`), `qualification`, `recalc_service`, `issue_service`, `award_service` (exact subset solver), `analyst_service` (plain tool-calling loop + SQL guard + prose-number verifier), `export_service` (`XLSX`/`CSV`/`PDF`), `rfx_copilot_service`, `comms_service` (stubbed email + `v2` conflict detection).
- `backend/app/api/` — FastAPI routers (`comparison`, `issues_and_award`, `analyst`, `copilot_and_comms`).
- `frontend/src/` — React 19 + Vite + TypeScript UI following `DESIGN.md` with all 6 live tabs (`RfxCopilotView`, `CommsView`, Comparison Grid + `EvidenceDrawer`, `IssuesView`, `AnalystView` + floating circular orb, `AwardMemoView`).
- `docs/` — `BRIEF.pdf`, `DECISIONS.md`, `NOTE.md` (1 page), `DEMO_SCRIPT.md`.
- `scripts/` — `seed_demo.py`, `eval.py`, `eval_db_report.py`, `eval_normalized.py`.
- `tests/` — 32 automated tests across Phases 1–7.
