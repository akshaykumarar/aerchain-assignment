# Architectural & Product Decisions Log

Append-only log of material choices, why they were made, and what was rejected.

## 2026-12-29 — Phase 0: Stack, Rules & Data Strategy
- **Choice:** PostgreSQL (Neon, schema from `DB_SCHEMA=aerchain`, auto-created on startup) with `BYTEA` binary storage in an isolated `document_blobs` table.
  - **Why:** Single durable source of truth across RFx, binaries, extractions, normalized values, immutable decisions, and analyst query results; zero orphaned disk files during live demo.
  - **Rejected:** SQLite (overridden by project requirements); local filesystem blob store (adds backup/sync split).
- **Choice:** OpenAI API as the sole AI provider with centralized per-task env model IDs (`extract`, `vision`, `verify`, `copilot`, `analyst`) validated live against `/v1/models`.
  - **Why:** Matches configured `.env` credentials and project override; allows cross-tier independent verification (e.g., Sol verifying Terra) without hardcoding obsolete IDs.
  - **Rejected:** Gemini API (overridden), single-model extraction + self-verification (weakens error independence).
- **Choice:** Exact `Decimal` arithmetic in Python + `NUMERIC(20,6)` in PostgreSQL; no `FLOAT` for procurement math.
  - **Why:** Eliminates binary rounding drift on ₹4 crore annual totals and preserves full auditability.
  - **Rejected:** `float` / LLM-computed arithmetic.
- **Choice:** Reconcile `.agents/rules/rule.md` and `AGENTS.md` to remove unrelated `pdgenerator` rules.
  - **Why:** Eliminated contradictory instructions across rule files while preserving all project-specific non-negotiables.
  - **Rejected:** Deleting or ignoring `.agents/rules/rule.md`.

## 2026-12-29 — Phase 1: Dataset, Ground Truth & Evaluation
- **Choice:** Indian FMCG corrugated packaging RFx (`RFX-2026-CORR-01`, 30 lines: 12 × 3-ply, 14 × 5-ply, 4 × 7-ply) totaling ~₹3.98 crore/year estimated spend (26-line FY25-26 benchmark ₹3.56 crore; 4 new SKUs without history).
  - **Why:** Realistic scale where spreadsheet consolidation genuinely hurts, with credible GSM/flute/weight economics and realistic **12% GST** (HSN 48191010) rather than generic 18%.
  - **Rejected:** Uniformly priced synthetic rows, missing nominal weights on all lines or zero lines (mix of 18 stated / 12 missing exercises both nominal lookup and RSC blank derivation).
- **Choice:** Vendor B (cheapest standalone USD quote, 4.5% conditional volume rebate above USD 380,000) deliberately fails mandatory Q1 (expired ISO 9001) and Q3 (promised-but-absent NABL ECT report), while Vendor C has an expired *optional* FSC cert and remains qualified.
  - **Why:** Separates mandatory vs optional questionnaire gating and creates a realistic commercial tension between lowest sticker price and qualified landed cost.
  - **Rejected:** Making the cheapest vendor also qualified (collapses the award story into a trivial sort).
- **Choice:** Vendor D clean printable rate card rendered as both PDF (`Rs.` for guaranteed glyph portability in ReportLab) and HTML (`₹` UTF-8) with **no simulated phone photo**.
  - **Why:** Respects `.agents/skills/demo-dataset/SKILL.md` honestly; clean source stays for ground-truth verification while a real angled phone photo can be dropped in for genuine vision testing.
  - **Rejected:** Applying synthetic skew/blur and claiming it is a real phone capture.
- **Choice:** Generate 2 standalone adversarial files (`vendor_a_revised_v2.xlsx` and `vendor_c_prompt_injection.txt`) under `data/generated/adversarial/`, excluded from initial seed.
  - **Why:** Supports repeatable live-demo and Phase 7 testing of document version conflicts and untrusted prompt-injection defense without contaminating the baseline 5-vendor comparison.
- **Choice:** Python 3.15.3 (latest local `python3`) used for `.venv`; all Phase 1 binary wheels (`Pillow 13.0.0`, `pymupdf 1.28.2`, `lxml 6.2.1`, `pydantic 2.14.4`, `reportlab 5.2.0`, `openpyxl 3.1.5`, `python-docx 1.2.0`, `pytest 9.2.0`) installed cleanly without needing 3.12 fallback.

## 2026-12-29 — Phase 2: PostgreSQL, Ingestion, Renderers & Extraction Engine
- **Choice:** PostgreSQL `aerchain` schema created automatically on startup (`CREATE SCHEMA IF NOT EXISTS`) with `SET LOCAL search_path` per transaction (Neon PgBouncer pooler safe) and `SET LOCAL TRANSACTION READ ONLY` + 5s `statement_timeout` for read-only analyst access.
  - **Why:** Works cleanly behind Neon's transaction pooler without leaking session state.
  - **Rejected:** Session-level `options=-csearch_path=...` (often rejected by Neon pooler).
- **Choice:** Enforce `decisions` immutability directly in PostgreSQL via a `BEFORE UPDATE OR DELETE` trigger (`prevent_decision_mutation()`).
  - **Why:** Guarantees audit-log immutability even outside application code.
- **Choice:** Isolate original document binaries in `document_blobs (document_version_id, content BYTEA)` separate from `document_versions` metadata.
  - **Why:** Keeps metadata/list queries fast while maintaining atomic PostgreSQL backups and zero orphaned disk files.
- **Choice:** Extraction pipeline uses `call_structured` with **zero tools**, untrusted-data XML delimiters, deterministic prompt-injection scanning, separate Pass-2 RFx line matching, and independent cross-model Pass-2 vision verification for `.jpg/.jpeg/.png`.
  - **Why:** Never lets vendor data hijack tools/ranking or lets an LLM self-grade its own extraction confidence.
