# Kill the Quote Spreadsheet

An AI-powered procurement co-pilot that turns messy multi-format vendor quotes into an auditable, normalized, apples-to-apples commercial comparison and award memo.

> **Key Principle:** Models read and interpret; deterministic code calculates. Every number keeps its source evidence, conversion chain, and explicit uncertainty status. Missing prices are never treated as zero, averaged, or guessed silently.

---

## Core Capabilities

- **Multi-Format Document Ingestion** — Upload vendor quotes, certificates, test reports, and questionnaires in `.xlsx`, `.pdf`, `.docx`, `.jpg`/`.jpeg`/`.png`, `.eml`, or `.txt` across both corrugated boxes and non-box consumables (`piece`, `kg`, `roll`, `meter`, `set`, nullable box dimensions). Original binaries are stored immutably in PostgreSQL (`document_blobs`) with SHA-256 deduplication and full version history (`v1`, `v2`, ...).
- **Evidence-Backed AI Extraction** — Uses OpenAI structured outputs to interpret vendor documents with zero tool access during extraction. Every extracted value records its file, page/sheet/cell/region, and verbatim source text.
- **Deterministic Normalization & Math** — All currency conversions, unit/pack normalizations, weight derivations, GST handling, freight adjustments, conditional volume rebates, totals, and rankings run strictly in Python `Decimal` backed by PostgreSQL `NUMERIC(20,6)`.
- **Honest Uncertainty Tracking** — Every value carries one of six explicit statuses displayed with both color and label: `Quoted` (`stated`), `Derived` (`derived`), `Assumed` (`assumed`), `Ambiguous` (`ambiguous`), `Missing` (`missing`), or `Confirmed` (`buyer_confirmed`).
- **Comparison Grid & 2-Click Evidence Drawer** — Compare vendors side by side with line-level variance, qualification flags, and an Evidence Drawer showing the original verbatim text and full conversion math.
- **Issues & Immutable Decision Log** — Track discrepancies, missing documents, ambiguities, conditional terms, and potential prompt-injection flags. Buyer decisions and overrides are logged in an append-only table protected by a PostgreSQL trigger that blocks updates and deletes.
- **Exact Award Scenario Solver, Weighted Scorecard & Memo** — Evaluates every valid vendor subset (standalone and split awards, re-evaluating conditional volume rebates per scenario) alongside a configurable pure-`Decimal` **Weighted Vendor Scorecard** (**Commercial 35% + Technical 35% + Historical 30%** default, with presets, honest `Insufficient Data` handling, stacked bars, expandable formulas, and immutable **Finalize Award** / `AWARDED` state). Surfaces a `PROVISIONAL` gate whenever blocking issues remain open.
- **IDE-Style RFx Agent Sidebar (RFx-Only, Collapsible)** — Inside any active RFx (`/rfx/{uuid}`), a persistent, drag-resizable (`340px–640px`, `Cmd/Ctrl+J`) right-hand Agent sidebar stays docked beside every stage (`Setup`, `Questionnaire`, `Suppliers`, `Resolve`, `Compare`, `Award`) and stays hidden outside an RFx. Includes a live collapsible **Pending Actions Checklist**, live-session **Updates** stream (`All | Chat | Updates | Actions`, quiet `8s` polling with `404` auto-stop & `Retry`), grouped **Review Summary** (`/review`) with **`Explain` (`?`)** modals, **Interactive Input Cards** (always offering a custom text box), a pinned amber **`Pending Your Answer`** dock above the composer (surviving scroll, filters, and reloads), inline **Feedback / Other Task** redirection on action cards, **multi-purpose file uploads** (vendor quotes, certificates, test reports, questionnaires, new-vendor submissions, and RFx BOQ/line import), `/` quick commands, verified SQL/charts/exports, and modular **Agent Skills** covering all RFx actions via confirmation-gated cards.
- **Latest-Doc → Email-Body Reconciliation, Ignore & Re-ingest** — Every inbound quote evaluates the latest uploaded document first, compares the email body deterministically (plus zero-tool AI when substantive) for price/term conflicts, supplemental missing-item quotes, or prompt injections, and auto-activates ONLY when zero conflicts/supplements/injections exist; otherwise holds in `pending_review`. Supports **Ignore / Do Not Consider** (`status='ignored'`) and **Re-ingest** directly from immutable `document_blobs`.
- **PostgreSQL 2-Worker Queue & Bulk Decisions (50+ Items)** — Durable `background_jobs` table (`FOR UPDATE SKIP LOCKED`) with **2 concurrent workers** (`worker-1`, `worker-2`), live topbar `W:x/2 · Q:y` status drawer (cancel/retry/positions), and automatic `HTTP 202` queueing for heavy uploads, re-ingests, `/sudo` triggers, invite generation, QGenerator MCP runs, and bulk decisions (`>10` items). **Bulk Decide** resolves 50+ open issues, price confirmations, unanswered questions, and pending revisions in one consolidated recalculation.
- **Dual RFx Identification** — Every RFx uses an internal PostgreSQL `UUID` primary key (used across all foreign keys and detail URLs like `/rfx/{uuid}`) and a separate PostgreSQL sequence-owned incremental ID starting at **1343** (`RFx #1343`, `RFx #1344`, ...). Normal UI screens, emails, exports, and award reports display `RFx #{number}` prominently; deleted IDs are never reused.
- **Organization Profile & Delivery Offices (`/settings`)** — Configure your legal company name once (default: **Sample Company Private Limited**) and all delivery offices/plants (**Bangalore**, **Mysore**, **Mumbai**, **Chennai**), plus the 10 org-default questionnaire items. Creating a new RFx only asks for the **delivery office** — auto-filling company name, address, state, country, and toll/duty classification — and immediately lands on **Stage 2: Questionnaire** so you can customize questions and download the `.xlsx` template.
- **Generate Random RFx (AI-Authored + Deterministic Decimal Math)** — Launch from the Dashboard toolbar or inside **New RFx** to generate a realistic, cohesive Indian B2B packaging RFx (8 industry themes + optional custom focus hint, `10/20/30` SKUs, target spend band, delivery office, supporting both boxes and consumables like twine in `kg` or tape/film in `roll`). OpenAI authors specs and tailored compliance questions with zero tools; pure Python `Decimal` validates specs and scales quantities. Last-year pricing/quantities are strictly internal vendor-analysis reference data (off by default on RFx creation). Always opens an editable **Preview** before committing atomically to PostgreSQL.
- **6-Stage Sourcing Lifecycle Workspace (`/rfx/{uuid}`)** — Lock-out applies strictly to **`1. Setup`** and **`2. Questionnaire`**: Questionnaire unlocks only after Setup is approved, and clicking **Lock & Suppliers & Invites** permanently locks the questionnaire read-only at the DB/API layer (`409 Conflict`), auto-generates stubbed **Outbox** invitation emails, and opens all downstream stages (**`3. Suppliers`**, **`4. Compare`**, **`5. Resolve`**, **`6. Award`**). **Compare** displays only responded vendors (with an **Awaiting Response** widget for non-responders) and defaults last-year reference data to hidden (**`LY Ref (Analysis)`**). **Inbox** reflects inbound reply API calls; unknown vendors go through **New Vendor Approvals** (GSTIN/email/name cross-checks) before entering the vendor table.
- **Archive & Recovery (`/archived`)** — Physical deletion is prohibited. All mutable tables use archive metadata (`deleted_at` + batch-tagged `deleted_batch_id`), all foreign keys enforce `ON DELETE RESTRICT`, immutable tables (`decisions`, `document_blobs`, `model_execution_runs`, `audit_events`) remain append-only, and archiving an RFx requires `RFX_DELETE_PASSWORD`. Archived RFx events move to **Archived RFx** where explicit restoration preserves the original UUID, RFx ID, documents, and decisions without reusing IDs.
- **Dual-Currency Defaults & Overrides (USD & EUR → INR)** — Configure org-wide defaults (**`USD = 95 INR`**, **`EUR = 100 INR`**) once in **Org & Offices (`/settings`)**. Per-RFx overrides live inside **`4. Compare → RFx FX Override`** (no persistent topbar FX badge) with immutable `currency_rate_history` and full deterministic recalculation.
- **RFx Data Sharing & Combined Exports (`/share`)** — Select any active RFx and data sections to export real `DOCX`, `PDF`, `XLSX`, `PNG`, `JPEG`, or combined `ZIP` packages (preserving original vendor attachment binaries), or save stubbed email share records. Every export logs an immutable audit event.
- **Immutable Seller Deduplication & Revision Control** — Exact SHA-256 duplicates, metadata variants, intra-quote duplicate lines, and partial text amendments are tracked without overwriting accepted quotes. Revised quotations stay `pending_review` until the buyer explicitly selects **Accept Revised Quotation**, **Accept Selected Changes**, **Request Clarification**, or **Keep Existing Quotation**.
- **Org-Wide Vendor Memory & Rough Feedback Notes (`/vendors`)** — Vendors persist across the entire organization rather than a single RFx. Capture rough buyer notes (currency quirks, ex-works shipping exclusions, turnaround time, credit days, origin, tolls/duties), run zero-tool AI cleaning into editable structured traits with immutable revision history (`vendor_note_revisions`), and retain historical quotes (`vendor_quote_history`) for relative pricing rules. Untrusted vendor files never mutate org vendor memory.
- **Default Questionnaires & Standard Org Excel Template** — Creating a new RFx auto-seeds 10 editable generic procurement questions (`default_questionnaire_templates`), with full add/edit/reorder/delete/reset-defaults controls in Co-pilot and a downloadable, formula-injection-safe 4-tab vendor `.xlsx` quote template (`Instructions`, `Vendor Info & Terms`, `Line Items Quote`, `Questionnaire`).
- **Relative Commercial Rules Engine** — Resolves vendor shorthand (`+10% vs last year`, `-15% discount for plastics`, `+5% paper products` vs `+10% packing tape`) deterministically in `Decimal` against org-wide quote history. Overlapping same-tier rules collide transparently as `ambiguous` with exact INR spread; missing historical anchors return `missing`.
- **Total Landed & Risk-Adjusted Cost (TCO) & Flip Thresholds** — Models origin location (`same_state | interstate | international | unknown`), shipping responsibility, interstate/import tolls & duties, working-capital credit cost, and lead-time delay cost using explicit buyer-configured rates (`0%` = disabled), plus ranking-stability flip thresholds showing the exact ₹/pc delta where the runner-up overtakes the winner.
- **Empirical UQ & 20-Edge-Case Deterministic Detectors** — Cross-strategy (Hunter vs. Mapper) disagreement, empirical selective-prediction risk/coverage metrics, mixed unit vocabulary drift, tiered quantity break selection, ambiguous lead-time ranges (`"4–6 weeks subject to capacity"`), substitute-product detection, and European comma decimal locale parsing (`"€1.234,56"`, `"42,50"`).
- **RFx Co-pilot & Vendor Communications** — Draft RFx clarifications and vendor follow-ups directly from open issues. Note: the email outbox/inbox is **stubbed/simulated** (no real SMTP) and is clearly labelled in the UI.

