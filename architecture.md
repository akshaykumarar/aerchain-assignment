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