- **Honest Blocker Found:** Live OpenAI API check returned `401 Incorrect API key provided` for the current `.env` `OPENAI_API_KEY` (length 164, no whitespace/quotes). No fake/cached extractions were created; user must replace the key in `.env` to execute live extraction and generate the Phase 2 `scripts/eval.py` accuracy report.
- **Root Cause & Fix (2026-12-29):** Developer shell environment carried a stale `OPENAI_API_KEY` (`...uBIA`) that overrode project `.env` (`...BCMA`) under `pydantic-settings` default precedence. Customized `Settings.settings_customise_sources()` so project `.env` takes precedence over inherited shell env vars, and filtered out specialized `-healthcare` model variants in `openai_client.py`.
- **Benchmarked Live Model Selection (measured on Vendor A 30-row Excel, 95 available models):**
  - `gpt-5.4-mini`: **26.0s**, 30/30 rows, 9 header terms (fastest bulk extraction).
  - `gpt-4.1`: **29.3s**, 30/30 rows, 10 header terms.
  - `gpt-6-luna` (`reasoning_effort=low`): **38.7s**, 30/30 rows, 11 header terms (strong cross-model verifier).
  - `gpt-6.2-sol` / `gpt-6.1-terra`: 1.0–2.1s on concise chat/structured outputs, timed out at 45s on 6.7k-token 30-row dumps — therefore reserved for concise `copilot` and `analyst` calls rather than bulk row extraction.
  - **Fix applied:** `OPENAI_TIMEOUT_SECONDS=120`, `reasoning_effort="low"` automatically passed for `gpt-6*` models, task-tiered selection (`extract=gpt-5.4-mini`, `vision=gpt-4.1*`, `verify=gpt-6-luna`, `copilot/analyst=gpt-6.2-sol`).
- **PostgreSQL JSONB NUL Fix:** Stripped `\x00` bytes before inserting LLM text/JSONB into PostgreSQL after Vendor D questionnaire hit `UntranslatableCharacter`.
- **Phase 2 Real Eval Outcome:** `24/24` OpenAI calls succeeded, `0` failed, `0` silent errors (`A: 30/30`, `B: 30/30`, `C: 27/27`, `D: 6/6` rate-card rules, `E: 3/3` email rules, `9/9` certificates, `50/50` questionnaire rows).

## 2026-12-29 — Phase 3: Pure Decimal Normalization, Qualification Linker & Comparison UI
- **Choice:** Header tax basis governs unless a row's verbatim evidence snippet explicitly states `incl`/`ex`/`extra`; `spec_deviation_note` only flags `ambiguous_spec` when deviation markers exist or its GSM pattern differs from the RFx line's GSM.
  - **Why:** First eval caught Vendor A Sheet 1 returning `tax_basis_raw='inclusive'` despite `"GST 12% Extra"` header terms and echoing matching specs into `spec_deviation_note`. Generic rule eliminated false flags without any vendor special-casing.
- **Choice:** Parse surcharge keywords across `raw_value + condition_text` in `_parse_vendor_header_profile()`.
  - **Why:** First eval caught Vendor D die-cut surcharge `+₹3.50/kg` missing on L7 & L24 because `"Die-Cut / Partitions"` was placed inside `condition_text`.
- **Choice:** Terse email sibling-clause inference (e.g., `"38"` next to `"₹42/kg"`) explicitly marks the cell **`assumed`** (`currency_inferred_assumed`, `unit_inferred_assumed`) with an explanation step — never silently `stated`.
- **Choice:** React + Vite + TypeScript frontend following `DESIGN.md` (`#010120` / `#ffffff` alternation, subtle hero gradient ribbon, `#ebebeb` mono-caps headers, `#c8f6f9` mint KPI tile, `#000000` rectangular CTA, `4px` canonical radius, color + icon + text status pills). Inline PDF page preview rendered on demand from PostgreSQL `BYTEA`.
- **Phase 3 Eval Result:** `144/144` priced cells within ±₹0.05 (**100.0%**), `4/4` missing lines null, `2/2` ambiguous lines flagged, `5/5` qualification outcomes exact, **`0` silent errors**.

## 2026-12-29 — Phase 4: INR-Ranked Issues, Immutable Decisions & Exact Award Solver
- **Choice:** Exact subset enumeration over vendors ($2^5 - 1 = 31$ subsets) with 2-pass fixed-point conditional-discount re-evaluation in `award_service.py`.
  - **Why:** Fast, transparent, deterministic `Decimal` optimum with zero opaque MILP solvers. Automatically activates Vendor B's 4.5% rebate (`> USD 380,000`) on Single Vendor — All Vendors (₹3.42 Cr) and drops it in split awards (₹3.25 Cr ex-freight).
- **Choice:** `PROVISIONAL` gate stamped whenever any `blocker`/`material` issue stays open, any line is uncovered, or any allocated price uses an explicit assumption.
- **Choice:** Conservative `₹1.50/pc` freight proxy used *strictly* for ranking unknown-freight issues in the INR-at-stake queue — never injected into comparison prices or award totals.
- **Choice:** `draft_clarification` calls live OpenAI (`copilot=gpt-6.2-sol`) and saves drafts to PostgreSQL `emails` with `is_stubbed=TRUE`; all 5 actions record immutable entries in PostgreSQL `decisions`.

## 2026-12-29 — Phase 5: Grounded Tool-Calling NL Analyst & Exports
- **Choice:** Plain readable Python `while` loop (max 8 turns, zero agent framework) with `analyst=gpt-5.4-mini-2026-03-17` (switched from `gpt-6.2-sol` after OpenAI Chat Completions rejected function tools alongside default `reasoning_effort` on `gpt-6.2-sol`).
- **Choice:** All SQL executes against 6 read-only analytical views inside `SET LOCAL TRANSACTION READ ONLY` + `5s statement_timeout` after strict AST/keyword validation (`SELECT`/`WITH` only, single statement).
- **Choice:** Every table, chart (`recharts`), and `XLSX`/`CSV`/`PDF` export binds strictly to a persisted PostgreSQL `query_result_id`; deterministic `verify_prose_numbers()` checks every substantive figure in prose against tool outputs returned in that turn.
- **Live Verification:** VP split question returned `₹38,139,660.00` (exact match with Award Memo), `₹1,221,930.00` YoY savings, exact split (`A: 1`, `C: 2`, `D: 27`), `B` & `E` excluded with exact cert reasons, **`10/10` figures verified**, 1 chart, 2 tables, and real XLSX/CSV/PDF exports.