---

## Architecture Overview

| Layer | Technology |
| --- | --- |
| **Backend API** | Python + FastAPI + Pydantic v2 + `psycopg` |
| **Database** | PostgreSQL (schema auto-created from `DB_SCHEMA`, `NUMERIC(20,6)` financials, `BYTEA` document storage, immutable `decisions` trigger, read-only analytical views) |
| **AI Provider** | OpenAI API (`OPENAI_API_KEY`) with per-task model routing (`extract`, `vision`, `verify`, `copilot`, `analyst`) validated live against `/v1/models` |
| **Document Parsing** | `openpyxl` (`.xlsx`), `pymupdf` (`.pdf`), `python-docx` (`.docx`), `Pillow` (EXIF auto-rotate for images), Python stdlib `email` |
| **Frontend UI** | React + Vite + TypeScript + Recharts + Lucide icons |

---

## Prerequisites

- Python `3.12+` with a virtual environment at `.venv` (`pip install -r requirements.txt`)
- Node.js & npm (with `frontend/node_modules` installed via `npm --prefix frontend install`)
- PostgreSQL database (connection configured via `.env`)
- OpenAI API key (`OPENAI_API_KEY`)

---

## Configuration

Copy `.env.example` to `.env` and fill in your credentials:

```env
DB_HOST=your_host
DB_PORT=5432
DB_NAME=your_db
DB_USER=your_user
DB_PASSWORD=your_password
DB_SSL_MODE=require
DB_SCHEMA=aerchain

RFX_DELETE_PASSWORD=your_delete_password

OPENAI_API_KEY=your_openai_api_key
```

