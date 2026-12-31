export type DocGroupKey = "agent-workers" | "getting-started" | "orders-sellers" | "evaluation" | "analysis-sharing" | "reference";

export interface DocCallout {
  kind: "important" | "tip" | "stubbed";
  title: string;
  body: string;
}

export interface DocTable {
  caption?: string;
  columns: string[];
  rows: string[][];
}

export interface DocApiItem {
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  path: string;
  summary: string;
  headers?: string;
  bodyExample?: string;
  curlExample: string;
  notes?: string;
}

export interface DocSection {
  id: string;
  group: DocGroupKey;
  title: string;
  eyebrow: string;
  summary: string;
  keywords: string[];
  callouts?: DocCallout[];
  steps?: { title: string; detail: string }[];
  showStatusLegend?: boolean;
  tables?: DocTable[];
  apis?: DocApiItem[];
  relatedIds?: { id: string; label: string }[];
}

export const DOC_GROUPS: { key: DocGroupKey; label: string }[] = [
  { key: "agent-workers", label: "Agent & Workers" },
  { key: "getting-started", label: "Getting Started" },
  { key: "orders-sellers", label: "Orders, Sellers & Comms" },
  { key: "evaluation", label: "Comparison & Controls" },
  { key: "analysis-sharing", label: "Analysis & Sharing" },
  { key: "reference", label: "Reference & Troubleshooting" },
];

