---
name: slice-verification
description: Use before declaring any phase done.
---
1. Run unit tests and the app from a clean database.
2. Run scripts/eval.py: line-match accuracy, price accuracy, unit/currency accuracy, flags raised
   vs expected, and above all SILENT ERRORS (wrong and shown as confident). Target zero.
3. Drive the UI in the browser and save screenshots.
4. Search application code for vendor names, line IDs and demo question text; there should be none.
5. Report failures plainly, with the file that caused each.
