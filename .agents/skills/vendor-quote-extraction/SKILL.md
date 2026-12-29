---
name: vendor-quote-extraction
description: Use when building or changing anything that reads vendor responses (xlsx, pdf, docx, photo, eml), maps them to RFx line items or assigns confidence.
---
# Extraction pipeline
1. Ingest: hash and store the original. Never overwrite; a resend is a new version.
2. Render to model-readable form: xlsx as cell-addressed grid (all sheets, merged and hidden cells
   noted); pdf as text plus page images (footnotes matter); docx as paragraphs and tables;
   photo as the original image (auto-rotate from EXIF only); eml as body plus attachments.
3. Extract to a strict schema, verbatim: item as written, price string, currency, unit basis,
   evidence location. Also header terms: discounts and their conditions, freight, tax, validity,
   payment, lead time, MOQ, references such as "same as last year", questionnaire answers.
4. Match to RFx lines in a separate call, using size, ply, flute, GSM and print. Return candidates
   and the reason. Unmatched vendor rows are kept and shown.
5. Verify independently: deterministic checks (string exists in source, unit plausible, price
   within a band of the other vendors, line counts) and a second model pass for images.
Confidence comes from these checks, not from a self-reported percentage.
When two readings are possible, store both and raise an issue with the rupee difference.
