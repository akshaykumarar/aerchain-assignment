# Final 10-SKU Demo Packet — RFx #1349

**Do NOT auto-ingest** — all files below are prepared for your **manual live ingestion** during the demo.

- **RFx Reference:** `RFx #1349` (`155ce4de-5f46-46cf-b3f7-892cdc0c06c1`)
- **Title:** Annual Mixed Packing Materials Supply — Bengaluru (10 SKUs)
- **Delivery Office:** Bangalore HQ & Plant (BLR-01, Karnataka, IN)
- **Org FX Defaults:** `1 USD = ₹95.00` · `1 EUR = ₹100.00`
- **Questionnaire:** 6 questions (`Q1–Q5` mandatory, `Q6` optional; locked read-only)
- **Fake SMTP Invites Sent:** 10 stubbed Outbox emails (`0` inbound replies, `0` ingested documents)
- **QGenerator MCP Run:** Status: `succeeded` | Artifacts: `92` | AI enabled: `True` | `PKM-*` SKU hits in MCP sample: `0`
  - *Note:* Raw MCP downloads (if retrieved) live separately under `data/e2e_runs/final-10sku-packing-blr-mcp/` so you can inspect them independently without polluting the aligned 10-SKU upload packets.

## Folder Map (10 Vendors + Live Drop-Ins)

| Folder | Vendor | File(s) | What It Demonstrates |
|---|---|---|---|
| `01_vendor_A_sahyadri/` | **A** — Sahyadri Packwell Industries | `sahyadri_packwell_10sku_quote.xlsx` | Clean baseline, 2-sheet Excel, merged headers, subtotal rows, **per 100 pcs** on boxes, all 6 Qs (`Q3: Yes`) |
| `02_vendor_B_apex/` | **B** — Apex Corrugators Export | `apex_usd_quote.pdf` | **USD FX** (`× ₹95`), **conditional 4% volume rebate footnote**, **`Q3: No`** → **Disqualified** |
| `03_vendor_C_deccan/` | **C** — Deccan Boxcraft LLP | `deccan_prose_proposal.docx` | Prose `.docx`, **missing 2 SKUs**, **ambiguous `per bundle`** (`PKM-BOX-02`, `PKM-TAP-05`), **GST-inclusive back-out** |
| `04_vendor_D_shree_ganesh/` | **D** — Shree Ganesh Kraft | `shree_ganesh_rate_card_photo.jpg` | **PHOTO-ONLY #1** (tilted/warped JPEG), **6 of 10 SKUs**, boxes priced **per kg**, **missing Q1/Q2/Q3/Q5** |
| `05_vendor_E_western/` | **E** — Western Paper Packaging | `western_paper_reply.eml` | Short `.eml`, **missing 4 SKUs**, **conflicting duplicate `PKM-BOX-01` line**, freight extra, **missing mandatory Qs** |
| `06_vendor_E2E-A_kaveri/` | **E2E-A** — Kaveri Value Cartons | `kaveri_messy_quote.xlsx` | Messy Excel, **exact + conflicting repeated SKU rows** (`PKM-TAP-05`, `PKM-BOX-04`), tiered qty pricing note |
| `07_vendor_E2E-B_meridian/` | **E2E-B** — Meridian Express (BLR) | `meridian_blr_quote.pdf` | Same-state Bengaluru local supplier (`₹0` freight, 3-day lead time), **per 1,000 pcs** on `BOX-02`/`BOX-04` |
| `08_vendor_E2E-C_vindhya/` | **E2E-C** — Vindhya Bulk (Indore) | `vindhya_addendum.docx` + `vindhya_cover.eml` | Mixed **`per dozen` (12 rolls)** on tapes/labels, **missing `PKM-BBL-09`**, all GST-inclusive, ₹1.40/unit freight |
| `09_vendor_E2E-D_konkan/` | **E2E-D** — Konkan Integrated | `konkan_eur_quote.pdf` | **EUR FX** (`× ₹100`), **European comma decimals** (`0,48`), **substitute spec** on `PKM-TAP-06`, missing `PKM-LBL-10` |
| `10_vendor_E2E-E_narmada/` | **E2E-E** — Narmada FlexiPack | `narmada_whatsapp_slip_photo.jpg` | **PHOTO-ONLY #2** (sparse mobile-snap slip), **only 5 consumables**, no boxes/labels, missing origin & lead time |
| `11_live_demo_drop_ins/` | **Live Adversarial Demo** | 3 drop-in files | Upload **after** initial ingestion: (1) SHA-256 duplicate, (2) Revised `v2` (`pending_review`), (3) Prompt injection |

See `docs/DEMO_SCRIPT_FINAL_10SKU.md` for the full 10–12 min presenter script and exact upload order!
