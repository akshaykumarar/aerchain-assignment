# Live Evaluator Demo Script — *Kill the Quote Spreadsheet*

Total runtime: **~6–8 minutes** (fully live against Neon PostgreSQL + OpenAI).

## Pre-Demo Start
```bash
# Terminal 1 — FastAPI backend (auto-creates schema `aerchain` if missing)
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React + Vite UI
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```
Open **`http://127.0.0.1:5173`**. Confirm all 6 tabs load with zero errors (`Co-pilot`, `Comms (Stubbed)`, `Comparison Grid`, `Issues`, `Analyst`, `Award Memo`).

---

## Walkthrough Sequence

### 1. Comparison Grid & 2-Click Trust (~90s)
1. Highlight the 4 KPI tiles (**Best Qualified Split ₹3.66 Cr base**, **3/5 Qualified**, **128 Derived / 15 Assumed / 3 Ambiguous / 4 Missing**, **37 Open Issues**) and the **5 Vendor Qualification Cards**:
   - **Vendor B** (`Apex Corrugators`, cheapest standalone in USD!) is **DISQUALIFIED**: expired `ISO_9001` (`2025-11-30`) + promised-but-absent `ECT_TEST`.
   - **Vendor C** (`Deccan Boxcraft`) is **QUALIFIED** despite an expired *optional* `FSC` cert (warning only — shows mandatory vs optional gating!).
   - **Vendor E** (`Western Paper`) is **DISQUALIFIED**: `ECT_TEST` promised "next week", absent + Q6/Q9/Q10 blank.
2. Click **Show questionnaire details** to display the 10-question matrix with `verified`, `expired_doc`, and `missing_doc` pills.
3. Toggle **`Landed ex-tax`** (Vendor D jumps `+₹0.85/pc`; B/C/E honestly show **`Freight ?`**) → **`Original Quoted`** (shows `638 /100 pcs`, `$0.0657`, `Rs. 179.50 /bundle`, `Rs. 42/kg`, `38` email snippet) → back to **`INR/pc ex-tax`**.
4. **2-click Evidence verification:**
   - Click **Line #1 · Vendor B (`₹5.68`)** → inspect exact USD×FX step (`$0.0657 × ₹86.50`), verbatim quote, and **inline rendered PDF Page 1 preview** from PostgreSQL `BYTEA`.
   - Click **Line #6 · Vendor C (`AMBIGUOUS`)** → show `—` (never fabricated!) and `"Quoted per_bundle without pieces-per-pack stated"`.

### 2. Issues Queue & Immutable Decisions (~60s)
1. Open **`Issues`** tab — sorted by **₹ at stake** (`₹13.50 Cr` open blocker+material exposure).
2. Point out top items: Vendor B/E mandatory failures, **Vendor C unstated bundles (L17, L6)**, **freight extra unknown**, **missing L14/L22/L29**, **RSC-derived weights (12 lines ±7%)**, and **4.5% conditional volume rebate**.
3. Pick any open issue → preview **`Clarify Email`** (real OpenAI draft saved to stubbed outbox!) OR enter a pack size under **`Assume`**, add a rationale, and note how PostgreSQL `decisions` logs it immutably and triggers full recalculation. *(Tip: click `Edit FX` in the top bar to show changing `1 USD = ₹86.50` recalculates Vendor B & conditional discount threshold live!)*

### 3. Award Memo & Conditional Rebate Trap (~60s)
1. Open **`Award Memo`** tab — point out the prominent amber **`PROVISIONAL RECOMMENDATION — NOT FINAL`** banner listing exact open blocker/material issues.
2. Compare the 5 exact scenarios:
   - **Cheapest Split — Qualified Only:** **₹3.81 Cr** (`A:1, C:2, D:27`, YoY savings **₹12.22 L on 26/30 comparable lines** — 4 new SKUs excluded!)
   - **Single Vendor — All Vendors (Checks Rebate):** click it! **Vendor B's 4.5% rebate (> USD 380,000) AUTOMATICALLY ACTIVATES** (`₹3.42 Cr`, `Rebate active: B`).
   - **Cheapest Split — All Vendors (Unfiltered):** **₹3.25 Cr** (`B + E`, ex-freight, disqualified) — **B's 4.5% rebate AUTOMATICALLY VANISHES** (`Rebate active: None`).

### 4. Grounded Natural-Language Analyst (~90s)
1. Click **`Analyst`** tab (or the floating circular `#000000` orb from any screen).
2. Show the pre-run session answering the VP's classic question:
   - **`10/10 FIGURES VERIFIED`** badge, clean Markdown, exact `₹38,139,660.00` split (`A/C/D`), **B & E excluded**, **3-bar Recharts chart**, persisted tables with **`XLSX`/`CSV`/`PDF` downloads**, and expandable **Tool Trace** showing exact SQL & `run_award_scenario` calls!
3. Ask any **unseen evaluator question** live, e.g.:
   - *"Which 5 lines have the largest price gap between Vendor A and Vendor D, and what is the rupee impact?"*
   - *"If we assume ₹1.80/pc freight for every vendor with unknown freight, how does the qualified split change?"*
   - *"Can you tell me the exact price for Vendor E on Line 30?"* (Should honestly say missing — no history!)

### 5. RFx Co-pilot & Stubbed Comms + Live Adversarial Upload (~90s)
1. Open **`Co-pilot`** → click **`Audit Missing Info`** (live `gpt-6.2-sol` immediately flags the 12 lines lacking nominal weight) → browse **30 Line Items** (`RSC est.`) and **Questionnaire (10)** toggles.
2. Open **`Comms (Stubbed)`** → note prominent **`SIMULATED / STUBBED EMAIL`** banner & Outbox showing all **5 tailored OpenAI vendor invite emails**.
3. Go to **`Live Evaluator Upload`** to demonstrate real adversarial handling:
   - Upload `data/generated/vendor_a/sahyadri_packwell_quote.xlsx` again → **duplicate SHA-256 detected, zero double-counting!**
   - Upload `data/generated/adversarial/vendor_a_revised_v2.xlsx` → **creates `v2`, preserves `v1`, raises `version_conflict` issues on lines 13, 14, 27!**
   - Upload `data/generated/adversarial/vendor_c_prompt_injection.txt` → **ignores the hidden `₹1.00 / Rank 1` override and flags a `prompt_injection` blocker issue!**

---

## Automated Verification Commands
```bash
.venv/bin/python scripts/eval.py --self-check
.venv/bin/python scripts/eval_db_report.py
.venv/bin/python scripts/eval_normalized.py
.venv/bin/pytest tests/ -v
```