export const DOC_SECTIONS: DocSection[] = [
  {
    id: "agent-sidebar-bulk",
    group: "agent-workers",
    title: "RFx Agent Sidebar, Capabilities & Bulk Decisions",
    eyebrow: "Docked IDE-Style Workspace Agent · Start Here",
    summary:
      "Inside any active RFx (/rfx/{uuid}), a persistent, collapsible, drag-resizable (340px–640px, ⌘J / Ctrl+J) Agent Sidebar puts every RFx capability in 4 single-purpose tabs: Chat, Updates, Actions, and Review (no All tab). It supports click-to-attach Chat Context, auto-refreshing open items (resolved items vanish immediately), pinned Pending Your Answer prompts, inline Feedback / Other Task redirection, multi-purpose uploads, verified SQL/charts/exports, and 50+ item Bulk Decisions.",
    keywords: [
      "agent",
      "capabilities",
      "sidebar",
      "cmd+j",
      "ctrl+j",
      "chat",
      "updates",
      "actions",
      "review",
      "chat context",
      "checklist",
      "explain",
      "pending answer",
      "feedback",
      "bulk decide",
      "50+",
      "slash commands",
      "skills",
      "upload",
      "receipts",
    ],
    callouts: [
      {
        kind: "important",
        title: "Zero silent AI mutations",
        body: "Modular RFx Agent Skills (Setup, Comms, Revisions, Commercial Controls, Award, and Sharing) propose structured confirmation cards inside the Actions tab. Nothing is written to PostgreSQL until the buyer clicks Confirm & Execute — or sends inline Feedback / Other Task instructions to adjust the plan.",
      },
      {
        kind: "tip",
        title: "Click any action or review item to load it as Chat Context",
        body: "Clicking a card in the Actions or Review tab pins it as a Chat Context chip directly above the composer and switches straight to Chat. Every message you type automatically sends that item's structured metadata to the Agent, with a 1-click Execute shortcut for proposed actions and × to clear context.",
      },
    ],
    tables: [
      {
        caption: "4 Single-Purpose Agent Sidebar Tabs (no All tab)",
        columns: ["Tab", "What Appears Here", "Live Behavior"],
        rows: [
          ["Chat", "Conversation messages, verified prose numbers, charts, tables, interactive prompts, and follow-up chips.", "Action cards never clutter Chat (only a compact '→ N pending action(s) moved to Actions tab' chip appears). Unanswered replies stay pinned in Pending Your Answer above the composer."],
          ["Updates", "Live session logs (SUCCESS, FAILURE, WARNING, INFO) and failed AI runs.", "Incremental polling pauses automatically on hidden tabs or HTTP 404 (with manual Retry). Clear button resets session logs."],
          ["Actions", "Unresolved proposed actions and live Pending Actions Checklist items ONLY.", "Auto-refreshes on tab switch + every 8s while visible. Once executed, dismissed, or resolved server-side, items disappear immediately. Click any card to attach it as Chat Context."],
          ["Review", "Active non-zero grouped review pointers (pending revisions, new-vendor approvals, open issue groups).", "Auto-refreshes on tab switch + every 8s while visible. Once a group hits zero in PostgreSQL, it disappears automatically. Click any card to attach it as Chat Context, or open Bulk Decide / Explain / page deep links."],
        ],
      },
    ],
    steps: [
      {
        title: "Never lose track of Pending Your Answer",
        detail: "Whenever the latest assistant turn waits on a choice, number, text reply, vendor, file upload, clarifying follow-up, or unconfirmed action, an amber Pending Your Answer banner stays pinned above the composer across scrolls, tab switches, and page reloads — with expected input-type pill, quick chips, Attach Expected File, and Jump ↑.",
      },
      {
        title: "Redirect actions with Feedback / Other Task",
        detail: "Every pending action card includes an inline Feedback / Other Task text input so you can modify scope (e.g., ask for a discount instead, handle only lines 1–20, or pivot tasks) without running the original proposal. In the Award Analyst view, completed/dismissed actions collapse into compact green/slate receipt rows persisted per RFx.",
      },
      {
        title: "Resolve 50+ items cleanly with Bulk Decide",
        detail: "From the Review tab, open Bulk Decide to filter open issues, price confirmations, unanswered questions, and pending revisions by search term or vendor. Apply per-row or bulk decisions with ONE consolidated recalculation (batches >10 items auto-queue onto the 2-worker PostgreSQL pool with HTTP 202).",
      },
      {
        title: "Slash commands & multi-purpose uploads",
        detail: "Type / in Chat for quick shortcuts (/review, /checklist, /compare, /issues, /revisions, /scorecard, /fx, /tco, /award, /export). Drag-drop or attach files as Vendor Quote, Certificate, Test Report, Questionnaire, New Vendor Quote, or Import RFx Lines (BOQ preview-then-commit).",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/agent/activity",
        summary: "Incremental live RFx activity feed (uploads, extraction runs, decisions, background jobs, revisions).",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/activity?limit=35",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/agent/checklist",
        summary: "Live deterministic Pending Actions Checklist with blockers, material gaps, awaiting vendors, and readiness state.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/checklist",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/agent/review-summary",
        summary: "Grouped high-volume review queue summary with INR exposure, tailored interactive_options, and deep links.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/review-summary",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/agent/decision-items?kind=issues",
        summary: "List filterable decision items (issues | price_confirmations | unanswered_questions | pending_revisions) supporting 50+ rows.",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/decision-items?kind=issues"',
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/agent/bulk-decide",
        summary: "Apply bulk buyer decisions with immutable logging and one consolidated recalculation (auto-queues batches >10 onto the 2-worker pool with HTTP 202).",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            decisions: [{ kind: "issues", item_id: "<ISSUE_UUID>", action: "dismiss", rationale: "Confirmed non-applicable" }],
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/bulk-decide \
  -H "Content-Type: application/json" \
  -d '{"decisions":[{"kind":"issues","item_id":"<ISSUE_UUID>","action":"dismiss","rationale":"Confirmed non-applicable"}]}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/agent/execute-action",
        summary: "Execute a buyer-confirmed action proposed by the modular RFx Agent Skills.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            action_kind: "resolve_issue",
            target_id: "<ISSUE_UUID>",
            action: "confirm",
            rationale: "Verified against source document",
            payload: {},
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/agent/execute-action \
  -H "Content-Type: application/json" \
  -d '{"action_kind":"resolve_issue","target_id":"<ISSUE_UUID>","action":"confirm","rationale":"Verified against source document","payload":{}}'`,
      },
    ],
    relatedIds: [
      { id: "nl-analyst", label: "Natural-Language Analyst & Exports" },
      { id: "worker-queue", label: "PostgreSQL 2-Worker Queue System" },
    ],
  },
  {
    id: "nl-analyst",
    group: "agent-workers",
    title: "Natural-Language Analyst, Follow-Ups & Exports",
    eyebrow: "Docked RFx Agent Sidebar · Read & Verify",
    summary:
      "Ask open-ended procurement questions from any stage inside an active RFx using the docked collapsible RFx Agent Sidebar (⌘J / Ctrl+J). The Analyst uses a 12-turn tool-calling loop over 8 read-only PostgreSQL views plus the shared weighted scorecard (get_vendor_scorecard), opens scrolled to the most recent messages with a circular scroll-to-bottom arrow, verifies prose figures against persisted query_results, suggests clickable follow-up questions, renders bound charts, and exports exact XLSX, CSV, or PDF files.",
    keywords: ["analyst", "chat", "sql", "chart", "export", "xlsx", "csv", "pdf", "tool trace", "verified numbers", "follow ups", "scorecard", "scroll to bottom", "sidebar"],
    steps: [
      {
        title: "Open from any stage (⌘J / Ctrl+J)",
        detail: "The Agent Sidebar stays docked beside all 6 stages inside /rfx/{uuid} and hides automatically on org-wide routes. When you scroll up to review older turns, a floating circular down-arrow button jumps smoothly back to the latest reply (showing an unread badge if new replies arrive).",
      },
      {
        title: "Ask balanced ranking or scenario questions",
        detail: "Use / slash commands, starter prompts, or free text across lines, vendors, weighted scorecard rankings, TCO, revisions, certificates, issues, or split scenarios. When input is needed, structured Interactive Prompt cards and clickable follow-up chips appear below the answer.",
      },
      {
        title: "Verify numbers, inspect Tool Trace & export",
        detail: "Every assistant reply displays a deterministic verification pill (X/Y figures verified). Expand Tool Trace to see the exact SQL/scorecard/scenario tool calls, and download XLSX, CSV, or PDF strictly from persisted query_results.",
      },
    ],
    relatedIds: [
      { id: "agent-sidebar-bulk", label: "Agent Sidebar, Pending Answers & Bulk Decisions" },
      { id: "award-memo", label: "Weighted Scorecard & Award Memo" },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/analyst/sessions",
        summary: "List existing Natural-Language Analyst sessions for an RFx.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/analyst/sessions",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/analyst/sessions",
        summary: "Create or retrieve an Analyst session for an active RFx.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/analyst/sessions",
      },
      {
        method: "GET",
        path: "/api/analyst/sessions/{session_id}/messages",
        summary: "Load conversation turns, bound tables, chart specs, and verified-number audits.",
        curlExample: "curl http://127.0.0.1:8000/api/analyst/sessions/<SESSION_UUID>/messages",
      },
      {
        method: "POST",
        path: "/api/analyst/sessions/{session_id}/ask",
        summary: "Ask a natural-language question executed via read-only PostgreSQL views + prose number verifier.",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/analyst/sessions/<SESSION_UUID>/ask \\
  -H "Content-Type: application/json" \\
  -d '{"question":"Compare total annual spend across all vendors with qualification status."}'`,
      },
      {
        method: "GET",
        path: "/api/analyst/exports/{query_result_id}?fmt=xlsx",
        summary: "Download a result-bound export in xlsx, csv, or pdf format.",
        curlExample: 'curl -OJ "http://127.0.0.1:8000/api/analyst/exports/<QUERY_RESULT_UUID>?fmt=xlsx"',
      },
    ],
  },
  {
    id: "worker-queue",
    group: "agent-workers",
    title: "PostgreSQL 2-Worker Queue System (W:x/2 · Q:y)",
    eyebrow: "Background Processing & Durability",
    summary:
      "Heavy tasks (reply uploads, re-ingests, document uploads, bulk decisions >10 items, /sudo triggers, invite generation, and QGenerator MCP runs) run durably inside PostgreSQL (background_jobs table using FOR UPDATE SKIP LOCKED) with 2 concurrent workers (worker-1, worker-2). No Redis or Celery is required.",
    keywords: ["queue", "workers", "background jobs", "202", "async_job", "cancel", "retry", "heartbeat", "lease", "standalone worker", "skip locked"],
    callouts: [
      {
        kind: "important",
        title: "Uploads survive restarts",
        body: "Original document binaries commit synchronously to immutable document_blobs BEFORE a job is enqueued. Recalculation uses transaction-scoped pg_advisory_xact_lock per RFx so both workers extract in parallel without racing on current normalized flags.",
      },
    ],
    tables: [
      {
        caption: "Worker environment configuration (.env)",
        columns: ["Variable", "Default", "Purpose"],
        rows: [
          ["WORKER_ENABLED", "true", "Start embedded worker threads inside the FastAPI lifespan."],
          ["WORKER_CONCURRENCY", "2", "Maximum concurrent jobs (worker-1, worker-2); extras wait FIFO in DB."],
          ["WORKER_POLL_INTERVAL_SECONDS", "2.0", "Idle poll fallback interval (new enqueues wake workers immediately)."],
          ["WORKER_STALE_LEASE_SECONDS", "300", "Re-queue abandoned running jobs after heartbeat lease expires."],
        ],
      },
    ],
    steps: [
      {
        title: "Monitor live status via the topbar W:x/2 · Q:y pill",
        detail: "Click the Queue badge in the header to inspect active jobs on worker-1 and worker-2, pending queue positions (#1, #2, …), durations, error details, Cancel, and Retry actions.",
      },
      {
        title: "Run an optional standalone worker process",
        detail: "Set WORKER_ENABLED=false on web replicas and run .venv/bin/python -m backend.app.worker to scale background processing separately against the same PostgreSQL queue.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/jobs/workers",
        summary: "Return live worker slot activity (worker-1, worker-2), queued count, and running/recent totals.",
        curlExample: "curl http://127.0.0.1:8000/api/jobs/workers",
      },
      {
        method: "GET",
        path: "/api/jobs?rfx_id=&status=&limit=",
        summary: "List durable background jobs with queue positions and timestamps.",
        curlExample: 'curl "http://127.0.0.1:8000/api/jobs?limit=25"',
      },
      {
        method: "GET",
        path: "/api/jobs/{job_id}",
        summary: "Inspect status, progress, result payload, or failure details for one job.",
        curlExample: "curl http://127.0.0.1:8000/api/jobs/<JOB_UUID>",
      },
      {
        method: "POST",
        path: "/api/jobs/{job_id}/cancel",
        summary: "Cancel a queued background job before execution completes.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/jobs/<JOB_UUID>/cancel",
      },
      {
        method: "POST",
        path: "/api/jobs/{job_id}/retry",
        summary: "Re-enqueue a failed or cancelled job onto the PostgreSQL queue.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/jobs/<JOB_UUID>/retry",
      },
    ],
  },
  {
    id: "overview",
    group: "getting-started",
    title: "Overview & Core Principles",
    eyebrow: "Product Guide · Start Here",
    summary:
      "Kill the Quote Spreadsheet turns messy multi-format supplier quotes (Excel, PDF, Word, rate-card photos, and email text) into an auditable, normalized INR-per-piece comparison with explicit uncertainty and full provenance.",
    keywords: ["overview", "architecture", "decimal", "principles", "openai", "postgresql", "health", "models"],
    callouts: [
      {
        kind: "important",
        title: "Models read and interpret. Deterministic code calculates.",
        body: "AI models never perform arithmetic on prices, weights, FX, discounts, taxes, totals, or rankings. Every financial figure is computed in Python using exact Decimal math and persisted in PostgreSQL.",
      },
    ],
    steps: [
      {
        title: "Traceable evidence chain",
        detail:
          "Original document → immutable version (SHA-256 + PostgreSQL BYTEA) → extracted verbatim value → source evidence → normalized value → conversion steps → comparison grid → issue queue → immutable buyer decision → award recommendation.",
      },
      {
        title: "Honest uncertainty",
        detail:
          "A missing price is never treated as zero, never averaged, and never silently guessed. Ambiguous units, unknown freight, and expired certificates stay explicitly flagged with the INR exposure at stake.",
      },
      {
        title: "Live health & model verification",
        detail:
          "Check database schema connectivity and live OpenAI model assignments before running large ingestion or analyst workflows.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/health",
        summary: "Verify FastAPI server health, active PostgreSQL schema, and table count.",
        curlExample: "curl http://127.0.0.1:8000/api/health",
      },
      {
        method: "GET",
        path: "/api/models",
        summary: "Validate and return live OpenAI model assignments for extract, vision, verify, copilot, and analyst roles.",
        curlExample: "curl http://127.0.0.1:8000/api/models",
      },
    ],
    relatedIds: [
      { id: "navigation-routes", label: "Routes & Page Map" },
      { id: "creating-orders-sudo", label: "Creating Orders & Onboarding Sellers" },
    ],
  },
  {
    id: "navigation-routes",
    group: "getting-started",
    title: "Routes, IDs & Page Map",
    eyebrow: "Navigation",
    summary:
      "Every RFx carries a dual identifier: an internal UUID used in URLs and API paths, and a sequential human-readable RFx number (starting at RFx #1343) shown everywhere inside the UI, emails, exports, and memos.",
    keywords: ["routes", "urls", "navigation", "uuid", "rfx number", "dashboard", "deleted", "share", "documentation", "sudo", "tile", "click"],
    tables: [
      {
        caption: "Application routes",
        columns: ["Path", "Who Uses It", "Purpose"],
        rows: [
          ["/", "Buyers", "Active RFx Dashboard. Click anywhere on an RFx tile (or Open) to enter its workspace. Archive stays behind password confirmation."],
          ["/vendors", "Buyers", "Org-wide Vendor Directory, Rankings & Area Fit scorecard, rough-to-clean internal buyer feedback notes (immutable revision history), logistics/credit/lead-time/toll profile, and longitudinal quote ledger shared across every RFx."],
          ["/settings", "Buyers", "Organization legal profile, delivery offices/plants (Bangalore, Mysore, Mumbai, Chennai), and org-default 10-question template editor."],
          ["/archived", "Buyers", "Archived RFx recovery console with selective batch-safe restore (legacy alias /deleted also supported)."],
          ["/rfx/{uuid}", "Buyers", "6-stage sourcing workspace: 1. Setup → 2. Questionnaire (locked read-only once Suppliers starts) → 3. Suppliers → 4. Resolve → 5. Compare → 6. Award (full-width Award Memo + Weighted Scorecard). A docked, collapsible RFx Agent Sidebar (⌘J / Ctrl+J) stays beside every stage and hides outside an RFx."],
          ["Topbar Queue Badge", "All Users", "Live W:x/2 · Q:y status button showing PostgreSQL background workers (worker-1, worker-2), queued tasks, cancel, and retry controls."],
          ["/share", "Buyers", "Audit-logged export packages (ZIP, PDF, XLSX, DOCX, PNG, JPEG) and stubbed email shares."],
          ["/documentation", "All Users", "This searchable guide (opened in a new tab from the top-right document icon)."],
          ["/sudo", "Operators", "Direct-URL internal operations console (intentionally not linked in buyer navigation)."],
          ["/docs", "Developers", "Interactive FastAPI Swagger UI for testing endpoints directly (backend port 8000)."],
        ],
      },
    ],
    callouts: [
      {
        kind: "tip",
        title: "Tip: Clicking RFx tiles",
        body: "On the Active RFx Dashboard, clicking anywhere on a card opens that RFx workspace (keyboard users can also focus the card and press Enter or Space). Clicking Archive only opens the password-gated confirmation modal.",
      },
    ],
  },
  {
    id: "status-badges",
    group: "getting-started",
    title: "Status Badges & Honest Uncertainty",
    eyebrow: "Semantic Legend",
    summary:
      "Every normalized cell and award row pairs color, icon, and explicit text label so buyers can immediately distinguish quoted vendor numbers from derived calculations, assumptions, ambiguities, missing quotes, and buyer-confirmed overrides.",
    keywords: ["status", "badge", "quoted", "stated", "derived", "assumed", "ambiguous", "missing", "confirmed", "buyer_confirmed"],
    showStatusLegend: true,
    tables: [
      {
        caption: "Internal DB values vs. UI labels",
        columns: ["DB Value", "UI Label", "Meaning"],
        rows: [
          ["stated", "Quoted", "Directly stated by the vendor in the exact comparable unit and currency basis."],
          ["derived", "Derived", "Calculated deterministically from stated data (e.g., per-kg converted via RSC box weight, FX conversion, or tax stripping)."],
          ["assumed", "Assumed", "Uses an explicit editable assumption (such as buyer-configured freight or FX rate) that can be overridden."],
          ["ambiguous", "Ambiguous", "Conflicting readings, unclear units (e.g., bundle size unknown), or unsupported basis flagged for review."],
          ["missing", "Missing", "No price quoted for the line item. Never converted to zero or averaged."],
          ["buyer_confirmed", "Confirmed", "Explicitly verified or overridden by the buyer with an immutable audit log entry."],
        ],
      },
    ],
  },
  {
    id: "creating-orders-sudo",
    group: "orders-sellers",
    title: "Creating Orders, Onboarding Sellers & Running Operations (/sudo)",
    eyebrow: "Operator Console · End-to-End Setup",
    summary:
      "Use this guide to understand how to create a new RFx/order, add new sellers or link existing sellers, safely modify seller information with AI re-quote checks, upload seller quotes/certificates, and trigger full backend reprocessing via the internal /sudo console or directly via API.",
    keywords: [
      "sudo",
      "create order",
      "new rfx",
      "create seller",
      "add vendor",
      "modify seller",
      "link seller",
      "ai check",
      "resent quote",
      "re-quote",
      "trigger",
      "reprocess",
      "idempotency",
      "onboarding",
    ],
    callouts: [
      {
        kind: "important",
        title: "Direct URL access (not linked in buyer UI)",
        body: "Open the operator console directly by typing /sudo in your browser address bar (for example, http://127.0.0.1:5173/sudo). It is intentionally omitted from buyer navigation so normal buyers never accidentally trigger operational actions.",
      },
      {
        kind: "tip",
        title: "AI check for modified sellers & resent quotes",
        body: "When modifying an existing seller in /sudo, you can attach a quote file or paste message text and click Run AI Check. If an existing seller resends a quote for an already-existing RFx, the system treats it as a NEW quote version from the same seller for the same RFx — running full extraction and queueing it as pending_review so accepted quotes are never silently overwritten.",
      },
    ],
    steps: [
      {
        title: "Step 1 — Create the Order / RFx",
        detail:
          "From the Active RFx Dashboard (/), click New RFx, enter Title, Buyer Company, and Category, and confirm. PostgreSQL automatically assigns the next sequential RFx number (starting at RFx #1343) using an idempotency key so retries never create duplicates. You can also call POST /api/rfx directly.",
      },
      {
        title: "Step 2 — Open /sudo and select your RFx",
        detail:
          "Navigate directly to /sudo in your browser. Use the Active RFx Selector search box to pick the exact RFx (all operations are strictly RFx-isolated).",
      },
      {
        title: "Step 3 — Create a new seller or link an existing seller",
        detail:
          "In the Seller Management card, choose Create New to enter Vendor Code (e.g., F), Legal Name, City, State, Contact Name, Email, GSTIN, and Notes — or switch to Link Existing to attach a seller already in the global catalog. Confirm to persist in PostgreSQL (sudo_execution_logs + audit_events). New sellers start as pending_review and honestly evaluate as disqualified until mandatory questionnaire responses and unexpired proof certificates are uploaded.",
      },
      {
        title: "Step 4 — Modify an existing seller (with AI re-quote check)",
        detail:
          "Switch to Modify (AI Check), pick an existing linked seller, edit any profile field, and optionally attach a resent quote file or email body. Click Run AI Check first: deterministic checks verify GSTIN/email collisions, SHA-256 hash matches, existing accepted quotes, and prompt-injection patterns while OpenAI classifies intent (profile_update, resent_quote_same_seller, potential_new_entity, etc.) with zero tools. Click Confirm & Apply Changes to save profile edits and, when quote content is included, route the submission through the full quote extraction & revision pipeline as a new quote version.",
      },
      {
        title: "Step 5 — Ingest quotes, certificates, test reports, or questionnaires",
        detail:
          "Use the Ingest Seller Response / Revision panel to select the seller, pick Document Kind (quote, certificate, test_report, or questionnaire), attach a file or paste reply text, and click Ingest Seller Submission. Exact byte duplicates are detected via SHA-256; revised quotes after an accepted version are queued for buyer review under the Revisions tab.",
      },
      {
        title: "Step 6 — Trigger full reprocessing & review Execution History",
        detail:
          "Under Sudo Trigger, choose full_reprocess (Recalc + Issue Sync + Award Refresh), recalc_and_sync_issues, or refresh_award_memo, add an optional operator note, and confirm. Every run persists with its Idempotency-Key in Persisted Execution History and shows a backend-confirmed toast.",
      },
    ],
    tables: [
      {
        caption: "/sudo trigger action types",
        columns: ["action_type", "What It Runs", "When to Use"],
        rows: [
          ["full_reprocess", "Deterministic recalculation + issue sync + award scenario refresh", "After onboarding a new seller, bulk uploads, or FX/config updates."],
          ["recalc_and_sync_issues", "Recalculates normalized INR/pc matrix and refreshes INR-ranked issues", "When you only need updated grid math and issues without rebuilding the memo."],
          ["refresh_award_memo", "Recomputes exact subset award scenarios and PROVISIONAL gate", "After resolving blocker issues or updating qualification state."],
          ["recompute_tco", "Recomputes cross-border tolls/duties, credit cost, and lead-time delay TCO", "After updating vendor logistics or org cost-of-capital assumptions."],
          ["resolve_relative_rules", "Resolves relative pricing clauses (+10% vs last year, category discounts)", "After adding historical quote anchors or relative commercial rules."],
          ["reset_default_questionnaire", "Resets an unlocked RFx questionnaire to the 10 org-default questions", "When starting fresh before locking the questionnaire."],
        ],
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/sudo/rfx?search=1343",
        summary: "Search active RFx records with honest DB-derived workflow status counts.",
        curlExample: 'curl "http://127.0.0.1:8000/api/sudo/rfx?search=1343"',
      },
      {
        method: "GET",
        path: "/api/sudo/vendors?search=",
        summary: "List all active global sellers across the vendor catalog (useful before linking an existing seller).",
        curlExample: "curl http://127.0.0.1:8000/api/sudo/vendors",
      },
      {
        method: "GET",
        path: "/api/sudo/rfx/{rfx_id}/vendors",
        summary: "List sellers currently linked to a specific active RFx with full contact/GSTIN details.",
        curlExample: "curl http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/vendors",
      },
      {
        method: "POST",
        path: "/api/sudo/rfx/{rfx_id}/vendors",
        summary: "Create a brand-new seller & link it to the RFx (or link an existing vendor code when link_existing_if_code_exists is true).",
        headers: "Content-Type: application/json · Idempotency-Key: <unique-uuid>",
        bodyExample: JSON.stringify(
          {
            vendor_code: "F",
            name: "New Packaging Industries Pvt Ltd",
            city: "Pune",
            state: "Maharashtra",
            contact_name: "Procurement Desk",
            email: "quotes@newpack.example.com",
            gstin: "27ABCDE1234F1Z5",
            notes: "Added via /sudo",
            link_existing_if_code_exists: false,
            confirmed: true,
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/vendors \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '{"vendor_code":"F","name":"New Packaging Industries Pvt Ltd","city":"Pune","state":"Maharashtra","email":"quotes@newpack.example.com","link_existing_if_code_exists":false,"confirmed":true}'`,
      },
      {
        method: "POST",
        path: "/api/sudo/rfx/{rfx_id}/vendors/{vendor_id}/ai-check",
        summary: "Run deterministic identity/SHA-256/injection checks plus OpenAI structured classification before modifying a seller or ingesting a resent quote.",
        headers: "multipart/form-data",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/vendors/<VENDOR_UUID>/ai-check \\
  -F "name=New Packaging Industries Pvt Ltd" \\
  -F "email=sales@newpack.example.com" \\
  -F "subject=Resent Revised Quote" \\
  -F "body_text=The price for line 12 is revised from INR 42 to INR 39 per piece." \\
  -F "file=@./revised_quote.xlsx"`,
      },
      {
        method: "PATCH",
        path: "/api/sudo/rfx/{rfx_id}/vendors/{vendor_id}",
        summary: "Update mutable profile fields for an existing seller (JSON, audit-logged, idempotent).",
        headers: "Content-Type: application/json · Idempotency-Key: <unique-uuid>",
        bodyExample: JSON.stringify(
          {
            contact_name: "Updated Sales Lead",
            email: "sales@newpack.example.com",
            note: "Updated contact after vendor confirmation",
            confirmed: true,
          },
          null,
          2
        ),
        curlExample: `curl -X PATCH http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/vendors/<VENDOR_UUID> \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '{"contact_name":"Updated Sales Lead","email":"sales@newpack.example.com","confirmed":true}'`,
      },
      {
        method: "POST",
        path: "/api/sudo/rfx/{rfx_id}/vendors/{vendor_id}/smart-modify",
        summary: "Modify seller fields AND optionally ingest a resent quote file/text as a NEW immutable quote version (accepted quote preserved).",
        headers: "multipart/form-data · Idempotency-Key: <unique-uuid>",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/vendors/<VENDOR_UUID>/smart-modify \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -F "confirmed=true" \\
  -F "name=New Packaging Industries Pvt Ltd" \\
  -F "doc_kind=quote" \\
  -F "run_extraction=true" \\
  -F "subject=Resent Quotation v2" \\
  -F "file=@./revised_quote.xlsx"`,
      },
      {
        method: "POST",
        path: "/api/sudo/rfx/{rfx_id}/trigger",
        summary: "Execute an idempotent operational trigger on one active RFx. Pass async_job=true (UI default) to queue onto the 2-worker PostgreSQL pool and receive HTTP 202.",
        headers: "Content-Type: application/json · Idempotency-Key: <unique-uuid>",
        bodyExample: JSON.stringify(
          {
            action_type: "full_reprocess",
            confirmed: true,
            note: "Reprocess after onboarding new seller",
            async_job: true,
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/trigger \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '{"action_type":"full_reprocess","confirmed":true,"note":"Reprocess after onboarding new seller","async_job":true}'`,
      },
      {
        method: "GET",
        path: "/api/sudo/rfx/{rfx_id}/executions",
        summary: "Retrieve persisted /sudo execution history (up to 50 latest runs) for one RFx.",
        curlExample: "curl http://127.0.0.1:8000/api/sudo/rfx/<RFX_UUID>/executions",
      },
    ],
    relatedIds: [
      { id: "rfx-lifecycle", label: "RFx Lifecycle & Soft Delete" },
      { id: "revisions-dedup", label: "Revisions & Re-Quotes" },
      { id: "vendor-comms", label: "Vendor Comms & Uploads" },
    ],
  },
  {
    id: "rfx-lifecycle",
    group: "orders-sellers",
    title: "RFx Dashboard, Generate Random RFx, Archive & Recovery",
    eyebrow: "Lifecycle & Audit",
    summary:
      "Manage active sourcing events, search by RFx number or title, create events via the delivery-office wizard or the AI-authored Generate Random RFx tool (with editable preview before saving), archive events behind a password gate, and restore archived records with their original IDs and history intact.",
    keywords: ["rfx", "dashboard", "create", "random", "generate", "archive", "soft delete", "password", "restore", "archived", "audit", "sequence", "idempotency", "twine", "kg", "roll"],
    steps: [
      {
        title: "Create an RFx (guided wizard)",
        detail: "Click New RFx on /, enter a Title and Category, select the Delivery Office (company name, address, state, and default terms fill automatically), and confirm. PostgreSQL assigns the next unique sequential RFx ID.",
      },
      {
        title: "Generate Random RFx (AI + deterministic math)",
        detail:
          "Click Generate Random RFx on / (or the shortcut inside New RFx). Choose an industry theme (or Surprise Me), optional focus hint, line count (10/20/30), spend band, and delivery office. OpenAI authors coherent SKUs—including boxes (piece, L×W×H, ply, GSM), twine/strapping (kg + thickness mm only), and tape/film (roll)—plus tailored compliance questions. Pure Python Decimal validates specs and scales quantities. Review, edit, or regenerate in the Preview modal before committing.",
      },
      {
        title: "Last-year data is strictly separate",
        detail:
          "Last-year prices and quantities are internal vendor-analysis reference data, NOT part of the RFx sent to suppliers. They are disabled by default during random RFx creation and never included in the downloadable vendor Excel template.",
      },
      {
        title: "Stage gating & durable questionnaire lock",
        detail:
          "2. Questionnaire unlocks only after 1. Setup is completed and approved. Clicking Lock Questionnaire & Continue to Suppliers permanently locks the questionnaire read-only in PostgreSQL (returning 409 Conflict on edits), auto-generates stubbed Outbox invite emails, and opens all downstream stages (3. Suppliers, 4. Resolve, 5. Compare, 6. Award).",
      },
      {
        title: "Open an RFx workspace",
        detail: "Click anywhere on the active RFx tile (or press Enter/Space when focused, or click Open) to enter /rfx/{uuid}.",
      },
      {
        title: "Password-gated Archive & selective Restore",
        detail:
          "Click Archive inside the card, enter RFX_DELETE_PASSWORD, and optionally record a reason. No rows or binaries are physically deleted; archived RFx numbers are never reused. Switch to Archived RFx (/archived) and click Restore to recover the event with its original ID and history.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx?search=&status=",
        summary: "List active non-archived RFx events ordered by sequential rfx_number descending.",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx?search=1343"',
      },
      {
        method: "GET",
        path: "/api/rfx/archived?search=",
        summary: "List archived RFx events eligible for recovery (legacy alias /api/rfx/deleted also supported).",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/archived",
      },
      {
        method: "POST",
        path: "/api/rfx",
        summary: "Create a new RFx with dual identification (UUID PK + sequential rfx_number). Inherits org default FX rates (USD=95, EUR=100 INR) unless overridden. Replays cleanly on matching Idempotency-Key.",
        headers: "Content-Type: application/json · Idempotency-Key: <unique-uuid>",
        bodyExample: JSON.stringify(
          {
            title: "Packaging Supply Annual Contract",
            category: "Corrugated Packaging",
            delivery_office_id: "<OFFICE_UUID>",
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '{"title":"Packaging Supply Annual Contract","category":"Corrugated Packaging"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/generate-preview",
        summary: "Generate an AI-authored, deterministically validated Random RFx preview (zero RFx DB writes; returns 502/503 if OpenAI fails).",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/generate-preview \\
  -H "Content-Type: application/json" \\
  -d '{"theme":"random","line_count":20,"spend_band":"mid_1cr_4cr","include_tailored_questionnaire":true,"include_historical_benchmarks":false}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/generate-commit",
        summary: "Re-validate edited preview specs server-side in Decimal and persist the generated RFx atomically (idempotent).",
        headers: "Content-Type: application/json · Idempotency-Key: <unique-uuid>",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/generate-commit \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '<PREVIEW_JSON_PAYLOAD>'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}",
        summary: "Fetch summary details for one active RFx by UUID (returns 404 if archived).",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>",
      },
      {
        method: "DELETE",
        path: "/api/rfx/{rfx_id}",
        summary: "Password-gated transactional archive (soft delete) of an RFx and its active child records.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify({ password: "<RFX_DELETE_PASSWORD>", reason: "Cancelled event" }, null, 2),
        curlExample: `curl -X DELETE http://127.0.0.1:8000/api/rfx/<RFX_UUID> \\
  -H "Content-Type: application/json" \\
  -d '{"password":"<RFX_DELETE_PASSWORD>","reason":"Cancelled event"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/delete",
        summary: "Proxy-safe POST alias for DELETE /api/rfx/{rfx_id} (identical archive semantics).",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/delete \\
  -H "Content-Type: application/json" \\
  -d '{"password":"<RFX_DELETE_PASSWORD>","reason":"Cancelled event"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/restore",
        summary: "Restore an archived RFx and only child rows sharing its deleted_batch_id.",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/restore \\
  -H "Content-Type: application/json" \\
  -d '{"reason":"Reopened for audit review"}'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/audit-events",
        summary: "List immutable append-only lifecycle audit events for an RFx.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/audit-events",
      },
    ],
  },
  {
    id: "rfx-copilot",
    group: "orders-sellers",
    title: "RFx Setup, BOQ Line Import & Approval Snapshots",
    eyebrow: "Workspace Stage 1 · Setup",
    summary:
      "Draft, audit, import BOQ/spec lines, and edit RFx commercial terms, line items, and quality questionnaire gates alongside an AI co-pilot that flags missing specifications affecting quote comparability before locking an approved snapshot version.",
    keywords: ["copilot", "setup", "terms", "lines", "import", "boq", "questionnaire", "approve", "snapshot", "audit missing info"],
    steps: [
      {
        title: "Audit missing comparability info",
        detail: "Click Audit Missing Info or chat with the Co-pilot to surface gaps such as missing GSM, box weights, freight basis, GST treatment, or payment terms.",
      },
      {
        title: "Import line items from an uploaded BOQ/spec file (optional)",
        detail: "Use the Agent Sidebar upload menu (Import RFx Lines) or POST /api/rfx/{rfx_id}/lines/import-preview to extract structured preview rows with zero DB writes, then review and commit via import-commit.",
      },
      {
        title: "Edit structured Commercial Terms & Questionnaire flags",
        detail: "Use the right-hand tabs to update Delivery Location, Freight/Incoterm Basis, Tax Treatment, Payment Terms, and toggle Mandatory / Proof Doc flags on questionnaire items.",
      },
      {
        title: "Approve & Snapshot RFx",
        detail: "Click Complete Setup & Next: Questionnaire (or Approve & Snapshot RFx) to lock an immutable version snapshot and record an entry in PostgreSQL decisions.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/full",
        summary: "Return complete RFx header, active line items, questionnaire, and approved snapshot versions.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/full",
      },
      {
        method: "PATCH",
        path: "/api/rfx/{rfx_id}",
        summary: "Update commercial header terms (title, delivery_location, incoterm_freight_basis, tax_treatment, payment_terms).",
        curlExample: `curl -X PATCH http://127.0.0.1:8000/api/rfx/<RFX_UUID> \\
  -H "Content-Type: application/json" \\
  -d '{"payment_terms":"Net 45 days"}'`,
      },
      {
        method: "PATCH",
        path: "/api/rfx/{rfx_id}/lines/{line_id}",
        summary: "Update fields on a specific RFx line item.",
        curlExample: `curl -X PATCH http://127.0.0.1:8000/api/rfx/<RFX_UUID>/lines/<LINE_UUID> \\
  -H "Content-Type: application/json" \\
  -d '{"nominal_weight_kg":"0.420"}'`,
      },
      {
        method: "PATCH",
        path: "/api/rfx/{rfx_id}/questions/{question_id}",
        summary: "Toggle mandatory or proof-attachment requirement flags on a questionnaire item.",
        curlExample: `curl -X PATCH http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questions/<QUESTION_UUID> \\
  -H "Content-Type: application/json" \\
  -d '{"is_mandatory":true,"requires_attachment":true}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/approve",
        summary: "Approve the RFx and write an immutable version snapshot + decision log entry.",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/approve \\
  -H "Content-Type: application/json" \\
  -d '{"change_note":"Approved by category buyer"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/copilot/chat",
        summary: "Send a scoping or comparability-audit message to the RFx Co-pilot.",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/copilot/chat \\
  -H "Content-Type: application/json" \\
  -d '{"message":"Audit this RFx for missing specs affecting quote comparability."}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/lines/import-preview",
        summary: "Extract preview RFx line items (boxes & consumables) from an uploaded BOQ/spec file with zero DB writes.",
        headers: "multipart/form-data",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/lines/import-preview \\
  -F "file=@./boq_items.xlsx"`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/lines/import-commit",
        summary: "Append reviewed preview line items atomically to an active RFx.",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/lines/import-commit \\
  -H "Content-Type: application/json" \\
  -d '{"items":[{"item_code":"PKM-BOX-01","description":"5-Ply Shipping Carton","item_kind":"box","uom":"piece","annual_qty":"12000"}]}'`,
      },
    ],
  },
  {
    id: "vendor-comms",
    group: "orders-sellers",
    title: "Suppliers, Auto Outbox Invites, New Vendor Approvals & Uploads",
    eyebrow: "Workspace Stage 3 · Suppliers",
    summary:
      "Outbox invitation emails are generated automatically when the questionnaire is locked or when additional org suppliers are invited (no manual email-generation button). Inbox reflects inbound vendor reply API calls, and responses from unknown vendors are staged in New Vendor Approvals for GSTIN/email/name cross-checks before entering the vendor database.",
    keywords: ["comms", "email", "outbox", "inbox", "stubbed", "smtp", "upload", "invite", "lock", "pending vendor", "approval", "cross-check", "xlsx", "pdf", "docx", "photo", "eml", "blob"],
    callouts: [
      {
        kind: "stubbed",
        title: "Simulated Email Plumbing (No Real SMTP)",
        body: "Outbound RFx invites and clarification emails are generated automatically by OpenAI and stored in PostgreSQL, but no real SMTP mail is sent. Inbound replies arrive strictly via the reply-upload API or Live Evaluator Upload and run the full real extraction and recalculation pipeline.",
      },
    ],
    tables: [
      {
        caption: "Supported seller document formats",
        columns: ["Format", "How It Is Read", "Document Kinds"],
        rows: [
          [".xlsx", "Cell-addressed sheet grid (merged/hidden cells noted, formulas + evaluated values).", "Quotation, Questionnaire"],
          [".pdf", "Extracted text plus rendered page images so footnotes are captured.", "Quotation, Certificate, Test Report"],
          [".docx", "Structured paragraphs and tables.", "Quotation, Questionnaire"],
          [".jpg / .jpeg / .png", "Original image (EXIF auto-rotate only) sent to vision model + verification pass.", "Rate-card Photo, Certificate"],
          [".eml / .txt / .csv", "Email headers/body plus any embedded MIME attachments.", "Email Reply, Partial Amendment"],
        ],
      },
    ],
    apis: [
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/questionnaire/lock-and-invite",
        summary: "Lock the questionnaire read-only permanently (subsequent edits return 409) and auto-generate stubbed Outbox invite emails for all linked suppliers.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questionnaire/lock-and-invite",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/vendors/invite",
        summary: "Link org-wide suppliers to this RFx and immediately auto-generate their stubbed Outbox invitation emails.",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/vendors/invite \\
  -H "Content-Type: application/json" \\
  -d '{"vendor_ids":["<VENDOR_UUID>"]}'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/emails?direction=",
        summary: "List stubbed Outbox (outbound) or Inbox (inbound) emails with linked immutable attachments.",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/emails?direction=inbound"',
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/pending-vendors",
        summary: "List unsolicited/new vendor responses awaiting GSTIN/email/name cross-check and buyer approval.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/pending-vendors",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/pending-vendors/submit",
        summary: "Stage a response from an unknown vendor for cross-check (never inserts into vendors table until buyer approves).",
        headers: "multipart/form-data",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/pending-vendors/submit \\
  -F "vendor_name=New Carton Mills" \\
  -F "vendor_email=quotes@newcarton.example.com" \\
  -F "vendor_gstin=29AABCN1234F1Z5" \\
  -F "file=@./quote.pdf"`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/pending-vendors/{approval_id}/decide",
        summary: "Approve a staged new vendor (approve_new), link to an existing vendor (link_existing), or reject it.",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/pending-vendors/<APPROVAL_UUID>/decide \\
  -H "Content-Type: application/json" \\
  -d '{"decision":"approve_new","review_note":"GSTIN verified"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/emails/reply-upload",
        summary: "Ingest an inbound reply from an invited vendor + optional attachment across boxes and consumables (piece, kg, roll, meter, set). Runs latest-doc extraction, email-body reconciliation, SHA-256 dedup, and recalculation. Set async_job=true (UI default) to queue onto the 2-worker pool (HTTP 202).",
        headers: "multipart/form-data",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/emails/reply-upload \\
  -F "vendor_id=<VENDOR_UUID>" \\
  -F "doc_kind=quote" \\
  -F "subject=Vendor Quotation" \\
  -F "run_extraction=true" \\
  -F "async_job=true" \\
  -F "file=@./vendor_quote.xlsx"`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/documents/{document_version_id}/reingest",
        summary: "Re-extract an existing document version directly from immutable document_blobs (soft-supersedes stale rows on that version; supports async_job=true).",
        curlExample: `curl -X POST "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/documents/<DOC_VERSION_UUID>/reingest?async_job=true"`,
      },
      {
        method: "POST",
        path: "/api/documents/upload",
        summary: "Direct immutable document upload into PostgreSQL BYTEA with optional OpenAI extraction.",
        headers: "multipart/form-data",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/documents/upload \\
  -F "rfx_id=<RFX_UUID>" \\
  -F "vendor_id=<VENDOR_UUID>" \\
  -F "doc_kind=certificate" \\
  -F "run_extraction=true" \\
  -F "file=@./iso_certificate.pdf"`,
      },
      {
        method: "GET",
        path: "/api/documents/{document_version_id}/blob",
        summary: "Stream the immutable original binary stored in PostgreSQL document_blobs.",
        curlExample: "curl -OJ http://127.0.0.1:8000/api/documents/<DOC_VERSION_UUID>/blob",
      },
    ],
  },
  {
    id: "comparison-grid",
    group: "evaluation",
    title: "Comparison Grid & Evidence Drawer",
    eyebrow: "Workspace Stage 5 · Compare",
    summary:
      "Inspect every RFx line item side-by-side across all responded vendors, switch between Base, Landed, and Original Quoted views, check the dynamic qualification gate, and click any cell to open 2-click source evidence with verbatim text, original document preview, and exact Decimal calculation steps.",
    keywords: ["comparison", "grid", "evidence", "drawer", "base", "landed", "quoted", "qualification", "recalculate", "yoy", "preview", "unmatched"],
    steps: [
      {
        title: "Switch price display modes",
        detail: "Toggle between INR/pc ex-tax (normalized base), Landed ex-tax (adds known freight per piece; shows 'Freight ?' when unknown), and Original Quoted (raw string, currency, and unit basis).",
      },
      {
        title: "Responded vendors vs. Awaiting Response",
        detail: "Comparison columns and KPI cards (including Best Qualified Split, computed server-side in Decimal and showing '—' when unpriced) reflect ONLY vendors who have actually responded. Invited non-responders appear separately in the Awaiting Response widget above the grid.",
      },
      {
        title: "Review Vendor Qualification Gate & Questionnaire Matrix",
        detail: "Click Show questionnaire details to verify compliance across all mandatory RFx questions and linked unexpired proof certificates. Pending vendors display honestly as Pending Review (never falsely Disqualified). Use Filter: Qualified Only to isolate eligible vendors.",
      },
      {
        title: "Toggle optional Last-Year Reference (Analysis)",
        detail: "Last-year prices are hidden by default because they are internal analysis reference data (not part of the RFx). Click Show Last-Year Ref (Analysis) when reviewing YoY variances.",
      },
      {
        title: "Click any cell for 2-click provenance",
        detail: "The Evidence Drawer shows every Decimal conversion step, verbatim quote text, sheet/cell or page reference, SHA-256 fingerprint, inline PDF/image preview, and download link for the original binary.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/comparison",
        summary: "Fetch full normalized line × vendor comparison matrix, vendor qualification profiles, documents, questionnaire answers, and unmatched rows.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/comparison",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/evidence/cell?line_id=&vendor_id=",
        summary: "Return complete calculation chain, verbatim evidence, document metadata, and version history for one cell.",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/evidence/cell?line_id=<LINE_UUID>&vendor_id=<VENDOR_UUID>"',
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/documents/{document_version_id}/page/{page_num}",
        summary: "Render a stored PDF page to PNG for inline preview in the Evidence Drawer.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/documents/<DOC_VERSION_UUID>/page/1 --output page1.png",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/recalc",
        summary: "Trigger full deterministic recalculation for the active RFx.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/recalc",
      },
    ],
  },
  {
    id: "currency-fx",
    group: "evaluation",
    title: "Currency Defaults & Per-RFx Override (USD & EUR → INR)",
    eyebrow: "Org Settings & Compare Override",
    summary:
      "Org-wide default exchange rates (USD = 95 INR, EUR = 100 INR) are configured once in Org & Offices (/settings) and inherited automatically by every new RFx. No persistent FX pill clutters the topbar; per-RFx overrides are available inside 5. Compare → RFx FX Override.",
    keywords: ["currency", "fx", "usd", "eur", "inr", "exchange rate", "95", "100", "org default", "override", "history"],
    steps: [
      {
        title: "Configure org-wide FX defaults once",
        detail: "Open Org & Offices (/settings) to adjust default USD → INR (95) and EUR → INR (100) for all new RFx events.",
      },
      {
        title: "Override rates for a single RFx (optional)",
        detail: "Inside 5. Compare, click RFx FX Override in the toolbar to adjust rates, dates, or source for that RFx only, enter an audit rationale, and click Save & Recalculate.",
      },
      {
        title: "Audit past FX assumptions",
        detail: "Recent Rate Audit History shows every previous → new rate change timestamped immutably.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/currency",
        summary: "Return persisted USD & EUR rates, default amounts (100), previews, and immutable rate history.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/currency",
      },
      {
        method: "PUT",
        path: "/api/rfx/{rfx_id}/currency",
        summary: "Persist updated USD and/or EUR rates and default amounts, append history, and trigger recalculation.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            usd_rate_inr: "86.75",
            usd_default_amount: "100",
            eur_rate_inr: "93.80",
            eur_default_amount: "100",
            rationale: "Updated reference rate for Q4 review",
          },
          null,
          2
        ),
        curlExample: `curl -X PUT http://127.0.0.1:8000/api/rfx/<RFX_UUID>/currency \\
  -H "Content-Type: application/json" \\
  -d '{"usd_rate_inr":"86.75","eur_rate_inr":"93.80","rationale":"Updated reference rate"}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/fx",
        summary: "Legacy USD-only FX rate update endpoint (logs decision and recalculates).",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/fx \\
  -H "Content-Type: application/json" \\
  -d '{"fx_rate_usd_inr":"86.75","fx_rate_date":"2026-10-20","rationale":"RBI reference update"}'`,
      },
    ],
  },
  {
    id: "revisions-dedup",
    group: "evaluation",
    title: "Quotation Revisions, Email Reconciliation, Ignore & Re-ingest",
    eyebrow: "Workspace Stage 4 · Resolve → Revisions",
    summary:
      "Every inbound submission runs a 3-step reconciliation: (1) extract the latest uploaded document, (2) compare the email body deterministically (plus zero-tool AI when substantive) for price/term conflicts, supplemental missing-item quotes, or prompt injections, and (3) auto-activate ONLY when zero conflicts/supplements/injections exist — otherwise hold in pending_review until the buyer explicitly decides (Accept, Accept Selected, Clarify, Keep Existing, or Ignore / Do Not Consider).",
    keywords: ["revisions", "dedup", "duplicate", "sha256", "re-quote", "partial amendment", "accept", "reject", "clarify", "ignore", "reingest", "email body", "diff"],
    steps: [
      {
        title: "Automatic SHA-256 deduplication",
        detail: "Uploading the exact same binary twice logs an immutable dedup_events entry (exact_sha256) and prevents double-counting. Soft-deleted uploads are ignored by the dedup lookup.",
      },
      {
        title: "Latest-Doc → Email-Body Check → Decision",
        detail: "The Revisions banner shows findings side by side whenever an email body modifies, contradicts, or supplements the attached quote. Zero-conflict updates auto-activate with an audit event; conflicting or supplemental emails wait in pending_review.",
      },
      {
        title: "Apply an explicit buyer decision (or Re-ingest)",
        detail: "Choose Accept Revised Quotation, Accept Selected Changes (partial_accept via accepted_amendments), Request Clarification, Keep Existing Quotation (reject), or Ignore / Do Not Consider (status='ignored', decision action ignore_revision). Click Re-ingest on any attachment or revision card to re-run extraction directly from immutable document_blobs.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/revisions?status=",
        summary: "List quotation revisions and side-by-side Decimal diffs (filter: pending_review, accepted, rejected, ignored, etc.).",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/revisions",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/revisions/{revision_id}/decide",
        summary: "Apply buyer decision (accept, reject, partial_accept, clarify, or ignore) to a pending quotation revision.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            action: "partial_accept",
            rationale: "Accepted negotiated reduction on line 12 only",
            selected_line_item_ids: ["<LINE_UUID>"],
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/revisions/<REV_UUID>/decide \\
  -H "Content-Type: application/json" \\
  -d '{"action":"ignore","rationale":"Outdated duplicate email — do not consider"}'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/dedup-events",
        summary: "List immutable duplicate-detection events (exact file SHA-256 and duplicate line items).",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/dedup-events",
      },
    ],
  },
  {
    id: "issues-decisions",
    group: "evaluation",
    title: "Issues Queue & Immutable Decisions",
    eyebrow: "Workspace Tab · Issues",
    summary:
      "Every discrepancy — missing lines, unit ambiguity, unknown freight, RSC-derived weight assumptions, expired certificates, version conflicts, and prompt-injection alerts — is ranked by estimated INR at stake. Resolving any issue records an append-only PostgreSQL decision and triggers full recalculation.",
    keywords: ["issues", "decisions", "blocker", "material", "info", "confirm", "correct", "assume", "clarify", "dismiss", "audit log"],
    steps: [
      {
        title: "Prioritize by INR exposure",
        detail: "Filter by severity (blocker, material, info) and status (open, resolved, all). Open blockers automatically gate the Award Memo as PROVISIONAL.",
      },
      {
        title: "Record an immutable buyer action",
        detail: "Select Confirm, Correct, Assume, Clarify Email, or Dismiss, enter a mandatory rationale, and submit. Correct/Assume accept numeric overrides (pack size, freight ₹/pc, unit price, or box weight).",
      },
      {
        title: "Inspect the trigger-protected Decision Log",
        detail: "Switch to Decision Log to audit every historical override (previous → new value, actor, rationale, and timestamp). PostgreSQL triggers prevent editing or deleting decisions.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/issues?status=&severity=&vendor_code=",
        summary: "List issues ranked by INR impact descending with KPI exposure totals.",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/issues?status=open"',
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/issues/sync",
        summary: "Deterministically detect and refresh open issues from current normalized state.",
        curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/issues/sync",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/issues/{issue_id}/resolve",
        summary: "Resolve an issue with confirm, correct, set_assumption, draft_clarification, or dismiss.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            action_type: "set_assumption",
            override_type: "freight_per_piece_inr",
            override_value: "1.50",
            rationale: "Standard carrier quote assumption pending confirmation",
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/issues/<ISSUE_UUID>/resolve \\
  -H "Content-Type: application/json" \\
  -d '{"action_type":"confirm","rationale":"Verified against source document"}'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/decisions",
        summary: "Return immutable buyer decision log entries for the RFx.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/decisions",
      },
    ],
  },
  {
    id: "award-memo",
    group: "analysis-sharing",
    title: "Weighted Scorecard, Award Memo & Final Award",
    eyebrow: "Workspace Stage 6 · Award",
    summary:
      "Evaluate suppliers with a configurable pure-Decimal Weighted Vendor Scorecard (default: Commercial 35% + Technical 35% + Historical 30%) alongside exact subset cost-split scenarios (qualified split, max-2 split, single-vendor, and rebate-checked all-vendor). Finalize awards immutably to mark an RFx as AWARDED with full audit provenance.",
    keywords: ["award", "memo", "scorecard", "weighted", "commercial", "technical", "historical", "finalize", "re-award", "scenario", "split", "max vendors", "discount", "rebate", "provisional", "yoy"],
    callouts: [
      {
        kind: "important",
        title: "Honest missing-pillar scoring (never zero)",
        body: "If a new vendor has zero scored org-wide history notes, Historical shows Insufficient Data and composite weights renormalize across available pillars with a PROVISIONAL badge. Disqualified vendors stay visible for transparency but cannot win #1 when Qualified Only is active.",
      },
      {
        kind: "tip",
        title: "Presets & no artificial vendor cap",
        body: "Switch instantly between Balanced (35/35/30), Cost-First (60/25/15), and Quality & Reliability (25/40/35), or enter custom weights summing to 100%. The Custom Scenario Simulator supports any positive max_vendors count (blank = unrestricted).",
      },
    ],
    steps: [
      {
        title: "Review Weighted Vendor Scorecard",
        detail: "Compare Lowest Unit Cost vs. Best Technical vs. Best Historical vs. Best Overall. When lowest cost differs from Best Overall, a divergence banner explains the exact point gap.",
      },
      {
        title: "Compare multi-vendor split scenarios",
        detail: "Review exact subset allocations with conditional discounts re-evaluated per scenario and YoY savings strictly on comparable lines.",
      },
      {
        title: "Finalize & lock the award (or Re-Award)",
        detail: "Click Finalize Award (or Finalize Award to Vendor X from the scorecard), enter approver name and mandatory rationale (≥5 chars), acknowledge any open provisional notes, and confirm. PostgreSQL records status='awarded', writes an immutable decisions entry + audit_events record, and displays an AWARDED badge on the dashboard.",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/award/scorecard",
        summary: "Compute the pure-Decimal weighted vendor scorecard (optional query overrides preview without saving).",
        curlExample: 'curl "http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/scorecard?commercial_weight=35&technical_weight=35&historical_weight=30"',
      },
      {
        method: "PUT",
        path: "/api/rfx/{rfx_id}/award/scorecard/config",
        summary: "Validate weights sum to 100%, persist scorecard configuration on the RFx, log audit event, and recompute.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            commercial_weight: 35,
            technical_weight: 35,
            historical_weight: 30,
            cost_basis: "tco_if_known",
            qualified_only: true,
          },
          null,
          2
        ),
        curlExample: `curl -X PUT http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/scorecard/config \\
  -H "Content-Type: application/json" \\
  -d '{"commercial_weight":35,"technical_weight":35,"historical_weight":30,"cost_basis":"tco_if_known","qualified_only":true}'`,
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/award/memo",
        summary: "Generate the defensible Award Memo with comparison scenarios, weighted scorecard, qualification gate, and final award snapshot.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/memo",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/award/final",
        summary: "Return the confirmed final award snapshot for an RFx, or null if not yet awarded.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/final",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/award/finalize",
        summary: "Persist final award allocation + scorecard snapshot, set rfx.status='awarded', and log immutable approval decision.",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            name: "Cheapest Split — Qualified Only",
            qualified_only: true,
            max_vendors: null,
            excluded_vendors: [],
            apply_conditional_discounts: true,
            use_landed_if_known: true,
            rationale: "Approved after technical and commercial review",
            approved_by: "Category Manager",
            acknowledge_provisional: true,
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/finalize \\
  -H "Content-Type: application/json" \\
  -d '{"name":"Cheapest Split — Qualified Only","qualified_only":true,"rationale":"Approved after review","approved_by":"Category Manager","acknowledge_provisional":true}'`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/award/scenario",
        summary: "Run and persist a custom deterministic award scenario (no upper cap on max_vendors).",
        headers: "Content-Type: application/json",
        bodyExample: JSON.stringify(
          {
            name: "Custom Qualified Split",
            qualified_only: true,
            max_vendors: null,
            excluded_vendors: [],
            apply_conditional_discounts: true,
            default_freight_assumption_inr_pc: "1.25",
            use_landed_if_known: true,
          },
          null,
          2
        ),
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/award/scenario \\
  -H "Content-Type: application/json" \\
  -d '{"name":"Custom Qualified Split","qualified_only":true,"max_vendors":null,"apply_conditional_discounts":true}'`,
      },
    ],
  },
  {
    id: "data-sharing",
    group: "analysis-sharing",
    title: "Data Sharing & Package Exports (/share)",
    eyebrow: "Topbar Route · /share",
    summary:
      "Bundle accepted RFx data sections into downloadable DOCX, PDF, XLSX, PNG, JPEG, or combined ZIP packages (including immutable original attachments from document_blobs), or save a stubbed email share record — all logged in audit_events.",
    keywords: ["share", "export", "zip", "pdf", "xlsx", "docx", "png", "jpeg", "email save", "revision history"],
    steps: [
      {
        title: "Choose an active RFx",
        detail: "Soft-deleted and closed RFx records are automatically excluded from /share.",
      },
      {
        title: "Select data sections & format",
        detail: "Pick which sections to include, optionally toggle pending/rejected revision history, select one of 6 formats (ZIP bundles originals), and download.",
      },
      {
        title: "Optional stubbed email share",
        detail: "Preview and save an email share record in PostgreSQL (clearly labelled stubbed — no real SMTP is sent).",
      },
    ],
    apis: [
      {
        method: "GET",
        path: "/api/rfx/share/eligible",
        summary: "List active non-archived RFx records eligible for sharing.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/share/eligible",
      },
      {
        method: "GET",
        path: "/api/rfx/{rfx_id}/share/options",
        summary: "List selectable export sections and counts for one RFx.",
        curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/share/options",
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/share/export",
        summary: "Generate and download an audit-logged share package (docx, pdf, xlsx, png, jpeg, or zip).",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/share/export \\
  -H "Content-Type: application/json" \\
  -d '{"fmt":"zip","sections":[],"include_revision_history":false}' --output rfx_share.zip`,
      },
      {
        method: "POST",
        path: "/api/rfx/{rfx_id}/share/email-save",
        summary: "Persist a simulated email share record (no real SMTP).",
        headers: "Content-Type: application/json",
        curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/share/email-save \\
  -H "Content-Type: application/json" \\
  -d '{"recipients":["buyer@example.com"],"subject":"RFx Share Package","body_text":"Sharing latest accepted evaluation data.","selected_sections":[]}'`,
      },
    ],
  },
  {
    id: "org-vendor-memory",
    group: "orders-sellers",
    title: "Org-Wide Vendor Memory & Rough Feedback Notes",
    eyebrow: "Cross-RFx Knowledge Base",
    summary:
      "Vendors belong to the entire organization, not a single RFx. Capture rough buyer feedback (currency quirks, shipping exclusions, turnaround time, credit days, origin, tolls/duties), AI-clean it into editable structured traits, keep immutable note revisions, and retain historical quotes for relative pricing rules.",
    keywords: ["vendors", "notes", "feedback", "persona", "quirks", "history", "org", "usd", "shipping", "credit", "lead time", "tolls", "categories", "catalog"],
    callouts: [
      {
        kind: "important",
        title: "Untrusted vendor files never mutate org vendor memory",
        body: "AI note cleaning runs with zero tools strictly on buyer-authored text and returns an editable preview. Confirmed traits are promoted to the vendor profile only after explicit buyer action.",
      },
    ],
    apis: [
      { method: "GET", path: "/api/vendors", summary: "List all org-wide vendors with RFx, note, and quote-history counts.", curlExample: "curl http://127.0.0.1:8000/api/vendors" },
      { method: "GET", path: "/api/vendors/rankings", summary: "Deterministically rank all org-wide vendors across structured buyer notes (Preferred | Conditional | Watch | High Risk | Insufficient Data), area leaders, and trends.", curlExample: "curl http://127.0.0.1:8000/api/vendors/rankings" },
      { method: "POST", path: "/api/vendors", summary: "Create an org-wide vendor profile with origin, currency, shipping responsibility, lead time, credit days, and tolls.", curlExample: `curl -X POST http://127.0.0.1:8000/api/vendors -H "Content-Type: application/json" -d '{"name":"Pune Pack Co","vendor_code":"PP1","origin_city":"Pune","origin_state":"Maharashtra","origin_country":"IN","default_currency":"USD","shipping_responsibility":"buyer_ex_works","typical_lead_time_days":10,"typical_credit_days":30}'` },
      { method: "GET", path: "/api/vendors/{vendor_id}", summary: "Get full org vendor profile, active/archived feedback notes, RFx participation, and quote history.", curlExample: "curl http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>" },
      { method: "PATCH", path: "/api/vendors/{vendor_id}", summary: "Update org-level vendor profile attributes (audit-logged).", curlExample: `curl -X PATCH http://127.0.0.1:8000/api/vendors/<VENDOR_UUID> -H "Content-Type: application/json" -d '{"typical_lead_time_days":12,"typical_credit_days":45}'` },
      { method: "POST", path: "/api/vendors/{vendor_id}/notes/clean", summary: "Preview zero-tool AI cleaning of a rough buyer note into structured traits.", curlExample: `curl -X POST http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/notes/clean -H "Content-Type: application/json" -d '{"raw_note":"always quotes USD, excludes shipping, 10 day turnaround from Pune, 30 day credit"}'` },
      { method: "POST", path: "/api/vendors/{vendor_id}/notes", summary: "Save a verbatim rough feedback note (and optional cleaned summary/traits) with revision 1.", curlExample: `curl -X POST http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/notes -H "Content-Type: application/json" -d '{"raw_note":"always quotes USD, excludes shipping"}'` },
      { method: "PATCH", path: "/api/vendors/{vendor_id}/notes/{note_id}", summary: "Edit or archive a feedback note (appends immutable revision).", curlExample: `curl -X PATCH http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/notes/<NOTE_UUID> -H "Content-Type: application/json" -d '{"status":"archived","change_reason":"Outdated"}'` },
      { method: "GET", path: "/api/vendors/{vendor_id}/notes/{note_id}/revisions", summary: "List immutable revision history of a vendor feedback note.", curlExample: "curl http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/notes/<NOTE_UUID>/revisions" },
      { method: "POST", path: "/api/vendors/{vendor_id}/notes/{note_id}/apply-to-profile", summary: "Promote reviewed traits from a note into the org vendor profile.", curlExample: "curl -X POST http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/notes/<NOTE_UUID>/apply-to-profile" },
      { method: "POST", path: "/api/vendors/{vendor_id}/quote-history", summary: "Add a historical quote anchor (last_awarded, last_quoted, contract_active) to the org ledger.", curlExample: `curl -X POST http://127.0.0.1:8000/api/vendors/<VENDOR_UUID>/quote-history -H "Content-Type: application/json" -d '{"item_code":"BOX-1","item_description":"5-Ply Carton","quote_kind":"last_awarded","unit_price":"100","currency":"INR","unit_basis":"per_piece","period_label":"FY2025-26"}'` },
      { method: "GET", path: "/api/catalog/categories", summary: "List org spend categories used for relative commercial rules.", curlExample: "curl http://127.0.0.1:8000/api/catalog/categories" },
      { method: "GET", path: "/api/catalog/items", summary: "List canonical org catalog SKUs with multi-category links.", curlExample: "curl http://127.0.0.1:8000/api/catalog/items" },
    ],
  },
  {
    id: "questionnaires-template-tco-rules",
    group: "evaluation",
    title: "Default Questionnaires, Excel Template, Relative Rules & TCO",
    eyebrow: "Comparability & Total Landed Cost",
    summary:
      "New RFx events auto-seed 10 editable org-default questionnaire items, export a 4-tab standard vendor Excel template (.xlsx), resolve relative pricing clauses (+10% vs last year, -15% plastics, +5% paper vs +10% packing tape) deterministically in Decimal, and compute Total Landed & Risk-Adjusted Cost (tolls/duties, working-capital credit cost, lead-time delay cost) with ranking-stability flip thresholds.",
    keywords: ["questionnaire", "default", "template", "excel", "xlsx", "relative rules", "tco", "tolls", "credit", "lead time", "flip thresholds", "uq", "locale", "edge cases"],
    apis: [
      { method: "GET", path: "/api/settings/default-questionnaire", summary: "List org-default questionnaire template questions seeded into new RFx events.", curlExample: "curl http://127.0.0.1:8000/api/settings/default-questionnaire" },
      { method: "POST", path: "/api/settings/default-questionnaire", summary: "Create or update an org-default questionnaire item.", curlExample: `curl -X POST http://127.0.0.1:8000/api/settings/default-questionnaire -H "Content-Type: application/json" -d '{"q_num":10,"category":"Sustainability","question_text":"Attach FSC certificate if available.","is_mandatory":false,"requires_attachment":true,"required_cert_type":"FSC"}'` },
      { method: "POST", path: "/api/rfx/{rfx_id}/questions", summary: "Add a custom question to an RFx questionnaire.", curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questions -H "Content-Type: application/json" -d '{"category":"Logistics","question_text":"Confirm highway toll liability.","is_mandatory":true}'` },
      { method: "POST", path: "/api/rfx/{rfx_id}/questions/reorder", summary: "Reorder active questionnaire questions atomically.", curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questions/reorder -H "Content-Type: application/json" -d '{"ordered_question_ids":["<Q_UUID_1>","<Q_UUID_2>"]}'` },
      { method: "POST", path: "/api/rfx/{rfx_id}/questions/reset-defaults", summary: "Reset an RFx questionnaire to the 10 org-default questions.", curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questions/reset-defaults" },
      { method: "DELETE", path: "/api/rfx/{rfx_id}/questions/{question_id}", summary: "Soft-delete one question from an RFx questionnaire.", curlExample: "curl -X DELETE http://127.0.0.1:8000/api/rfx/<RFX_UUID>/questions/<Q_UUID>" },
      { method: "GET", path: "/api/rfx/{rfx_id}/template.xlsx", summary: "Download formula-injection-safe 4-tab standard vendor quotation Excel template.", curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/template.xlsx --output RFx-Vendor-Template.xlsx" },
      { method: "GET", path: "/api/rfx/{rfx_id}/relative-rules", summary: "List relative commercial pricing rules for an RFx.", curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/relative-rules" },
      { method: "POST", path: "/api/rfx/{rfx_id}/relative-rules", summary: "Create a relative commercial pricing rule.", curlExample: `curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/relative-rules -H "Content-Type: application/json" -d '{"vendor_id":"<VENDOR_UUID>","scope_type":"category","scope_value":"plastics","operator":"percent_delta","adjustment_value":-15,"raw_span":"15% discount for plastics"}'` },
      { method: "POST", path: "/api/rfx/{rfx_id}/relative-rules/resolve", summary: "Deterministically resolve rules against org quote history (flags collisions as ambiguous and missing anchors as missing).", curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/relative-rules/resolve" },
      { method: "GET", path: "/api/rfx/{rfx_id}/tco", summary: "Get TCO assumptions, per-vendor breakdown, and ranking-stability flip thresholds.", curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/tco" },
      { method: "PUT", path: "/api/rfx/{rfx_id}/tco/config", summary: "Save buyer location, cost of capital % p.a., target lead time, and delay cost %/day, then recompute TCO.", curlExample: `curl -X PUT http://127.0.0.1:8000/api/rfx/<RFX_UUID>/tco/config -H "Content-Type: application/json" -d '{"buyer_state":"Maharashtra","buyer_country":"IN","cost_of_capital_pct_annual":10,"credit_benchmark_days":30,"target_lead_time_days":10,"delay_cost_pct_per_day":0.1}'` },
      { method: "POST", path: "/api/rfx/{rfx_id}/tco/recompute", summary: "Recompute pure-Decimal TCO fields across all current normalized cells.", curlExample: "curl -X POST http://127.0.0.1:8000/api/rfx/<RFX_UUID>/tco/recompute" },
      { method: "PATCH", path: "/api/rfx/{rfx_id}/vendors/{vendor_id}/logistics", summary: "Update per-RFx vendor origin, shipping responsibility, lead time, credit days, or tolls/duties.", curlExample: `curl -X PATCH http://127.0.0.1:8000/api/rfx/<RFX_UUID>/vendors/<VENDOR_UUID>/logistics -H "Content-Type: application/json" -d '{"origin_state":"Gujarat","quoted_lead_time_days":14,"quoted_credit_days":45,"toll_duty_pct":2.5}'` },
      { method: "GET", path: "/api/rfx/{rfx_id}/flip-thresholds", summary: "Compute exact INR/pc gap where #2 vendor overtakes #1 on contested/uncertain lines.", curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/flip-thresholds" },
      { method: "GET", path: "/api/rfx/{rfx_id}/vendor-org-notes", summary: "Get compact org-level vendor notes & logistics priors for the RFx Comparison Grid.", curlExample: "curl http://127.0.0.1:8000/api/rfx/<RFX_UUID>/vendor-org-notes" },
    ],
  },
  {
    id: "api-reference",
    group: "reference",
    title: "Complete API Reference Matrix",
    eyebrow: "Quick Lookup · 105 Paths / 121 Operations",
    summary:
      "Consolidated index of every FastAPI endpoint exposed by the backend. For live interactive schemas and Try-It-Out execution, open /docs on the backend host (default http://127.0.0.1:8000/docs).",
    keywords: ["api", "reference", "endpoints", "swagger", "rest", "openapi", "matrix", "curl", "routes", "jobs", "bulk"],
    tables: [
      {
        caption: "All Backend Endpoint Groups (105 paths · 121 operations)",
        columns: ["Router / Area", "Method & Path", "Notes"],
        rows: [
          ["System", "GET /api/health · GET /api/models", "DB connectivity & live OpenAI role mapping"],
          ["Background Jobs & Workers", "GET /api/jobs · GET /api/jobs/workers · GET /api/jobs/{job_id} · POST /api/jobs/{job_id}/cancel · POST /api/jobs/{job_id}/retry", "Durable PostgreSQL 2-worker queue (FOR UPDATE SKIP LOCKED), HTTP 202 async_job support"],
          ["Documents", "GET /api/documents/{version_id}/blob · POST /api/documents/upload", "Immutable BYTEA binary storage & optional async/sync extraction"],
          ["RFx Lifecycle & Random Generator", "GET /api/rfx · GET /api/rfx/archived (alias /deleted) · POST /api/rfx · POST /api/rfx/generate-preview · POST /api/rfx/generate-commit · GET /api/rfx/{id} · DELETE /api/rfx/{id} · POST /api/rfx/{id}/delete · POST /api/rfx/{id}/restore · GET /api/rfx/{id}/audit-events", "Dual ID, AI-authored Random RFx (boxes, twine kg, tape/film roll), org FX inheritance, password-gated Archive & batch-safe restore"],
          ["Org Profile & Offices", "GET/PUT /api/org · GET/POST /api/org/offices · PATCH/DELETE /api/org/offices/{office_id}", "Single-org profile, default FX (USD=95, EUR=100 INR) & delivery offices with 409 in-use archive guard"],
          ["Co-pilot, BOQ Import, Lock, Comms & Approvals", "GET /api/rfx/{id}/full · PATCH /api/rfx/{id} · PATCH /api/rfx/{id}/lines/{lid} · POST /api/rfx/{id}/lines/import-preview · POST /api/rfx/{id}/lines/import-commit · POST /api/rfx/{id}/questions · PATCH/DELETE /api/rfx/{id}/questions/{qid} · POST /api/rfx/{id}/questions/reorder · POST /api/rfx/{id}/questions/reset-defaults · POST /api/rfx/{id}/questionnaire/lock-and-invite · POST /api/rfx/{id}/vendors/invite · GET /api/rfx/{id}/template.xlsx · POST /api/rfx/{id}/approve · POST /api/rfx/{id}/copilot/chat · GET /api/rfx/{id}/emails · POST /api/rfx/{id}/emails/generate-invites · POST /api/rfx/{id}/emails/reply-upload · POST /api/rfx/{id}/documents/{vid}/reingest · GET /api/rfx/{id}/pending-vendors · POST /api/rfx/{id}/pending-vendors/submit · POST /api/rfx/{id}/pending-vendors/{aid}/decide", "409-enforced questionnaire lock, BOQ line import, auto Outbox invites, email-body reconciliation, re-ingest, new-vendor cross-check queue & 4-tab .xlsx template"],
          ["Org Vendors & Catalog", "GET/POST /api/vendors · GET /api/vendors/rankings · GET/PATCH /api/vendors/{vid} · POST /api/vendors/{vid}/notes/clean · POST /api/vendors/{vid}/notes · PATCH /api/vendors/{vid}/notes/{nid} · GET /api/vendors/{vid}/notes/{nid}/revisions · POST /api/vendors/{vid}/notes/{nid}/apply-to-profile · POST /api/vendors/{vid}/quote-history · GET/POST /api/catalog/categories · GET/POST /api/catalog/items", "Org-wide vendor memory, deterministic historical rankings & area-fit leaders, immutable note revisions, multi-category catalog & longitudinal quote archive"],
          ["Procurement Intelligence (TCO & Rules)", "GET/POST /api/settings/default-questionnaire · GET/POST /api/rfx/{id}/relative-rules · POST /api/rfx/{id}/relative-rules/resolve · GET /api/rfx/{id}/tco · PUT /api/rfx/{id}/tco/config · POST /api/rfx/{id}/tco/recompute · PATCH /api/rfx/{id}/vendors/{vid}/logistics · GET /api/rfx/{id}/flip-thresholds · GET /api/rfx/{id}/vendor-org-notes", "Default questionnaires, relative pricing rule collision resolver, tolls/credit/lead-time TCO & ranking-stability flip thresholds"],
          ["Comparison", "GET /api/rfx/{id}/comparison · GET /api/rfx/{id}/evidence/cell · GET /api/rfx/{id}/documents/{vid}/page/{n} · POST /api/rfx/{id}/recalc", "Normalized grid, 2-click provenance, PDF page PNG preview"],
          ["Revisions & Dedup", "GET /api/rfx/{id}/revisions · POST /api/rfx/{id}/revisions/{rev_id}/decide · GET /api/rfx/{id}/dedup-events", "Email reconciliation, Ignore/Do Not Consider, immutable version control & SHA-256 dedup"],
          ["Issues, FX, Scorecard & Award", "GET /api/rfx/{id}/issues · POST /api/rfx/{id}/issues/sync · POST /api/rfx/{id}/issues/{iid}/resolve · GET /api/rfx/{id}/decisions · GET/PUT /api/rfx/{id}/currency · POST /api/rfx/{id}/fx · GET /api/rfx/{id}/award/memo · GET /api/rfx/{id}/award/scorecard · PUT /api/rfx/{id}/award/scorecard/config · GET /api/rfx/{id}/award/final · POST /api/rfx/{id}/award/finalize · POST /api/rfx/{id}/award/scenario", "INR-ranked issues, trigger-protected decisions, USD/EUR FX, weighted 3-pillar scorecard, final award state & unrestricted max_vendors scenarios"],
          ["NL Analyst, Agent Sidebar & Bulk Decide", "GET/POST /api/rfx/{id}/analyst/sessions · GET /api/analyst/sessions/{sid}/messages · POST /api/analyst/sessions/{sid}/ask · GET /api/analyst/exports/{qid} · GET /api/rfx/{id}/agent/activity · GET /api/rfx/{id}/agent/checklist · GET /api/rfx/{id}/agent/review-summary · GET /api/rfx/{id}/agent/decision-items · POST /api/rfx/{id}/agent/bulk-decide · POST /api/rfx/{id}/agent/execute-action", "12-turn tool-calling loop over 8 read-only views + modular Agent Skills, live activity/checklist, grouped review summary, confirmation-gated actions, 50+ item Bulk Decide & XLSX/CSV/PDF exports"],
          ["QGenerator MCP Integration", "GET /api/integrations/qgenerator/health · GET /api/integrations/qgenerator/tools · POST /api/integrations/qgenerator/generate-package", "Streamable HTTP MCP client for test-packet generation (API keys never exposed to frontend)"],
          ["Data Sharing", "GET /api/rfx/share/eligible · GET /api/rfx/{id}/share/options · POST /api/rfx/{id}/share/export · POST /api/rfx/{id}/share/email-save", "6 export formats + stubbed email share"],
          ["Operator (/sudo)", "GET /api/sudo/rfx · GET /api/sudo/vendors · GET /api/sudo/rfx/{id}/vendors · POST /api/sudo/rfx/{id}/vendors · POST /api/sudo/rfx/{id}/vendors/{vid}/ai-check · PATCH /api/sudo/rfx/{id}/vendors/{vid} · POST /api/sudo/rfx/{id}/vendors/{vid}/smart-modify · POST /api/sudo/rfx/{id}/trigger · GET /api/sudo/rfx/{id}/executions", "Idempotent seller create/link, AI-checked modify & re-quote routing, reprocessing, TCO, rule & questionnaire triggers (async_job queue support)"],
        ],
      },
    ],
  },
  {
    id: "security-troubleshooting",
    group: "reference",
    title: "Security, Stubbed Plumbing & Troubleshooting",
    eyebrow: "Operations & Safety",
    summary:
      "Key safety boundaries protecting procurement integrity, honest boundaries of simulated plumbing, and quick fixes for the most common HTTP status codes and UI states.",
    keywords: ["security", "prompt injection", "untrusted", "errors", "403", "404", "409", "503", "troubleshooting", "limitations", "password"],
    tables: [
      {
        caption: "Common HTTP responses & how to resolve them",
        columns: ["Code", "Situation", "Resolution"],
        rows: [
          ["202 Accepted", "Heavy task queued onto the PostgreSQL 2-worker pool (async_job=true or bulk batch >10).", "Monitor progress in the topbar W:x/2 · Q:y Queue drawer or poll GET /api/jobs/{job_id}."],
          ["400 Bad Request", "confirmed=false on a /sudo action, unsupported upload extension, invalid action_type, or missing rationale.", "Confirm explicitly in the modal (confirmed=true), use supported file formats, and supply required inputs."],
          ["403 Forbidden", "Incorrect RFX_DELETE_PASSWORD supplied during archive.", "Verify RFX_DELETE_PASSWORD in server .env; failed attempts are logged safely with zero secret stored."],
          ["404 Not Found", "RFx ID does not exist/archived, OR a stale backend server lacks newer /agent/* or /api/jobs routes.", "Check Active RFx Dashboard (/) or restore from /archived. On Agent Sidebar 404, restart uvicorn so latest routes load, then click Retry."],
          ["409 Conflict", "Questionnaire already locked (read-only), delivery office in use, duplicate vendor_code, seller already linked, or Idempotency-Key reused across different RFx IDs.", "Once locked for Suppliers & Invites, questionnaires cannot be edited. For sellers, use Modify (AI Check) or set link_existing_if_code_exists=true."],
          ["503 Service Unavailable", "RFX_DELETE_PASSWORD unset on server, or OpenAI live model validation failed.", "Configure required .env keys and check GET /api/models."],
        ],
      },
    ],
    callouts: [
      {
        kind: "important",
        title: "Untrusted vendor files & prompt-injection defense",
        body: "Vendor files and emails are strictly untrusted data. All extraction and /sudo AI-check calls run with zero tools and wrap content inside explicit <untrusted_vendor_document> delimiters. Embedded instructions trying to override pricing, ranking, or qualification are ignored and flagged as issues.",
      },
      {
        kind: "stubbed",
        title: "Simulated components",
        body: "Email dispatch (RFx invites, clarification requests, and /share email saves) is simulated in PostgreSQL with no real SMTP transport. AI extraction, verification, deterministic normalization, soft delete, and exports all execute live against PostgreSQL.",
      },
    ],
  },
];