Optional environment variables:

| Variable | Description |
| --- | --- |
| `OPENAI_MODEL_EXTRACT` | Override model for document extraction |
| `OPENAI_MODEL_VISION` | Override model for image/rate-card vision extraction |
| `OPENAI_MODEL_VERIFY` | Override model for independent cross-verification |
| `OPENAI_MODEL_COPILOT` | Override model for RFx co-pilot & clarification drafting |
| `OPENAI_MODEL_ANALYST` | Override model for natural-language SQL analyst |
| `OPENAI_TIMEOUT_SECONDS` | API timeout in seconds (default: `120`) |
| `OPENAI_MAX_RETRIES` | Retry count for transient API errors (default: `2`) |
| `CORS_ORIGINS` | Allowed frontend origins (default: `http://localhost:5173,http://127.0.0.1:5173`) |
| `QGEN_MCP_URL` | Optional remote Streamlit QGenerator MCP endpoint |
| `QGEN_MCP_TIMEOUT_SECONDS` | MCP request timeout in seconds (default: `120`) |
| `QGEN_MCP_MAX_RETRIES` | Retry count for transient MCP/HTTP errors (default: `2`) |
| `QGEN_MCP_USE_PROJECT_OPENAI_KEY` | Forward existing `OPENAI_API_KEY` ephemerally to remote QGenerator sidebar widget (default: `false`; set `true` only with explicit approval) |
| `WORKER_ENABLED` | Start embedded PostgreSQL worker threads inside FastAPI lifespan (default: `true`) |
| `WORKER_CONCURRENCY` | Maximum concurrent background jobs (`worker-1`, `worker-2`; default: `2`) |
| `WORKER_POLL_INTERVAL_SECONDS` | Idle poll fallback interval in seconds (default: `2.0`; new jobs wake workers immediately) |
| `WORKER_STALE_LEASE_SECONDS` | Seconds before an abandoned running job lease is re-queued (default: `300`) |

