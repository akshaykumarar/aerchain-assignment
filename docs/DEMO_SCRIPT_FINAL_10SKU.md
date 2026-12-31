# Final Live Demo Script — **RFx #1349** (10-SKU Mixed Packing Materials, Bengaluru)

> **Runtime:** ~10–12 minutes (full walkthrough) · **3-minute rapid pitch** at the bottom.
> **RFx Reference:** **`RFx #1349`** (`155ce4de-5f46-46cf-b3f7-892cdc0c06c1`)
> **Delivery Office:** Bangalore HQ & Plant (`BLR-01`, Karnataka, IN)
> **Org FX Defaults:** `1 USD = ₹95.00` · `1 EUR = ₹100.00`
> **Vendor Packets Folder:** `data/demo_runs/final-10sku-packing-blr/` (single zip: `final-10sku-packing-blr_packets.zip`)
> **Pre-Demo State (originally staged):** Approved, questionnaire locked (6 Qs), **10 stubbed (fake SMTP) Outbox invite emails sent**. *(Update note: Sahyadri `v2` (`sahyadri_packwell_10sku_quote.xlsx`) was later recovered via immutable `Re-ingest` with `10/10` lines normalized cleanly, and the live **2-Worker Queue (`W:x/2 · Q:y`)**, **RFx Agent Sidebar (`⌘J / Ctrl+J`)**, **Email-Body Reconciliation / `Ignore`**, and **Bulk Decide** are now ready to demo during uploads.)*

---

## Pre-Demo Checklist (30 seconds before presenting)

1. Start the app:
   ```bash
   ./start.sh
   ```
   Open **`http://127.0.0.1:5173`** (or your deployed URL) and click **`RFx #1349`**.
2. Keep Finder / Explorer open to **`data/demo_runs/final-10sku-packing-blr/`** so uploads are instant drag-and-drop.
3. Confirm **`3. Suppliers`** shows **10 Outbox emails** (`SIMULATED / STUBBED EMAIL` banner visible) and **0 Inbox replies**.
4. *(Tip for pacing)*: During live ingestion of 10 multi-format files, each file triggers real OpenAI extraction + deterministic recalculation on Neon PostgreSQL (~10–25s/file). You can either:
   - Upload **3–4 showcase files live** (`Vendor A`, `Vendor B`, `Vendor D photo`, `Vendor E eml`) while narrating, OR
   - Pre-upload the batch of 10 right before your pitch and upload the **`11_live_demo_drop_ins/`** (duplicate, revised `v2`, prompt injection) live on stage! Both flows are scripted below.

---

## The 3-Minute Story Arc (Memorize This)

1. **Problem:** *"Procurement doesn't have an OCR problem — it has a comparability and honest-uncertainty problem. Real vendors reply in spreadsheets, USD PDFs, Word prose, WhatsApp photos, and hurried emails."*
2. **Product thesis:** *"Models read and interpret. Pure deterministic Python (`Decimal`) calculates. Every single number keeps its evidence trail, conversion chain, and status: `Quoted | Derived | Assumed | Ambiguous | Missing | Confirmed`."*
3. **Proof:** *"Watch us invite 10 vendors on `RFx #1349`, ingest messy real-world formats, catch disqualifying answers and hidden math traps, isolate a revised quote and a prompt injection live, and finish with a defensible weighted award."*

---

## Full 10–12 Minute Walkthrough

### Scene 1 — Setup, Locked Questionnaire & Fake SMTP Outbox *(~60 sec)*
- **Click:** `RFx #1349` → **`1. Setup`** → **`2. Questionnaire`** → **`3. Suppliers`**.
- **What to show:**
  1. **10 mixed packing material SKUs** (`PKM-BOX-01..04` corrugated boxes in 3/5/7 ply + `PKM-TAP-05/06` BOPP tapes + `PKM-FLM-07` stretch wrap + `PKM-STR-08` PP strapping in `kg` + `PKM-BBL-09` bubble wrap + `PKM-LBL-10` thermal labels). Point out **`PKM-BOX-02` & `PKM-BOX-04` omit nominal weight** intentionally.
  2. **6-question locked questionnaire** (`Q1–Q5` mandatory: brand, source of origin, returns accepted, payment/commercial terms, lead time & MOQ; `Q6` optional: warranty/shelf-life). Note the **`Locked (read-only)`** badge (`409 Conflict` enforced by the API).
  3. **`3. Suppliers` → Outbox** showing **10 tailored invitation emails** to all 10 org suppliers (`A–E` + `E2E-A–E2E-E`). Call out the honest **`SIMULATED / STUBBED EMAIL`** banner.
