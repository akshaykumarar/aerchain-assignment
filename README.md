# Kill the Quote Spreadsheet — Procurement Co-pilot

End-to-end AI-powered procurement prototype for Indian FMCG corrugated packaging (~₹4 crore/year, 30 line items, 5 vendors).

> **Note:** Email outbox/inbox is **stubbed / simulated** (no real SMTP). AI extraction, matching, verification, co-pilot, and analyst loops are real and powered by OpenAI.

## Current State
- **Phase 0 (complete):** Rules reconciled, `DESIGN.md` & `.env` reviewed, PostgreSQL + OpenAI architecture approved.
- **Phase 1 (complete):** 30-line RFx, FY25–26 benchmark file, 10-question questionnaire, 5 vendor quotation packets, certificates, adversarial fixtures, ground truth, and `scripts/eval.py`.
- **Phase 2 (complete — 24/24 live OpenAI calls succeeded, 0 silent errors):**
  - PostgreSQL schema `aerchain` auto-created and live on Neon (`NUMERIC(20,6)`, `document_blobs BYTEA`, immutable `decisions` trigger, 6 read-only views).
  - Real OpenAI extraction seeded across all 5 vendor packets (`extract=gpt-5.4-mini-2026-03-17`, `vision=gpt-4.1-mini-2025-04-14`, `verify=gpt-6-luna`, `copilot/analyst=gpt-6.2-sol`).
  - **Results:** Vendor A `30/30`, Vendor B `30/30` (USD + 4.5% conditional rebate > USD 380k), Vendor C `27/27` (`3/3` missing lines + GST 12% incl. + Line 18 GSM deviation), Vendor D `6/6` rate-card rules + `Rs. 3.50/kg` die-cut surcharge + `Rs. 0.85/pc` freight, Vendor E `3/3` email rules (`42/kg`, `38`, `same as last year`), `9/9` certificates w/ exact expiry dates, `50/50` questionnaire rows, **0 silent errors**.
  - FastAPI server: `backend/app/main.py` (`/api/health`, `/api/models`, `/api/rfx`, `/api/documents/{id}/blob`, `/api/documents/upload`).

- **Phase 5 (complete — plain tool-calling NL Analyst, 10/10 prose numbers verified, result-bound charts & XLSX/CSV/PDF exports):**
  - `backend/app/services/analyst_service.py`: readable tool-calling loop (`describe_data`, `run_readonly_sql`, `run_award_scenario`, `get_evidence`, `list_open_issues`, `make_chart`, `prepare_export`) over read-only PostgreSQL views + `verify_prose_numbers()` gate.
  - `backend/app/services/export_service.py`: real `XLSX` (with `Provenance` sheet), `CSV`, and `PDF` downloads bound strictly to `query_result_id`.
  - `frontend/src/components/AnalystView.tsx` + floating circular `#000000` orb (`DESIGN.md`).
- **Phase 4 (complete — 37 ₹-ranked issues, immutable Decision Log, 5 exact award scenarios, PROVISIONAL gate):**
  - INR-impact-ranked Issue Queue (`backend/app/services/issue_service.py`) with 4 buyer actions (`Confirm`, `Correct`, `Set Assumption`, `Draft Clarification Email` via live OpenAI) + `Dismiss`, all writing immutable rows to PostgreSQL `decisions` and triggering deterministic recalculation.
  - Exact subset-enumeration award solver (`backend/app/services/award_service.py`) re-evaluating conditional volume discounts per scenario (Vendor B's 4.5% rebate activates at ₹3.42 Cr standalone and vanishes in split awards!).
  - Editable locked FX rate modal in top bar + full **Award Memo** screen with **PROVISIONAL** gate and comparable-only YoY savings (`26/30` lines).
  - Pure `Decimal` normalization engine (`backend/app/services/normalization.py`) + unit tests covering per-100/1000, stated/unstated bundles, per-kg (nominal vs RSC blank weight ±7% sensitivity), USD × FX, GST 12% back-out, die-cut surcharge, and last-year lookup.
  - Rule-based qualification linker (`backend/app/services/qualification.py`) validating mandatory Q1–Q4 + unexpired proof documents (`ISO_9001`, `ECT_TEST`, optional `FSC`).
  - `DESIGN.md`-aligned React + Vite + TypeScript UI (`frontend/`): 30×5 sticky Comparison Grid, canonical status pills (color + icon + text), vendor qualification strip, 10-Q matrix, unmatched rows panel, and 2-click **Evidence Drawer** with inline PDF preview and `Decimal` conversion steps.

## Quick Verification
```bash
# Run Phase 1–3 tests
.venv/bin/pytest tests/ -v

# Run Phase 3 normalized evaluation vs ground truth
.venv/bin/python scripts/eval_normalized.py

# Start backend + frontend dev servers
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
npm --prefix frontend run dev
```

## Real Phone Photo for Vendor D
Print `data/generated/vendor_d/rate_card_printable.pdf` (or `.html`), take a slightly angled phone photo, and place it at:
`data/generated/vendor_d/vendor_d_rate_card_photo.jpg` (or `.png`).

See [docs/DECISIONS.md](docs/DECISIONS.md), [architecture.md](architecture.md), and [DESIGN.md](DESIGN.md).