---

## QGenerator MCP Integration & E2E Testing

The backend includes a reusable Streamable HTTP MCP client (`backend/app/tools/mcp_client.py`) and service (`backend/app/services/qgenerator_mcp_service.py`) exposed under `/api/integrations/qgenerator`:

- `GET /api/integrations/qgenerator/health` — verifies remote connectivity, discovered tools, and auth mode (`deterministic_only` vs `project_key_forwarding_enabled`) without exposing credentials.
- `GET /api/integrations/qgenerator/tools` — returns remote tool metadata and JSON schemas.
- `POST /api/integrations/qgenerator/generate-package` — drives the 4-step QGenerator workflow and unpacks isolated ZIP bundles under `data/e2e_runs/<test_run_id>/`.

Run the repeatable end-to-end suite (uses 5 isolated `E2E-A`–`E2E-E` vendor profiles; leaves existing RFx and vendors untouched):

```bash
.venv/bin/python scripts/e2e_rfx_suite.py --run-id e2e-my-run
.venv/bin/python scripts/e2e_rfx_suite.py --replay-run e2e-my-run
.venv/bin/python scripts/e2e_rfx_suite.py --cleanup-run e2e-my-run
```

Reports are written to `artifacts/e2e_reports/<test_run_id>.md` and `.json`.

---

## Quick Start

Start both the FastAPI backend and the React + Vite frontend with a single script:

```bash
./start.sh
```

Once started:

- **Web UI:** `http://127.0.0.1:5173`
- **Backend API:** `http://127.0.0.1:8000`
- **Health Check:** `http://127.0.0.1:8000/api/health`

Press `Ctrl+C` to stop both services cleanly.

### Startup Script Options

```bash
./start.sh --backend-only   # Start only the FastAPI backend
./start.sh --frontend-only  # Start only the React + Vite frontend
./start.sh --help           # Show usage options

# Override default host/ports if needed
HOST=127.0.0.1 BACKEND_PORT=8001 FRONTEND_PORT=5174 ./start.sh

# Optional: run a standalone worker process (set WORKER_ENABLED=false on web replicas)
.venv/bin/python -m backend.app.worker
```

---

## Application Views