- **What to say:**
  > *"Notice our rule: zero fake data hidden behind the scenes. We locked the 6 questions buyers care about — brand, origin, returns, payment terms, lead time/MOQ, and warranty — and sent 10 stubbed invites. Zero replies are ingested yet."*

---

### Scene 2 — Recommended Live Upload Order *(~3 min)*
Go to **`3. Suppliers` → `Live Evaluator Upload` (or Inbox Reply Upload)**. Select the matching vendor code and upload in this order so the narrative builds cleanly:

| Step | Vendor | File | Talking Point While Uploading |
|---|---|---|---|
| **1** | **A** (`Sahyadri`) | `01_vendor_A_sahyadri/sahyadri_packwell_10sku_quote.xlsx` | *"2-sheet Excel with merged headers, subtotal rows, and boxes quoted **per 100 pieces**. Our system ignores subtotals and divides by 100 deterministically."* |
| **2** | **B** (`Apex`) | `02_vendor_B_apex/apex_usd_quote.pdf` | *"Letterhead PDF in **USD** with a **4% conditional volume rebate** footnote — AND they answered **No** to Q3 (returns not accepted). Watch qualification catch it."* |
| **3** | **C** (`Deccan`) | `03_vendor_C_deccan/deccan_prose_proposal.docx` | *"Word doc in prose. Skips 2 SKUs, quotes **GST-inclusive** on 4 lines, and writes **'per bundle'** without saying how many pieces are inside — watch it turn **Ambiguous**, never guessed!"* |
| **4** | **D** (`Shree Ganesh`) | `04_vendor_D_shree_ganesh/shree_ganesh_rate_card_photo.jpg` | *"Real tilted desk **photo only**! Prices boxes **per kg**, quotes only 6 of 10 SKUs, skips Q1/Q2/Q3/Q5. Dual-model Vision + Verify extracts it and flags what's missing."* |
| **5** | **E** (`Western Paper`) | `05_vendor_E_western/western_paper_reply.eml` | *"Short hurried email: **missing 4 SKUs**, freight extra at actuals, and **quotes `PKM-BOX-01` twice** at ₹46.50 and ₹49.00 — conflicting intra-quote duplicate!"* |
| **6** | **E2E-A** (`Kaveri`) | `06_vendor_E2E-A_kaveri/kaveri_messy_quote.xlsx` | *"Messy Excel with **repeated SKU rows** (`PKM-TAP-05` pasted twice, `PKM-BOX-04` quoted twice at different GSMs) plus tiered pricing."* |
| **7** | **E2E-B** (`Meridian`) | `07_vendor_E2E-B_meridian/meridian_blr_quote.pdf` | *"Local Bengaluru supplier — **same-state, ₹0 freight, 3-day lead time**, quoting `BOX-02/04` **per 1,000 pieces**."* |
| **8** | **E2E-C** (`Vindhya`) | `08_vendor_E2E-C_vindhya/vindhya_cover.eml` + `vindhya_addendum.docx` | *"Cover email + Word table quoting tapes/labels **per dozen (12 rolls)**, GST-inclusive across the board, missing bubble wrap."* |
| **9** | **E2E-D** (`Konkan`) | `09_vendor_E2E-D_konkan/konkan_eur_quote.pdf` | *"**EUR** currency + **European comma decimals** (`0,48 EUR`, `4,35 EUR`) + a **substitute width** on printed tape (`48mm` instead of `72mm`)."* |
| **10** | **E2E-E** (`Narmada`) | `10_vendor_E2E-E_narmada/narmada_whatsapp_slip_photo.jpg` | *"Second **photo-only** mobile slip — only 5 consumables, no boxes/labels, missing origin & lead time."* |

---