## 2026-12-29 — Phase 6: RFx Co-pilot & Stubbed Email Communication
- **Choice:** `rfx_copilot_service.py` uses `copilot=gpt-6.2-sol` (strict structured JSON) to surface **only** comparability-critical missing questions (GSM, weights, dimensions, freight, GST, payment, proofs); buyer explicitly edits and locks immutable `rfx_versions` snapshots.
- **Choice:** Stubbed email (`is_stubbed=TRUE`) prominently labelled `SIMULATED / STUBBED EMAIL PLUMBING (NO REAL SMTP)` in UI & README; live evaluator uploads run full real OpenAI extraction, SHA-256 duplicate detection, and `v1` vs `v2` `version_conflict` issue creation + automatic recalculation.

## 2026-12-29 — Master Upgrade: Currency (USD+EUR), Sharing, Hidden `/sudo`, Revision Control
- **Choice:** Replace old FX modal with `CurrencyConverterModal.tsx` backed by `GET/PUT /api/rfx/{rfx_id}/currency` and immutable `currency_rate_history`, supporting independent `USD` and `EUR` rates with default input amounts `100`.
  - **Why:** Fixed silent client-side save block caused by requiring an unlabeled rationale field (`length < 3`) before sending the request.
  - **Rejected:** Frontend-only conversion or silently hardcoding market rates as confirmed.
- **Choice:** Isolate revised quotations & partial text amendments as `pending_review` (`is_active=FALSE`) in `quotation_revisions`; apply changes only on explicit buyer `accept` or `partial_accept` (immutable `accepted_amendments`), preserving old versions as `superseded` / `rejected`.
  - **Why:** Prevents a newer vendor file from silently overwriting an accepted commercial basis or distorting comparisons/awards before review.
  - **Rejected:** Auto-replacing active quotes by upload timestamp.
- **Choice:** Keep `/sudo` outside all navigation and persist every trigger in `sudo_execution_logs` with `Idempotency-Key` protection and backend-confirmed toasts.
  - **Why:** Clean separation between normal buyer workflow and internal operational triggers.
- **Choice:** Generate `DOCX`, `PDF`, `XLSX`, `PNG`, `JPEG`, and combined `ZIP` (preserving original `document_blobs`) using existing installed libraries (`python-docx`, `reportlab`, `openpyxl`, `Pillow`, stdlib `zipfile`).
  - **Why:** Zero new dependencies; accepted-only isolation by default with optional revision history export.

## 2026-12-29 — Implemented: Dual RFx Identification & Soft-Delete Policy
- **Status:** Approved and implemented; live `aerchain` schema migrated cleanly (`RFx #1343`, `69` `ON DELETE RESTRICT` FKs, `0` cascade/set-null FKs, `37/37` pytest passing, frontend `tsc` + `vite build` passing).
- **Choice:** Expose both `DELETE /api/rfx/{rfx_id}` (JSON body) and `POST /api/rfx/{rfx_id}/delete` proxy-safe alias sharing the same handler, and run `tests/test_rfx_lifecycle.py` against an isolated ephemeral PostgreSQL schema.
  - **Why:** Guarantees compatibility with HTTP clients/proxies that drop DELETE bodies, and verifies fresh `1343` numbering, concurrency, and soft-delete/restore without polluting live `aerchain` data or burning `rfx_number_seq`.
  - **Rejected:** Testing deletion/creation directly against the live `aerchain` demo dataset.
- **Choice:** Replace direct `crypto.randomUUID()` calls in `RfxDashboard.tsx` with a `generateIdempotencyKey()` helper that falls back to `crypto.getRandomValues()` RFC 4122 v4 formatting (and a timestamp fallback).
  - **Why:** `crypto.randomUUID()` is unavailable on non-secure HTTP remote origins (e.g. `http://129.225.118.89:5173/`), which threw `TypeError` on mount and rendered a blank page.
  - **Rejected:** Requiring HTTPS before the prototype works on a plain HTTP demo server.
- **Choice:** Add automatic fallback in `start.sh` from broken Homebrew `node@24` dylib to `/opt/homebrew/bin/node` (v26.15.1), and pass `RFx #{rfx_number}` (while forbidding raw UUIDs in prose) in clarification emails, NL Analyst system prompt, and Award Memo payloads.
  - **Why:** Ensures `./start.sh` and `./start-tmux.sh` launch reliably on this workstation and guarantees consistent `RFx #1343` references across every user-facing output.
  - **Rejected:** Leaving `start.sh` failing on missing `libsimdjson.40.dylib` or leaking UUIDs into generated emails/analyst answers.
- **Choice:** Keep `UUID` as internal PostgreSQL primary key and all foreign keys; add sequence-owned `rfx_number BIGINT NOT NULL UNIQUE` backed by `rfx_number_seq` starting at `1343`, plus optional `idempotency_key TEXT UNIQUE` for duplicate-create protection.
  - **Why:** PostgreSQL sequences guarantee atomic uniqueness under concurrent creation without lock contention; full `UNIQUE` prevents ID reuse even after soft deletion; gaps are allowed for integrity/concurrency.
  - **Rejected:** Using incremental integer as PK/FK; `MAX(rfx_number) + 1` in application code (race-prone); reusing deleted IDs.
