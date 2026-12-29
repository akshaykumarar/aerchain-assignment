# Kill the Quote Spreadsheet — Procurement Co-pilot

End-to-end AI-powered procurement prototype for Indian FMCG corrugated packaging (**~₹4 crore/year**, 30 line items, 5 vendors).

> **Note:** Email outbox/inbox is **stubbed / simulated** (no real SMTP). AI extraction, matching, verification, co-pilot, clarification drafting, and natural-language analysis are **real** and powered by **OpenAI**. All financial math runs deterministically in Python `Decimal` backed by PostgreSQL `NUMERIC(20,6)`.

## Status: All Phases (0–7) Complete & Verified
- **`32 / 32` automated tests passing** (live Neon PostgreSQL `BYTEA` round-trip, immutable `decisions` trigger, full `backend/` + `frontend/src/` anti-hardcoding audit, conditional-discount solver, read-only SQL guard, prose-number verifier, timeout/refusal handling, prompt-injection patterns, `v2` revision diff).
- **`144 / 144` (100.0%)** normalized INR/pc match (±₹0.05), **`4/4`** missing lines null, **`2/2`** ambiguous lines flagged, **`5/5`** qualification outcomes exact, **`0` silent errors**.
- **All 6 UI tabs live (`DESIGN.md`):** `Co-pilot`, `Comms (Stubbed)`, `Comparison Grid` (+ 2-click **Evidence Drawer**), `Issues (37)` (+ immutable **Decision Log**), `Analyst` (`10/10` prose figures verified + Recharts + `XLSX`/`CSV`/`PDF` exports), `Award Memo` (`PROVISIONAL` gate + 5 exact scenarios).

## Quick Start
```bash
# Terminal 1 — FastAPI backend (auto-creates DB_SCHEMA=aerchain on Neon)
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React + Vite UI (http://127.0.0.1:5173)
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173

# Verification commands
.venv/bin/pytest tests/ -v
.venv/bin/python scripts/eval.py --self-check
.venv/bin/python scripts/eval_normalized.py
```

## Key Deliverables
- **[docs/NOTE.md](docs/NOTE.md)** — One-page note on product decisions, trade-offs, deliberate omissions, and limitations.
- **[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)** — Reproducible evaluator-driven live demo walkthrough.
- **[docs/DECISIONS.md](docs/DECISIONS.md)** — Append-only architecture & judgment log.
- **[architecture.md](architecture.md)** — System architecture as built.
- **[DESIGN.md](DESIGN.md)** — Primary UI design specification.

## Vendor D Physical Phone Photo Note
Clean printable rate card is at `data/generated/vendor_d/rate_card_printable.pdf` (and `.html`). We do not fabricate a synthetic phone photo; place a real angled phone photo at `data/generated/vendor_d/vendor_d_rate_card_photo.jpg` (or `.png`) to test real mobile photography live.
