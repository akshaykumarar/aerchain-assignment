# Kill the Quote Spreadsheet — Procurement Co-pilot

End-to-end AI-powered procurement prototype for Indian FMCG corrugated packaging (~₹4 crore/year, 30 line items, 5 vendors).

> **Note:** Email outbox/inbox is **stubbed / simulated** (no real SMTP). AI extraction, matching, verification, co-pilot, and analyst loops are real and powered by OpenAI.

## Current State
- **Phase 0 (complete):** Rules reconciled, `DESIGN.md` & `.env` reviewed, PostgreSQL + OpenAI architecture approved.
- **Phase 1 (complete):** 30-line RFx, FY25–26 benchmark file, 10-question questionnaire, 5 vendor quotation packets, certificates, adversarial fixtures, ground truth, and `scripts/eval.py`.
- **Phase 2 (code & PostgreSQL complete; awaiting valid `OPENAI_API_KEY` for live extraction):**
  - PostgreSQL schema `aerchain` auto-created and live on Neon (`NUMERIC(20,6)`, `document_blobs BYTEA`, immutable `decisions` trigger, 6 read-only views).
  - Multi-format renderers (`.xlsx`, `.pdf`, `.docx`, `.jpg/.jpeg/.png` EXIF-only, `.eml`, `.txt`), injection guard, deterministic verification, and OpenAI client (`backend/app/tools/openai_client.py`).
  - FastAPI server: `backend/app/main.py` (`/api/health`, `/api/models`, `/api/rfx`, `/api/documents/{id}/blob`, `/api/documents/upload`).
  - **Pending:** Current `.env` `OPENAI_API_KEY` returned `401 Incorrect API key provided`. Replace it in `.env`, then run `.venv/bin/python scripts/seed_demo.py` to execute real OpenAI extraction and populate PostgreSQL.

## Quick Verification
```bash
# Run Phase 1 + Phase 2 tests
.venv/bin/pytest tests/ -v

# Seed RFx + vendor binaries (no OpenAI calls)
.venv/bin/python scripts/seed_demo.py --ingest-only

# Run full real OpenAI extraction seed (requires valid OPENAI_API_KEY)
.venv/bin/python scripts/seed_demo.py

# Start FastAPI server
.venv/bin/uvicorn backend.app.main:app --reload
```

## Real Phone Photo for Vendor D
Print `data/generated/vendor_d/rate_card_printable.pdf` (or `.html`), take a slightly angled phone photo, and place it at:
`data/generated/vendor_d/vendor_d_rate_card_photo.jpg` (or `.png`).

See [docs/DECISIONS.md](docs/DECISIONS.md), [architecture.md](architecture.md), and [DESIGN.md](DESIGN.md).