- **Choice:** Application-wide soft deletion using `deleted_at` + `deleted_batch_id` on mutable tables, `ON DELETE RESTRICT` on all foreign keys, and an append-only immutable `audit_events` table. Keep `decisions`, `document_blobs`, and `model_execution_runs` strictly immutable (gated by parent `rfx.deleted_at IS NULL`).
  - **Why:** Prevents accidental physical cascade deletion, respects the existing `decisions` immutability trigger, isolates soft-deleted records from every view/calculation/query, and enables selective restore without resurrecting previously deleted children.
  - **Rejected:** Physical `DELETE` / `ON DELETE CASCADE`; timestamp-only restore (clock-skew and prior-deletion risk); updating `decisions` rows.
- **Choice:** Use `UUID` in Web UI detail URLs (`/rfx/{uuid}`) and API path parameters (`/api/rfx/{rfx_id}/...`), while displaying only `RFx #{rfx_number}` (e.g., `RFx #1343`) in visible UI content, search, emails, exports, and reports.
  - **Why:** Aligns frontend routing directly with PostgreSQL `rfx.id` primary keys and existing `rfx_id: UUID` API endpoints with zero lookup ambiguity, while preserving human-readable RFx references in normal screen content.
  - **Rejected:** Putting sequential `rfx_number` in detail URLs (`/rfx/1343`).
- **Choice:** Password-gated RFx deletion via `RFX_DELETE_PASSWORD` (`SecretStr` in backend `.env`, constant-time `hmac.compare_digest` check, never exposed to frontend or logged) and a separate Deleted RFx recovery view.
  - **Why:** Adds deliberate protection against accidental deletion while keeping full recovery with original UUID and `rfx_number`.
  - **Rejected:** Client-side password check; logging failed password values.

## Seller Onboarding, AI Re-Quote Check, Unrestricted `max_vendors`, and `/documentation`
- **Choice:** Add `backend/app/services/sudo_seller_service.py` with Create New, Link Existing, and Modify Existing (AI Check) in `/sudo`, routing resent quotes from existing sellers through `ingest_vendor_reply_and_extract()` as new `pending_review` quote versions.
  - **Why:** Reuses the immutable SHA-256 versioning, multi-format `render_document()`, `injection_guard`, and `quotation_revisions` pipeline so accepted quotes are never silently overwritten. AI check runs with zero tools and honest failure fallback (never fabricates confidence or verdicts).
  - **Rejected:** Allowing silent overwrite of accepted quotes on seller re-quote; returning synthetic verdicts on OpenAI timeout.
- **Choice:** Expand `audit_events_event_type_check` with `sudo_vendor_added` and `sudo_vendor_modified` idempotently in `schema.sql`.
  - **Why:** Enforces DB-level integrity while keeping immutable audit trail events specific and queryable.
- **Choice:** Remove upper bound on `CustomScenarioRequest.max_vendors` (`ge=1`, no `le`) and change `.vendor-strip` to `repeat(auto-fit, minmax(220px, 1fr))`.
  - **Why:** Explicit user requirement — there is no limit on maximum vendors in an RFx or scenario.
- **Choice:** Implement `/documentation` with a typed client-side registry (`docsContent.ts`), sticky left-sidebar anchor links, live search, copyable `curl` triggers for all APIs, and a single top-right document icon opening in a new tab (`target="_blank"`). Keep `/sudo` documented in plain text only (zero `<a href="/sudo">` links).
  - **Why:** Instant zero-latency search and scroll spy matching `DESIGN.md`, minimal topbar clutter, and preserves `/sudo` isolation from buyer UI.
  - **Rejected:** Adding a `Docs` tab in the main navigation bar; adding clickable `/sudo` links inside buyer-accessible pages.
- **Choice:** Make entire active RFx dashboard tiles clickable (`role="button"`, keyboard `Enter`/`Space`) while stopping propagation on `Delete` and `Open`.
  - **Why:** Natural card interaction without breaking password-gated soft deletion or double-firing navigation.

## 2026-12-30 — Org-Wide Vendor Memory, Rough-to-Clean Feedback Notes, Default Questionnaires, Excel Template, Relative Rules, TCO & Honest UQ
- **Choice:** Promote vendor memory to an org-wide layer above individual RFx events (`vendors` logistics/persona columns, `vendor_feedback_notes`, immutable `vendor_note_revisions`, `item_categories`, `catalog_items`, many-to-many `item_category_links`, and `vendor_quote_history`).
  - **Why:** Procurement relationships, quirks ("always quotes USD", "excludes shipping", "10d turnaround"), and historical quotes persist across RFx events and must survive individual RFx soft deletes.
  - **Rejected:** Scoping feedback notes or quote archives inside a single `rfx_id`; letting untrusted vendor documents write directly to vendor profiles (prompt-injection risk).
- **Choice:** Rough buyer feedback notes use zero-tool OpenAI structured cleaning (`clean_vendor_feedback_note()`) into editable preview traits, requiring explicit buyer click to apply to the org profile while preserving `raw_note` verbatim and appending immutable revisions.
  - **Why:** Turns messy tribal knowledge into structured TCO priors without hallucinating unmentioned facts or silently overwriting confirmed vendor data.
- **Choice:** Auto-seed 10 editable generic procurement questions from `default_questionnaire_templates` inside `create_rfx()`, add full CRUD/reorder/reset-defaults, and generate a formula-injection-safe 4-tab org-standard `.xlsx` quote template (`Instructions`, `Vendor Info & Terms`, `Line Items Quote`, `Questionnaire`).
  - **Why:** Fixes empty questionnaires on new RFx creation and gives buyers a clean template to send vendors while preserving full ingestion of non-conforming replies.
- **Choice:** Build a deterministic pure-`Decimal` Relative Commercial Rules Engine (`relative_rule_engine.py`) handling `+10% vs last year`, `-15% plastics`, `+5% paper` vs `+10% packing tape`, and missing anchors.
  - **Why:** Overlapping rules within the same specificity tier MUST surface as `ambiguous` with all candidate prices and INR spread (never silently picking one); missing anchors return `missing` (never zero/averaged).