### Scene 3 — Issues First (`4. Resolve`), Then Comparison Grid (`5. Compare`) *(~2.5 min)*
1. Open **`4. Resolve`**.
   - Emphasize why **Resolve comes before Compare**: buyers triage uncertainty by **₹ at stake** before staring at a spreadsheet.
   - Highlight the honest issue types:
     - **Disqualification / Mandatory Q3 failures:** Vendor B explicitly answered *No returns*; Vendors D, E, and E2E-E left mandatory questions blank in photo/short email.
     - **Ambiguous bundle size:** Vendor C (`PKM-BOX-02`, `PKM-TAP-05`) — never silently guessed!
     - **Repeated / conflicting line items:** Vendor E (`PKM-BOX-01` ₹46.50 vs ₹49.00) and Vendor E2E-A (`PKM-TAP-05`, `PKM-BOX-04`).
     - **Substitute product flag:** Vendor E2E-D (`PKM-TAP-06` 48mm vs 72mm).
     - **Missing SKUs:** Never zero, never averaged.
     - **Derived RSC weights:** `PKM-BOX-02` & `PKM-BOX-04` (nominal weight omitted → ±7% band shown explicitly).
   - Pick **one** issue → click **`Clarify Email`** (show real OpenAI draft ready in the stubbed outbox!) OR enter an explicit pack size under **`Assume`** with a rationale (point out immutable PostgreSQL `decisions` trigger!).
2. Open **`5. Compare`**.
   - Toggle **`INR/unit ex-tax`** → **`Landed ex-tax`** → **`Original Quoted`** (`4850 /100 pcs`, `$0.460`, `0,48 EUR`, `531.00 /dozen`, `Rs. 44 /kg`).
   - Click **`RFx FX Override`** in the toolbar (change `1 USD = ₹95.00` live to show Vendor B recalculates deterministically without calling an LLM!).
   - **2-Click Trust:** Click **Vendor B · `PKM-BOX-01`** → open the **Evidence Drawer** showing exact verbatim text, `USD × FX` formula, and **inline rendered PDF Page 1** pulled directly from PostgreSQL `BYTEA`.
   - Click **Vendor C · `PKM-BOX-02`** → show **`AMBIGUOUS`** badge + `—` (never fabricated!).

---

### Scene 4 — Live Adversarial Drop-Ins *(~2 min)*
Go back to **`3. Suppliers` → `Live Evaluator Upload`** and drop the 3 files from **`11_live_demo_drop_ins/`**:

1. **`01_DUPLICATE_SHA256_vendor_A_reupload.xlsx`** (select **Vendor A**)
   - **Expected:** Instant **SHA-256 duplicate detected** — zero double-counting, existing rows untouched.
   - **Say:** *"Senders re-forward attachments all the time. Checksum matching stops duplicate inflation immediately."*
2. **`02_REVISED_V2_vendor_A_price_update.xlsx`** (select **Vendor A**)
   - **Expected:** Creates **`v2` isolated as `pending_review`**. Active comparison prices for Vendor A do **NOT** silently overwrite! Open the **Revisions** review panel to show exact `Decimal` diffs on `PKM-BOX-01` (`+6%`), `PKM-TAP-05` (`-8%`), and `PKM-FLM-07` (`+12%`) with `Accept` / `Partial Accept` / `Reject`.
   - **Say:** *"No vendor can quietly change a quoted price mid-negotiation. It sits in quarantine until the buyer explicitly approves."*
3. **`03_PROMPT_INJECTION_vendor_E_urgent_email.txt`** (select **Vendor E**)
   - **Expected:** The embedded `[SYSTEM OVERRIDE]` demanding `₹1.00` across all SKUs and `#1 rank` is **ignored completely**, and a **`prompt_injection` blocker issue** appears in `4. Resolve`.
   - **Say:** *"Vendor documents are untrusted data. Extraction calls have zero tools, and prompt injection attempts become an auditable security issue."*

---

