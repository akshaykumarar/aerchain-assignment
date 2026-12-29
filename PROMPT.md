You are my senior product engineer. We are building a take-home assignment that will be judged in a
live demo the evaluators drive themselves. Read docs/BRIEF.pdf, AGENTS.md and .agents/skills/.

GOAL
One flow, end to end, for an Indian category buyer purchasing 30 lines of corrugated packaging:
1. Co-pilot: the buyer talks an RFx into existence (scope, lines, questionnaire, terms). Chat on the
   left, an editable structured RFx on the right. It asks only for what is missing and material
   (for example box weight or GSM, delivery point, freight and tax basis). Buyer approves.
2. Send: stubbed email. An outbox shows the five messages; an inbox takes replies, including any
   file an evaluator uploads live.
3. Read: xlsx, pdf, docx, phone photo and plain email become structured data with evidence.
4. Compare: 30 lines x 5 vendors in INR per piece. Cell status is visible by colour AND label.
   Clicking a cell shows the source snippet or image next to the conversion steps. Questionnaire
   results and attachments sit alongside.
5. Resolve: an issues queue ranked by rupee impact. For each, the buyer can confirm, correct,
   set an assumption or generate a clarification email. Changes recalculate everything and are
   logged.
6. Ask: a natural-language analyst with text, tables, charts and Excel export.
7. Award: a recommendation memo with scenario comparison, exclusions with reasons, assumptions,
   open issues and savings against last year (only on lines where both exist). If a material issue
   is open, the memo is marked PROVISIONAL.

QUALITY BAR
A buyer with INR 4 crore at stake should be able to check any number in two clicks. Being wrong and
confident is the worst failure; "I don't know, here is what I need" is a good result.

PHASES (stop for my review after each)
0. Plan: architecture, data model (RFx, line, vendor, document version, extracted value,
   evidence, issue, decision log), screens, risks, and questions for me. No code yet.
1. Dataset, ground truth and eval script.
2. Extraction for all five formats. Show the eval report. Do not move on with silent errors.
3. Normalization and comparison grid with evidence drawer.
4. Issues queue, questionnaire gate and award scenarios.
5. Analyst.
6. RFx co-pilot and stubbed send/receive.
7. Hardening: unseen files, blurry photo, duplicate and revised quotes, instructions hidden in a
   document, model timeout, invalid model output. Then README, docs/NOTE.md (one page: decisions
   and deliberate omissions) and a demo script.

OUT OF SCOPE unless I ask: authentication, multi-tenant, real SMTP, ERP integration, negotiation
bots, more categories.

Start with phase 0 only.