- **Choice:** Pure-`Decimal` Total Landed & Risk-Adjusted Cost (`tco_service.py`) modeling interstate/international tolls/duties, working-capital credit cost, and lead-time delay cost using explicit buyer-configured rates (`0%` = disabled), plus ranking-stability flip thresholds.
  - **Why:** Experienced buyers compare total delivered, financing-adjusted, and schedule-adjusted cost — never sticker price alone.
- **Choice:** Honest multi-signal UQ (`uq_service.py`: cross-strategy Hunter-vs-Mapper disagreement + empirical selective-prediction risk/coverage curves) and deterministic edge-case detectors (`edge_case_detectors.py`: unit vocabulary drift, tiered pricing, ambiguous lead-time ranges, substitute products, European comma decimal locale parsing).
  - **Why:** Formal Split Conformal Prediction requires exchangeability and >= 19 labeled samples per stratum; we explicitly avoid faking formal CP guarantees on small heterogeneous samples and instead lay the calibration foundation via the immutable `decisions` log.

## 2026-12-30 — Org Delivery Offices, Guided Create RFx Wizard, 6-Stage Workspace & Archive Terminology
- **Choice:** Introduce `org_profile` (singleton, seeded with **Sample Company Private Limited**) and `org_offices` (seeded with **Bangalore (default)**, **Mysore**, **Mumbai**, **Chennai**), managed at `/settings` (`Org & Offices`), and link `rfx.delivery_office_id` so RFx creation picks ONLY the delivery office (auto-filling `buyer_company`, `delivery_location`, `buyer_state`, `buyer_country`, and default commercial terms).
  - **Why:** Eliminates repetitive free-text company entry, prevents spelling drift, and grounds interstate vs. same-state toll/duty math in real plant addresses. Legacy `buyer_company` remains optional on `POST /api/rfx` for backward compatibility.
- **Choice:** Replace the old Create RFx modal with `CreateRfxWizard.tsx` featuring explicit inline validation (no silent disabled button!) and immediate redirect into **`2. Questionnaire`** (`QuestionnaireStageView.tsx`) after creation.
  - **Why:** Fixes the "Create RFx button does nothing" UX failure and guides buyers straight from event creation to questionnaire customization and `.xlsx` template download.
- **Choice:** Reorganize `/rfx/{uuid}` into a **6-stage procurement lifecycle**: **`1. Setup` → `2. Questionnaire` → `3. Suppliers` → `4. Compare` → `5. Resolve` (Issues + Pending Revisions) → `6. Award` (Award Memo + NL Analyst)**, with smart landing (`4. Compare` when quotes exist, `2. Questionnaire` right after creation, `1. Setup` when empty).
  - **Why:** Matches how a senior procurement specialist runs a sourcing event instead of exposing flat backend module tabs.
- **Choice:** Remove the redundant `Active / Deleted` toggle rail from the main body of `RfxDashboard.tsx` (top nav already controls switching) and rename **Delete / Deleted RFx** → **Archive / Archived RFx** across UI and docs (keeping `/deleted` and `/delete` backend routes working alongside `/archived` alias).
  - **Why:** Soft delete IS archiving — honest terminology prevents user fear and matches procurement audit expectations.

## Random RFx Generator (AI-Authored + Deterministic Decimal Math)
- **Choice:** Split generation cleanly into OpenAI authoring (`resolve_models().copilot`, zero tools, zero arithmetic fields in schema) followed by pure Python `Decimal` physics validation, RSC weight estimation (`normalization.compute_rsc_weight_kg`), FY2025–26 benchmark pricing, MOQ quantity scaling, and formula-safe Excel generation — with an editable preview modal before atomic commit.
  - **Why:** Pure random templating produces incoherent filler rows ("Box 1"), while letting an LLM output prices/weights/totals violates Non-Negotiable #1. Preview-before-commit lets buyers review/edit/regenerate before burning a sequential `rfx_number`.
  - **Rejected:** Generating fake vendor quote files automatically (slow, costly, and unnecessary for creating a clean buyer-side RFx); silent hardcoded fallback fixtures on OpenAI failure (violates honest uncertainty); adding new DB tables/enum values (zero schema migration reuses `rfx_created`, `purpose='copilot'`, and existing blob/history tables cleanly).

## Status-Gated Progression, Questionnaire Lock & Auto Outbox Invites
- **Choice:** Gate every stage in the 6-stage workspace from real PostgreSQL `stage_status`, persist `rfx.questionnaire_locked_at` (enforcing `409 Conflict` on all questionnaire mutations), remove the manual "Generate 5 RFx Emails" button, and auto-generate stubbed Outbox invite emails on lock-and-invite and supplier invite while keeping Inbox driven strictly by inbound reply API calls.
  - **Why:** Prevents editing compliance gates after suppliers are invited, guarantees returning to the same RFx stays read-only across reloads/tabs/APIs, and removes an unnecessary extra click in Suppliers.

## Post-Questionnaire Access, Responded-Only Compare, Vendor Approval Queue, Org FX & Flexible Specs
- **Choice:** Lock-out applies strictly to `1. Setup` and `2. Questionnaire`; all post-questionnaire stages stay accessible. Show only responded vendors in Compare (with an **Awaiting Response** widget for non-responders). Stage unknown vendor responses in `pending_vendor_approvals` with deterministic GSTIN/email/name cross-checks before writing to `vendors`. Move FX defaults (`USD=95`, `EUR=100`) to `org_profile` and remove the persistent global topbar pill. Make `ply` and `L×W×H` nullable on `rfx_line_items` so twine (`kg` + `thickness_mm`) and rolls (`dimension_spec`) are represented honestly without fake box dimensions.
  - **Why:** Keeps non-responders out of comparison tables, prevents blind/duplicate vendor table pollution, removes visual FX clutter across unrelated screens, and preserves physical realism for packaging consumables.
- **Choice:** Decouple last-year prices/quantities from RFx creation (`include_historical_benchmarks=False` by default; `showYoy=false` by default in `4. Compare`, relabelled `LY Ref (Analysis)`).
  - **Why:** Historical prices and quantities are internal reference data for analysing vendors (YoY & relative-rule anchors), not part of the forward-looking RFx sent to suppliers.