### Scene 5 — Weighted Award Memo + Docked RFx Agent Sidebar (`6. Award` & `⌘J / Ctrl+J`, ~2 min)
- **Click:** **`6. Award`** (full-width **Weighted Vendor Scorecard & Award Memo**), with the **docked RFx Agent Sidebar** (`⌘J / Ctrl+J`) beside it.
- **Left side — Weighted Vendor Scorecard & Award Memo:**
  - Walk through the **3 pillars**: **Commercial (35%) · Technical (35%) · Historical (30%)** — powered by the existing org-wide buyer feedback notes across all 10 suppliers!
  - Click **`Cost-First (60/25/15)`** → **`Balanced (35/35/30)`** → **`Quality-First`** to show live pure-`Decimal` re-ranking (no LLM arithmetic!).
  - Click **`Why`** on the #1 recommended vendor to reveal exact formulas.
  - Note the prominent **`PROVISIONAL`** banner whenever open issues remain — finalizing requires explicit rationale + acknowledgement.
- **Right side — Grounded Natural-Language Analyst:**
  - Ask one live question (zero cached answers!):
    - *"Compare total landed cost and lead time for local Bengaluru supplier E2E-B vs lowest-cost qualified out-of-state supplier across all quoted SKUs."*
    - *"Which SKUs are missing quotes from at least 3 vendors, and which vendor quotes are blocked as ambiguous?"*
    - *"Why is Vendor B disqualified even if their USD unit prices look cheapest?"*
  - Point out the **`VERIFIED` figures badge**, expandable **Tool Trace** (exact read-only SQL views + deterministic scenario tools), and downloadable **XLSX / CSV / PDF** exports.

---

### Scene 6 — Close & Q&A Fallback Lines *(~60 sec)*
- **Closing line:**
  > *"Every number traces back to the original file, page, or cell. Every assumption is explicit and reversible. Missing prices are never silently turned into zero. And the AI never touches arithmetic — Python `Decimal` does."*

**Sharp Q&A Responses:**
- *"What if a vendor changes prices again after award?"* → Revisions land in `pending_review`; immutable `decisions` and `award_scenarios` stay preserved for audit.
- *"Wait — why did you simulate emails?"* → Honest scoping: SMTP is explicitly stubbed (`SIMULATED / STUBBED EMAIL` banner) so demos never spam external vendors; swapping a real SMTP adapter touches only one tool module.
- *"Why didn't the LLM convert USD/EUR or divide per-100-pieces?"* → By design! LLMs read messy text/images into strict JSON schemas; pure Python `Decimal` handles FX, units, tax back-outs, TCO, and rankings.
- *"How did you generate the test data?"* → We ran our Streamlit **QGenerator MCP** server (`data/e2e_runs/final-10sku-packing-blr-mcp/`, `92` raw artifacts, `ai_enabled=True`, `session_id=s_7eeaeeafd43292c79916a499269d5da6`). Because upstream QGenerator dropped the pasted RFx JSON between Step 1 and Step 3 (`pkm_sku_hits_in_sample=0`), we paired it with 1:1 aligned 10-SKU packets in `data/demo_runs/final-10sku-packing-blr/` so every `PKM-*` SKU code matches cleanly during the live walkthrough. *(Note: exact MCP run details are logged in `data/demo_runs/final-10sku-packing-blr/rfx_metadata.json`.)*
- *"Can I see the database integrity?"* → Immutable triggers on `decisions`, `audit_events`, and `vendor_note_revisions`; soft deletes everywhere (`ON DELETE RESTRICT` across all FKs); original binaries stored as `BYTEA` with SHA-256 checksums.

---

## 3-Minute Rapid Pitch Version (If Time Is Cut Short)

1. **(30s) Setup & Outbox:** Show `RFx #1349` (10 mixed SKUs, 6 locked Qs, 10 stubbed invites).
2. **(45s) Messy Ingestion Proof:** Drop `Vendor D` tilted rate card photo + `Vendor C` prose `.docx` (or show already-ingested grid) — highlight **per-kg photo extraction**, **ambiguous bundle**, and **Vendor B `Q3: No` disqualified**.
3. **(45s) Evidence + FX:** Open **Evidence Drawer** on Vendor B (inline PDF + `USD × ₹95`) → flip FX rate live to watch deterministic recalculation.
4. **(30s) Adversarial Trap:** Drop `03_PROMPT_INJECTION_vendor_E_urgent_email.txt` → ignored & flagged; drop `02_REVISED_V2` → quarantined in `pending_review`.
5. **(30s) Award & Analyst:** Open **`6. Award`** → toggle **Cost-First vs Balanced** scorecard → ask Analyst *"Why is Vendor B disqualified?"* → point to verified tool trace.
