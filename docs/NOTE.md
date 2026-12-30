# Kill the Quote Spreadsheet — One-Page Product & Architecture Note

## The Thesis
The hard problem in procurement quote consolidation isn't OCR — it's **comparability and honest uncertainty**. A category buyer placing a **₹4 crore** corrugated packaging contract doesn't need a magical black-box table; they need to know *what was quoted, what was derived, what was assumed, what is missing, and how much money is at stake* — and verify any number in two clicks.

## Key Decisions (and Why)
1. **Models read; deterministic code calculates.** OpenAI reads messy vendor docs (`.xlsx`, `.pdf`, `.docx`, `.jpg`/`.jpeg`/`.png`, `.eml`/`.txt`) via strict JSON-schema structured outputs with **zero tools** granted during extraction. Every unit conversion, FX multiplication, GST back-out, RSC blank-weight estimate, conditional rebate, and award ranking runs in pure Python `Decimal` math backed by PostgreSQL `NUMERIC(20,6)`.
2. **Task-tiered OpenAI routing (benchmarked, not guessed).** Measured on our real 30-row Excel, default high-reasoning models timed out on 6.7k-token structured dumps while `gpt-5.4-mini` returned 30/30 rows in 26s, `gpt-4.1*` handled dense vision/footnotes reliably, `gpt-6-luna` (`reasoning_effort=low`) ran independent cross-model Pass-2 verification, and `gpt-6.2-sol` powered concise RFx Co-pilot & email drafting.
3. **PostgreSQL as the single auditable source of truth.** Even uploaded binaries live in an isolated `document_blobs (BYTEA)` table with SHA-256 deduplication and immutable versioning (`v1` → `v2`). Buyer decisions live in `decisions`, protected by a PostgreSQL `BEFORE UPDATE OR DELETE` trigger so audit history cannot be rewritten.
4. **Canonical uncertainty over fabricated confidence.** Every cell stores `stated | derived | assumed | ambiguous | missing | buyer_confirmed` and renders with **color + icon + explicit text label**. Confidence comes from deterministic checks (verbatim source hit, numeric parse, unit/pack plausibility, image 2-pass agreement) — never self-reported LLM percentages. Missing prices are never ₹0, never averaged, and never silently guessed.
5. **Exact scenario math over opaque solvers.** With 5 vendors, $2^5 - 1 = 31$ subsets lets us solve qualified-only, max-vendor, and exclusion constraints *exactly*, re-evaluating **conditional volume rebates** per scenario: Vendor B's 4.5% rebate (`> USD 380,000`) activates standalone (`₹3.42 Cr`) and **vanishes automatically in split awards**.
6. **Grounded NL Analyst without an agent framework.** A plain, readable `while` loop queries 6 read-only PostgreSQL views (`SET LOCAL TRANSACTION READ ONLY`, 5s timeout). Tables, `recharts` bars, and `XLSX`/`CSV`/`PDF` exports bind strictly to persisted `query_result_id`s, and a deterministic verifier checks every substantive number in prose against tool outputs (`10/10` verified).
7. **Untrusted vendor input.** Vendor files are wrapped in `<untrusted_vendor_document>` boundaries, run with zero tools, and scanned deterministically for override/ranking/spoofing directives.

## Deliberate Omissions (Scope Discipline)
- **Stubbed email plumbing (no real SMTP):** Clearly labelled `SIMULATED / STUBBED` in UI & README so engineering effort stayed on real AI loops.
- **No auth, multi-tenancy, ERP integration, or negotiation bots:** Out of scope for a single-buyer prototype.
- **No vector DB / RAG:** 30 lines × 5 vendors is structured relational data; SQL over views is exact, faster, and auditable.
- **No fake "simulated phone photo":** Clean printable Vendor D rate card PDF/HTML is retained as ground-truth reference; physical angled phone capture is left clearly pending rather than misrepresenting synthetic skew as real.

## Honest Limitations & What We Learned
- **Evaluation caught real edge bugs early:** Running automated ground-truth checks exposed (a) row-level `tax_basis_raw='inclusive'` contradicting header `"GST 12% Extra"`, (b) die-cut surcharge keywords sitting in `condition_text` rather than `raw_value`, and (c) `make_chart` binding to a 30-row allocation table instead of the vendor-split summary. Fixing them generically raised accuracy from `124/144` → **`144/144` (100.0%), `0` silent errors**.
- **Conservative false positives:** LLM injection scanning flagged Vendor A's hidden draft row (`"OLD DRAFT - IGNORE"`). Buyers can review and dismiss it with an immutable rationale; better noisy-safe than silently missing an attack.
- **Pending real physical photo:** Vendor D was validated via PDF and rendered PNG (2-pass vision), not yet a skewed indoor phone photo.

## Where the Interesting Problem Actually Lives
The hardest part wasn't reading Excel or PDFs — modern LLMs extract 30 rows accurately on the first try. **The real product problem is commercial state management under uncertainty:** knowing when a *conditional footnote rebate* disappears in a split, refusing to equate an *ex-works Vapi quote* with an *FOR Chakan landed quote*, treating a *promised-but-absent NABL ECT report* as a disqualification, and giving a buyer a **PROVISIONAL** stamp that tells them *exactly which 31 open items stand between a spreadsheet and a ₹4 crore PO*.

## Recent Evolution: Org-Wide Vendor Memory, TCO, Relative Rules & Honest UQ
- **Org-wide vendor memory (`/vendors`):** Buyer tribal knowledge (rough feedback notes, currency quirks, shipping responsibility, lead time, credit days, origin, tolls/duties) belongs to the entire organization, never just one RFx — cleaned via zero-tool AI preview with immutable revision history and strictly isolated from untrusted vendor files.
- **Default questionnaires & `.xlsx` template:** New RFx events auto-seed 10 editable org-default questions and stream a formula-injection-safe 4-tab vendor quotation workbook.
- **Relative rules & TCO:** Pure-`Decimal` resolution for `+10% vs last year`, `-15% plastics`, `+5% paper` vs `+10% packing tape` collisions (flagged `ambiguous`), plus tolls/duties, working-capital credit cost, lead-time delay cost (`0%` = disabled), and ranking-stability flip thresholds.
- **Honest UQ:** We ship multi-signal disagreement, empirical selective-prediction risk/coverage curves, and deterministic edge-case detectors (unit drift, tiered breaks, ambiguous lead-time ranges, substitute products, European comma decimal parsing) rather than faking formal Split Conformal Prediction guarantees on small non-exchangeable samples.