| View / Route | Purpose |
| --- | --- |
| **Active Dashboard (`/`)** | Active RFx cards (`RFx #1343`, search, **Generate Random RFx**, **New RFx** delivery-office wizard, password-gated **Archive**). Click anywhere on an active RFx tile to open it. Redundant body tabs removed (top nav handles Active / Archived). |
| **Vendors (`/vendors`)** | Org-wide vendor directory, **Rankings & Area Fit** leaderboard (overall tiers, per-area best choices, trends, watchouts from historical notes), rough-to-clean buyer feedback notes with immutable revisions, logistics/credit/lead-time/toll profile, and retained quote history ledger |
| **Org & Offices (`/settings`)** | Legal company profile, delivery offices/plants (`Bangalore`, `Mysore`, `Mumbai`, `Chennai`), and org-default questionnaire template editor |
| **Archived RFx (`/archived`, alias `/deleted`)** | Archived RFx recovery console with explicit batch-scoped restoration |
| **Share Data (`/share`)** | Export accepted RFx packages (`DOCX`, `PDF`, `XLSX`, `PNG`, `JPEG`, `ZIP` with originals) and stubbed email shares |
| **Product Documentation (`/documentation`)** | Complete searchable product & API guide with **Agent & Workers** placed at the top (Agent Sidebar tabs `Chat | Updates | Actions | Review`, click-to-attach Chat Context, Bulk Decide, NL Analyst, and 2-Worker Queue), sticky left-sidebar hyperlinks, copyable `curl` examples, and operator onboarding steps (opened in a new tab from the top-right document icon) |
| **Workspace (`/rfx/{uuid}`)** | 6-stage lifecycle workspace displaying `RFx #{number}`: **`1. Setup` → `2. Questionnaire` → `3. Suppliers` → `4. Resolve` → `5. Compare` → `6. Award`** |
| **Swagger UI (`/docs` on `:8000`)** | Interactive OpenAPI schema for all **105** backend paths (**121** operations) |
| **`1. Setup`** | RFx overview, commercial terms, BOQ/spec line import (`import-preview`/`commit`), comparability audit, and Setup approval snapshot |
| **`2. Questionnaire`** | Editable questions, org-default reset, 4-tab `.xlsx` template download, and permanent lock (`409` read-only) triggering auto Outbox invites |
| **`3. Suppliers`** | Simulated vendor email Outbox/Inbox (clearly labelled stubbed), reply/document uploads, `Re-ingest` from immutable storage, and **New Vendor Approvals** cross-check queue |
| **`4. Resolve`** | Open issues ranked by INR exposure, immutable Decision Log, quotation **Revisions** (`Latest-Doc → Email-Body Check`, `Ignore / Do Not Consider`), and SHA-256 dedup log |
| **`5. Compare`** | Responded-only normalized vendor matrix, **Awaiting Response** widget, optional `LY Ref (Analysis)` toggle, `RFx FX Override`, TCO/flip thresholds, and 2-click **Evidence Drawer** |
| **`6. Award`** | Full-width **Weighted Vendor Scorecard** (`35/35/30` default, presets, editable weights, divergence banner, expandable formulas), exact split scenarios, conditional rebate checks, `PROVISIONAL` gate, and immutable **Finalize Award** (`AWARDED` badge) |
| **RFx Agent Sidebar (`⌘J / Ctrl+J`)** | Docked, collapsible, drag-resizable right-hand sidebar strictly inside `/rfx/{uuid}` with **4 single-purpose tabs (`Chat | Updates | Actions | Review`, no `All` tab)**: **Chat** (conversation, charts, tables, `Pending Your Answer` amber dock, active clicked context chip), **Updates** (live session logs), **Actions** (unresolved actions & checklist only; auto-refreshes, click any card to load as Chat context, resolved items removed immediately), and **Review** (active grouped review pointers only; auto-refreshes, click to load as Chat context, **`Explain`** modals, **`Bulk Decide`** for `50+` items) |
| **Workers & Task Queue (`W:x/2 · Q:y`)** | Durable PostgreSQL-backed queue (`background_jobs`, `FOR UPDATE SKIP LOCKED`) with **2 concurrent workers** (`worker-1`, `worker-2`), FIFO priority ordering, stale-lease recovery, cancel/retry controls, and optional standalone runner (`python -m backend.app.worker`). UI uploads, re-ingests, `/sudo` triggers, and bulk decisions (`>10` items) queue automatically (`HTTP 202`). |

---

## Security & Trust Model

- **Untrusted Vendor Input:** All vendor files and emails are treated as untrusted data, wrapped in isolation boundaries, parsed with zero tool access during extraction, and scanned for prompt-injection instructions. Any detected instructions are ignored and surfaced as issues.
- **Read-Only Analytics:** Natural-language analyst queries execute strictly inside read-only PostgreSQL transactions with timeouts.
- **No Secret Exposure:** Credentials and `RFX_DELETE_PASSWORD` are loaded from `.env` via Pydantic `SecretStr` and are never logged, serialized, exposed to the frontend, or stored in database tables. Deletion passwords are verified in constant time (`hmac.compare_digest`).
- **Stubbed Integrations:** Email send/receive is simulated locally with no external SMTP traffic and is labelled as stubbed throughout the UI.

---

## Further Documentation

- **[architecture.md](architecture.md)** — System architecture and module layout
- **[DESIGN.md](DESIGN.md)** — Visual language, typography, color system, and component patterns
- **[docs/DECISIONS.md](docs/DECISIONS.md)** — Architectural and product decision log
- **[docs/NOTE.md](docs/NOTE.md)** — Product thesis, trade-offs, and known limitations