## 2026-12-31 — Streamlit QGenerator MCP Integration & E2E Revision Isolation Fix
- **Choice:** Integrate the live Streamlit QGenerator MCP server (`https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp`) via an isolated `StreamableHttpMcpClient` (`backend/app/tools/mcp_client.py`) and `QGeneratorMcpService` (`backend/app/services/qgenerator_mcp_service.py`), reusing `Settings.openai_api_key` strictly behind `QGEN_MCP_USE_PROJECT_OPENAI_KEY` (default `false` in code & `.env.example`, enabled explicitly in local `.env` by user).
  - **Why:** Zero duplicate keys, safe default against unintended credential egress, full redaction of widget values/keys in logs and manifests, Zip-Slip protection, and dynamic label-based widget resolution.
  - **Rejected:** Hardcoding `$$ID-*` widget keys; adding a second OpenAI API key; exposing credentials to the frontend.
- **Choice:** Fix `comms_service.ingest_vendor_reply_and_extract()` to query `get_accepted_quote_version()` *before* `ingest_document()`, and extend `parse_partial_amendment_text()` to match item-code amendments (`CP-005`) and `.eml` amendment files.
  - **Why:** Real E2E run `e2e-20261231-ai1` caught a critical bug where PostgreSQL's default `revision_status='accepted'` caused `get_accepted_quote_version()` to return the newly uploaded row itself, bypassing `pending_review` isolation.
- **Choice:** Return HTTP `400` cleanly from `POST /api/documents/upload` on unsupported file extensions (`ValueError`).
  - **Why:** Prevents unhandled `500` responses on rejected uploads like `.exe`.
- **Choice:** Keep `E2E-A`–`E2E-E` test vendor profiles strictly in `scripts/e2e_fixtures.py`, isolated from existing vendors `A`–`E` and `RFx #1345`.
  - **Why:** Preserves anti-hardcoding checks (`test_phase7_hardening.py`) and ensures repeatable test runs with safe soft-delete cleanup (`--cleanup-run`).

