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

## Current Implemented Structure (Phase 2)
- `data/generators/`, `data/generated/`, `data/ground_truth/` — Phase 1 dataset, printable Vendor D card, adversarial files, and eval-only ground truth.
- `backend/app/config.py` — Pydantic `BaseSettings` reading `.env` safely with `SecretStr`.
- `backend/app/db/` — Auto-schema creation (`DB_SCHEMA=aerchain`), `schema.sql` (20+ tables, `NUMERIC(20,6)`, `document_blobs BYTEA`, immutable `decisions` trigger, 6 read-only analytical views), `migrate.py`.
- `backend/app/models/` — Canonical `ValueStatus` enum + strict Pydantic JSON schemas for extraction, matching, certificates, and questionnaires.
- `backend/app/tools/openai_client.py` — Isolated OpenAI API client with live `/v1/models` validation, per-task model roles (`extract`, `vision`, `verify`, `copilot`, `analyst`), strict structured outputs, zero tools during extraction.
- `backend/app/services/` — `ingest_service.py` (immutable SHA-256 versioning + `BYTEA`), `renderers/` (`.xlsx`, `.pdf`, `.docx`, `.jpg/.jpeg/.png` EXIF-only, `.eml`, `.txt`/`.csv`), `injection_guard.py`, `verification.py` (deterministic checks, no LLM self-scores), `extraction_service.py`, `rfx_seed_loader.py`.
- `backend/app/main.py` — FastAPI app (`/api/health`, `/api/models`, `/api/rfx`, `/api/documents/{id}/blob`, `/api/documents/upload`).
- `backend/app/services/normalization.py`, `qualification.py`, `recalc_service.py` — Pure `Decimal` normalization engine, mandatory questionnaire + certificate expiry gate, and deterministic recalculation orchestrator.
- `backend/app/api/comparison.py` — Comparison matrix, 2-click Evidence Drawer payload, on-demand PDF page PNG preview from PostgreSQL `BYTEA`, and recalc trigger.
- `frontend/` — React 19 + Vite + TypeScript UI following `DESIGN.md` (Inter + JetBrains Mono, `#010120`/`#ffffff` alternation, `4px` canonical radius, color+icon+text status badges).
- `scripts/seed_demo.py`, `scripts/eval.py`, `scripts/eval_db_report.py`, `scripts/eval_normalized.py` — Idempotent seeding and ground-truth evaluation harnesses.
- `tests/` — Phase 1 dataset, Phase 2 backend/PostgreSQL/anti-hardcoding, and Phase 3 pure `Decimal` normalization tests.