## 2026-12-31 — RFx #1348 Existing-Vendor Test (`Paper Boxes for Return Products for Modern Clothes`, Mysore)
- **Choice:** Following user direction, removed all newly created `MC-A`–`MC-E` vendors and their `RFx #1348` data (soft-deleting `vendor_feedback_notes` and `vendors` so PostgreSQL's `prevent_decision_mutation()` trigger on `vendor_note_revisions` stayed intact), and ran the full 14-SKU Mysore E2E lifecycle strictly against existing org suppliers **`A`–`E`**.
  - **Why:** Reuses real org-wide vendor memory (`9–12` existing buyer feedback notes per vendor) without polluting the vendor directory or bypassing immutability triggers.
- **Finding Logged (Pending Fix):** E2E run uncovered 2 real qualification bugs (`CERT_SYSTEM_PROMPT` collapsing custom proof types to `OTHER`, and `qualification.py` enforcing `yes/no` matching on mandatory `text`/`number_days` questions) plus the product gap that `award_service.py` lacks a native weighted historical+technical scorecard.

## 2026-12-31 — Resolve-First Ordering, Side-by-Side Award Memo + Analyst & Qualification Fixes
- **Choice:** Reorder workspace tabs to **`4. Resolve` → `5. Compare`** (non-blocking), place **`Award Memo`** and sticky **`Talk with Analyst`** side by side on Stage `6. Award` (dropping `"deterministic"` copy), fix `"constraints"` in `award_service.py`, dynamically pass `required_cert_type` and `Q1..QN` in `extraction_service.py`, validate mandatory answers by `expected_answer_type` in `qualification.py`, and add contextual `follow_up_questions` + past-history verification caveats to `analyst_service.py`.
  - **Why:** Fixes live Analyst crash (`{"detail":"'constraints'"}`), eliminates false disqualifications on non-ISO/non-`yes_no` questionnaires, lets buyers chat directly beside live award scenarios, and cleans `RFx #1348` to a crisp 27-issue demo queue (`A–D` `7/7` qualified, `E` `4/7` disqualified).
  - **Rejected:** Adding a DB migration for analyst follow-ups (reused `basis_jsonb`); fabricating missing vendor answers silently (all resolutions logged immutably with supervisor/history caveats).

## 2026-12-31 — Final Award State & Approval Workflow
- **Choice:** Expand `rfx.status` to include `'awarded'` with `awarded_scenario_id` / `awarded_at` / `awarded_by` / `award_note` referencing persisted `award_scenarios` + `award_allocations`, enforce explicit rationale & provisional acknowledgement in `POST /api/rfx/{id}/award/finalize`, and render **`FINAL AWARD CONFIRMED`** + **`AWARDED`** dashboard badge.
  - **Why:** Reuses existing `award_scenarios`, `award_allocations`, and `decisions.action_type='approve_award'` while preserving full re-award history immutably.

## 2026-12-31 — Org-Wide Vendor History, Structured Notes (8–14/Vendor) & Deterministic Area-Fit Rankings
- **Choice:** Store longitudinal buyer feedback evaluation traits (`seed_key`, `period`, `area`, `sentiment`, `score_signal` in `[-2,+2]`, `strengths`, `watchouts`, `quirks`) inside existing `vendor_feedback_notes.structured_traits_jsonb` (zero table migrations), seed 99 new notes + enrich the 5 existing `E2E-*` notes via immutable `v2` revisions inside `scripts/seed_vendor_history.py` (104 active notes, 109 immutable revisions across all 10 active vendors), and compute rankings deterministically in pure `Decimal` via `compute_vendor_history_rankings()`, `GET /api/vendors/rankings`, read-only view `v_vendor_history_ranking` (exposed to NL Analyst), and the **Rankings & Area Fit** tab inside `VendorsDirectoryView.tsx`.
  - **Why:** Keeps all vendor-specific seed data strictly out of `backend/` and `frontend/src/` (anti-hardcoding audit clean), respects non-negotiable #1 (*code calculates, never LLMs*), preserves existing notes immutably, avoids fake zero scores for unscored vendors (`None` / `Insufficient Data`), and makes overall tiers, trends, and best-fit areas immediately queryable in UI and NL Analyst.
  - **Rejected:** Adding new columns to `vendor_feedback_notes`; hardcoding rankings or vendor names in app code; letting an LLM score or average notes.

### Weighted Vendor Scorecard Award Logic (Commercial + Technical + Historical)
- **Choice:** Created `backend/app/services/scorecard_service.py` using pure Python `Decimal` math to rank vendors across **Commercial (35% default)** (`0.75 × line-by-line price index + 0.25 × basket coverage %`, configurable `tco_if_known | landed_if_known | base`), **Technical (35% default)** (mandatory compliance `60 pts` + verified unexpired proofs `25 pts` + optional completeness `15 pts`, auto-renormalized when a denominator is `0`), and **Historical (30% default)** (org-wide `compute_vendor_history_rankings()` average `[-2, +2]` mapped linearly to `[0, 100]`). Weights are editable per RFx (`rfx.award_scorecard_config_jsonb`, validated sum = `100%`, logged immutably to `audit_events` as `scorecard_config_updated`), and snapshots persist on `award_scenarios.scorecard_jsonb` upon `finalize_award()`. Missing pillars (e.g., new suppliers with zero org notes) remain `None` (`Insufficient Data`), renormalizing composite weights with `is_provisional_score=True` instead of faking `0` or `50`. Exposed identically to the **Award Memo** (`VendorScorecardPanel.tsx`) and the **NL Analyst** (`get_vendor_scorecard` tool).
- **Why:** Lowest unit price alone ignores failed mandatory proofs, missing lines, and chronic defect/delay history. On `RFx #1348`, Vendor C has the lowest average unit cost (`₹14.40/unit`, `78.57%` coverage), while **Vendor A** wins Best Overall (`94.17` vs `83.01`, `+11.16 pts`).
- **Tie-breaker fix:** `best_technical` and `best_historical` break ties by `(score desc, overall_score desc, vendor_code asc)` instead of reverse alphabetical order.
- **Rejected:** LLM-assigned vendor scores; faking `0`/`50` for unscored history; removing multi-vendor split-award subset scenarios.

### Shared Loaders, Analyst Chat Recent-First + Scroll-to-Bottom, & `/documentation` Sync
- **Choice:** Added tiny `DESIGN.md`-aligned `frontend/src/components/LoadingState.tsx` (`InlineSpinner`, `LoadingBanner`, `SkeletonCard`, `SkeletonGrid`, `SkeletonTable`) wired across all workspace tabs, drawers, modals, dashboard, settings, vendors, sharing, and collapsible panels. Updated `AnalystView.tsx` to load scrolled to the bottom (most recent messages), track bottom proximity (`<= 64px`), and render a circular floating `40×40` `#000000` `ArrowDown` button with unread badge when scrolled up. Synced `/documentation` (`docsContent.ts` + HTTP-safe clipboard textarea fallback in `DocumentationPage.tsx`) to `4. Resolve → 5. Compare`, weighted scorecard, final award, vendor history rankings, QGenerator MCP, and 16-turn analyst with zero `<a href="/sudo">` hyperlinks.
- **Why:** Prevents blank flashes on remote PostgreSQL / OpenAI latency, eliminates tedious scrolling on long analyst chats, and keeps docs accurate for the final milestone demo.
- **Rejected:** Heavy third-party skeleton/chat libraries; linking `/sudo` from buyer-facing docs.


## 2026-12-31 — Mixed-SKU Nullable Dimensions & Consumable UOMs in Extraction/Normalization
- **Choice:** Format nullable `ply`/`L×W×H` safely in `_format_rfx_line_for_match()`, allow `NormalizationInput.rsc_spec: RscBoxSpec | None`, pass `line_uom`, and accept `per_roll`, `per_meter`, `per_set` plus direct 1:1 `per_kg` when `line_uom == 'kg'`. Flag mismatches (`unit_mismatch`) and missing weights (`weight_unavailable`) as `ambiguous`.
- **Why:** Non-box consumables (`PKM-TAP-05`–`PKM-LBL-10`) in `RFx #1349` caused HTTP 500 `TypeError: int(None)` after Pass 1 extraction succeeded, and would next hit `decimal.InvalidOperation` in `recalc_service.py` and reject `per_roll` / native `per_kg` quotes.
- **Rejected:** Coalescing `NULL` dimensions to `0` (corrupts RSC math and LLM matching), requiring non-null box dimensions on consumables, or swallowing errors with broad `try/except`.


## 2026-12-31 — Latest-Doc → Email-Body Compare → Decide, Ignore & Re-ingest
- **Choice:** Auto-activate the latest uploaded document ONLY when comparing the email body against the latest doc yields zero conflicts, zero supplemental missing-item quotes, and zero prompt-injection hits; otherwise hold in `pending_review`. Added first-class `status='ignored'` (**Ignore / Do Not Consider**) and `POST /api/rfx/{rfx_id}/documents/{document_version_id}/reingest` from immutable `document_blobs`.
- **Why:** Vendors sometimes send updated sheets alongside clarifying/conflicting email text or missing-item addendums; procurers also need a way to disregard noisy emails and retry failed extractions without hitting SHA-256 deduplication.
- **Rejected:** Always silently overwriting accepted quotes while ignoring email body text; hard-deleting `extracted_values` on re-ingest; encoding `ignored` inside `rejected`.

## 2026-12-31 — Global Slide-Over Procurement Agent Drawer + Confirmation-Gated Action Proposals
- **Choice:** Make the floating circular orb open a global slide-over Agent Drawer on ALL 6 stages (keeping side-by-side Analyst on Stage `6. Award`). Added `list_revisions_and_emails` and `propose_action` (`POST /api/rfx/{rfx_id}/agent/execute-action`) executing only after explicit buyer click confirmation. Restored `RFx #1343` (5 vendors, 30 lines, 10 questions).
- **Why:** The agent was previously trapped inside Stage 6 and strictly read-only. Buyers need natural-language analysis, charts, exports, revision/email inspection, and confirmation-gated actions across the entire workflow.
- **Rejected:** Allowing LLM tool calls to execute DB mutations without buyer confirmation (violates untrusted-data and audit rules).


## 2026-12-31 — Antigravity-IDE-Style Docked RFx Agent Sidebar & Modular `agent_skills/`
- **Choice:** Replace the floating orb/drawer and duplicate Stage 6 chat pane with a persistent, docked, collapsible, drag-resizable (`340px–640px`, `Cmd/Ctrl+J`) Agent sidebar mounted strictly inside `/rfx/{uuid}`. Organize all RFx-scoped tools into modular `backend/app/services/agent_skills/` modules with natural-reference resolvers, add live `activity` & `checklist` endpoints, `line_import_service.py` (preview-then-commit BOQ import), and mandatory custom-input `InteractivePromptCard`s.
- **Why:** Allows buyers to view every live RFx update, work through pending actions, upload files (quotes, certs, new vendors, BOQ lines), answer clarifying questions with custom inputs, and perform all RFx actions directly from chat without leaving the stream.
- **Rejected:** Monolithic single-file tool dispatcher; keeping duplicate chat panes on Stage 6; showing the RFx sidebar on org-wide pages; SSE over Neon serverless Postgres (chose `4s` incremental polling paused when tab is hidden).

## 2026-12-31 — PostgreSQL-Backed 2-Worker Queue System, Action Feedback & Bulk Decisions (50+ Items)
- **Choice:** Add `background_jobs` inside `DB_SCHEMA` with atomic `FOR UPDATE SKIP LOCKED` claiming, `WORKER_CONCURRENCY=2` (`worker-1`, `worker-2`), instant `threading.Event` wakeup with `2.0s` idle poll fallback (gentle on remote pooled Neon PostgreSQL), heartbeat + stale-lease recovery (`WORKER_STALE_LEASE_SECONDS=300`), transaction-scoped `pg_advisory_xact_lock` inside `run_recalculation()` so both workers can run extraction in parallel without racing on `is_current` flags, optional standalone CLI (`python -m backend.app.worker`), and live `QueueStatusBar` drawer (`W:busy/2 · Q:queued`).
  - **Why:** Reuses PostgreSQL as the sole durable source of truth with zero extra infrastructure (no Redis/Celery). Upload binaries commit synchronously to immutable `document_blobs` before enqueueing so nothing is lost on restart. Queue-by-default for UI calls + opt-in `async_job` query/form flag preserves backward compatibility for existing scripts/tests.
  - **Rejected:** Redis/Celery (unneeded external broker); FastAPI `BackgroundTasks` (unbounded concurrency, no queue order, lost on crash); in-memory queue only (non-durable).
- **Choice:** Add inline **"Feedback / Other Task"** input on every Proposed Action card (`AgentSidebar.tsx` + `AnalystView.tsx`), a filterable **`BulkDecisionModal.tsx`** (`GET /api/rfx/{id}/agent/decision-items`, `POST /api/rfx/{id}/agent/bulk-decide`) supporting 50+ open issues, price confirmations, unanswered questions, and pending revisions with ONE consolidated recalc (auto-enqueueing batches `> 10` onto the 2 workers), and tailored `interactive_options` on `build_rfx_review_summary()` pointers.
  - **Why:** Buyers need to pivot proposed AI actions with custom instructions and enter decisions across 50+ line items/questions cleanly without N× recalculation thrash.
- **Choice:** Render completed (`done`) and cancelled (`dismissed`) chat actions as compact collapsible emerald/slate receipt rows (`COMPLETED` / `CANCELLED` with timestamps, persisted per RFx in `localStorage`) distinct from pending indigo **`ACTION REQUIRED`** cards, and pin any unanswered expected reply directly above the composer (`Pending Your Answer` + `Jump ↑`).
  - **Why:** Prevents buyers from confusing already-executed actions with pending ones or losing track of clarifying questions in long streams.
- **Choice:** Separate `AgentSidebar.tsx` strictly into **`Chat | Updates | Actions | Review`** (removing `All` and removing pinned checklist/review boxes from above the chat stream). Auto-refresh `Actions` and `Review` on switch + every `8s` while visible, remove resolved/dismissed actions and zero-count review groups immediately, and make clicking any action/review item attach it as the active **Chat Context** chip and switch to `Chat`.
  - **Why:** Keeps `Chat` uncluttered, eliminates duplicate action cards, ensures resolved work vanishes immediately, and lets buyers ask questions about a specific action/review in one click.

## 2026-12-31 — Live-Session Updates, `HTTP 404` Polling Guard, Review Summary & Pending Answer Dock
- **Choice:** Switch Agent Sidebar `Updates` tab to **live-session-only logs** (`SUCCESS | FAILURE | WARNING | INFO`, `8s` quiet incremental polling, auto-stop with manual `Retry` on `HTTP 404` instead of endless storming), add grouped `GET /api/rfx/{rfx_id}/agent/review-summary` + `summarize_review_queue` with **`Explain` (`?`)** modals, and pin an amber **`Pending Your Answer`** dock directly above the composer in `AgentSidebar.tsx` and `AnalystView.tsx` (persisting across scroll, filters, and reloads with expected input-type pill, quick-click option chips, `Attach Expected File`, `Jump ↑` highlight, and collapsed-rail count).
  - **Why:** Prevents noisy 404 retry loops when running against an older backend, keeps `Updates` focused on real-time task status instead of dumping stale history, gives buyers transparent explanations before confirming actions, and guarantees unanswered expected questions or approvals are never buried while scrolling.
  - **Rejected:** Auto-polling forever on `404`; burying interactive questions inside scroll history; creating a separate modal that blocks reading chat context.
