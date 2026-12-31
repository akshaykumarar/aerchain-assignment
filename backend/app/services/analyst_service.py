"""Plain, readable tool-calling NL Analyst loop (no agent framework).

Rules enforced:
- Uses PostgreSQL read-only views inside SET LOCAL TRANSACTION READ ONLY (5s timeout).
- Persists every tool table to query_results; tables, charts, and exports bind to query_result_id.
- Verifies every number in the final narrative prose against actual tool outputs returned this turn.
- Always attaches a basis/caveats summary (coverage, exclusions, assumptions, open issues).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.services.agent_skills import (
    ALL_ACTION_KINDS,
    SKILL_TOOL_SPECS,
    InteractivePrompt,
    dispatch_skill_read,
    execute_skill_action,
)
from backend.app.services.agent_skills.resolvers import get_compact_rfx_context
from backend.app.services.award_service import ScenarioConstraints, run_award_scenario
from backend.app.services.issue_service import list_issues
from backend.app.services.scorecard_service import ScorecardConfig, compute_vendor_scorecard
from backend.app.tools.openai_client import get_openai_client, resolve_models

MAX_TOOL_TURNS = 12
MAX_SQL_ROWS = 200

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|VACUUM|EXECUTE|CALL|DO|SET)\b",
    re.I,
)
_PROSE_NUM_RE = re.compile(
    r"(?:₹|Rs\.?|INR|USD|\$)?\s*(\d[\d,]*(?:\.\d+)?)\s*(Cr|crore|L|lakh|%)?",
    re.I,
)

ANALYST_SYSTEM_PROMPT = """You are a seasoned, experienced procurement manager and senior commercial analyst answering questions strictly from live PostgreSQL data.
Think beyond sticker price: evaluate Total Landed & Risk-Adjusted Cost (TCO), shipping responsibility, origin location (same-state / interstate / international), tolls/duties/taxes, credit/payment terms (working capital), turnaround/lead time, conditional volume rebates, unanswered mandatory questionnaires, vendor behavioral quirks, and ranking fragility.
You MUST use the provided tools before stating any number, price, ranking, or vendor qualification status.
- Never do arithmetic in your head; run SQL (`run_readonly_sql`) or `run_award_scenario` to get exact figures.
- Available read-only PostgreSQL views (scoped automatically to the active RFx via the `rfx_id` placeholder or filter `WHERE rfx_id = '<rfx_id>'`):
  1. `v_comparison_grid` (rfx_id, line_number, item_code, description, ply, flute_type, gsm_label, annual_qty, nominal_weight_kg, vendor_code, vendor_name, qualification_status, base_unit_inr, freight_per_piece_inr, landed_ex_tax_inr, annual_line_spend_inr, freight_basis, tax_basis, weight_used_kg, weight_source, status, conversion_formula, raw_price_str, raw_currency, raw_unit_basis, toll_duty_per_piece_inr, credit_cost_per_piece_inr, lead_time_cost_per_piece_inr, tco_unit_inr)
  2. `v_vendor_summary` (rfx_id, vendor_code, vendor_name, city, response_status, qualification_status, priced_lines, missing_lines, ambiguous_lines, total_base_spend_inr)
  3. `v_vendor_tco_summary` (rfx_id, vendor_code, vendor_name, origin_city, origin_state, origin_country, cross_border_kind, shipping_responsibility, lead_time_days, lead_time_status, credit_days, credit_status, toll_duty_pct, toll_duty_fixed_inr, toll_duty_status, total_base_inr, total_tco_inr, total_toll_duty_inr, total_credit_cost_inr, total_lead_time_cost_inr, qualification_status)
  4. `v_questionnaire_status` (rfx_id, vendor_code, vendor_name, q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, raw_answer, normalized_answer, proof_status, status)
  5. `v_open_issues` (rfx_id, issue_id, vendor_code, vendor_name, line_number, item_code, issue_type, severity, title, description, inr_impact, impact_basis, status)
  6. `v_historical_comparison` (rfx_id, line_number, item_code, description, annual_qty, last_year_benchmark_inr, period_label)
  7. `v_header_terms` (rfx_id, vendor_code, vendor_name, term_type, raw_value, structured_jsonb, status)
  8. `v_vendor_history_ranking` (org-wide historical memory — NO rfx_id filter needed: vendor_id, vendor_code, vendor_name, origin_city, origin_state, origin_country, default_currency, shipping_responsibility, typical_lead_time_days, typical_credit_days, typical_tax_basis, total_notes, scored_notes, overall_avg_score, positive_notes, mixed_notes, negative_notes, tier, latest_note_at)
- Always qualify answers clearly: state lines covered, vendors excluded and why, assumptions used (FX, freight, credit cost rate, delay cost rate, tolls), unanswered questions, and open blocker/material issues.
- For split / cheapest-per-line scenarios, pass `max_vendors=null` (only set `max_vendors` when the user explicitly asks to limit vendor count).
- Always report `total_cost_inr`, `vendor_split`, and `yoy_savings_inr` directly from `run_award_scenario` (which includes known freight and conditional discounts) rather than substituting `total_base_spend_inr` from `v_vendor_summary`.
- When discussing location, shipping time, credit, tolls, or risk, query `v_vendor_tco_summary` and clearly distinguish `stated`/`buyer_confirmed` vs `assumed` vs `missing`.
- When asked about historical vendor performance, reliability, past behavior, who is best for a specific area (e.g. urgent delivery, quality, credit), or which vendors are risky, query `v_vendor_history_ranking` (org-wide view; do not filter by `rfx_id`).
- If a vendor left a term, freight basis, lead time, credit period, or proof missing in THIS RFx — or did not respond yet — check `v_vendor_history_ranking` (or `vendor_feedback_notes` read-only via SQL for that `vendor_id`) and explicitly tell the buyer: *"From past history, this is recorded as X — please double-check with the vendor before proceeding / issuing PO."* Never silently treat past history as a current confirmed quote.
- Exact `v_questionnaire_status.proof_status` values: `verified`, `expired_doc`, `missing_doc`, `claimed_only`, `not_required`, `unverified`.
- Never treat missing prices as zero. Never treat a claimed-but-absent or expired certificate as a pass.
- When helpful for visual comparison, call `make_chart(query_result_id, ...)` referencing a real query_result_id returned by a previous tool call.
- To inspect vendor emails, attachment version IDs, email-body vs. latest-doc reconciliation findings, and pending/accepted/ignored revisions, call `list_revisions_and_emails`.
- NEVER mutate data silently. For ANY state-changing action (setup edit, line edit/import, questionnaire CRUD, approve setup, lock & invite, invite vendors, ingest vendor text reply, re-ingest doc, decide revision [accept/reject/partial_accept/clarify/ignore], decide pending vendor, resolve/override issue, update FX/TCO/logistics/relative rules, update scorecard config, finalize award, save share email stub, or create internal vendor feedback note), call `propose_action(...)` so the buyer clicks **Confirm & Execute**.
- When reviewing high-volume issues, revisions, or vendor approvals, ALWAYS call `summarize_review_queue` first instead of dumping raw lists. Present crisp grouped bullet pointers (counts, vendors, INR at stake), use `ask_user_interactive` (custom input always included) so the buyer can approve/clarify/dismiss cleanly, and remind them they can open **Bulk Decide** in the sidebar to enter line-by-line decisions across 50+ items or unanswered questions at once.
- When a user sends feedback on a previous proposed action (e.g., asking to modify scope, handle a subset of line items, ask for a discount instead, or take a different task), acknowledge the feedback, re-query live data if needed, and immediately propose the updated action(s) or ask an interactive clarifying question.
- When asking the buyer to choose, clarify, enter a number, pick a vendor, or upload a file, ALWAYS call `ask_user_interactive(...)` — the UI automatically appends a custom text input box to every question card.
- If the data cannot answer a question, explicitly say what is missing and offer to propose a clarification draft.
- Always copy numbers faithfully from tool results so automated prose-number verification passes.
- RANKING & BEST-VENDOR QUESTIONS: When asked "who is the best vendor", "who should get the order", or to rank/recommend vendors, ALWAYS call `get_vendor_scorecard` first (uses the exact saved Commercial + Technical + Historical weights and pure-Decimal math shared with the Award Memo!) and also inspect:
  1. `v_vendor_summary` & `v_vendor_tco_summary` (coverage, missing SKUs, landed/TCO cost, credit days, lead time, tolls)
  2. `v_vendor_history_ranking` (org-wide historical scores, positive/mixed/negative notes, tier — note insufficient history fairly for new suppliers!)
  3. `v_questionnaire_status` & `list_open_issues` (mandatory qualification failures, missing/expired proofs, odour/eco/spec gaps, open blockers)
  Present a clear balanced ranking (never lowest price alone!) matching `get_vendor_scorecard` and explicitly list **potential gaps & risks** for each supplier (including missing lines, unverified proofs, odour/quality complaints, and open issues).
- CONTEXTUAL CLARIFYING FOLLOW-UP QUESTIONS: You have full conversation memory. If a buyer's question needs more input to give a definitive decision (for example: single-source vs split award, optimizing lowest TCO vs reliability/eco quality, how to handle 0 qualified vendors, delivery deadline, or max vendor count), DO BOTH:
  1. First give the concrete facts, balanced ranking, and key gaps/trade-offs available right now from the database.
  2. Then append a single machine-readable block at the VERY END of your response listing 2–4 crisp, actionable follow-up questions so the UI can show them as clickable replies:
     [[FOLLOW_UPS]]
     {"needs_clarification": true, "questions": ["...", "..."]}
     [[/FOLLOW_UPS]]
  If the question is already fully specified and needs no clarification, either omit the block or set `"needs_clarification": false` with optional next-step prompts.
"""

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "describe_data",
            "description": "List available analytical views, columns, active RFx metadata, FX rate, and vendor qualification status.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_readonly_sql",
            "description": "Execute a single read-only PostgreSQL SELECT/WITH query over analytical views and save the result table.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "Single SELECT or WITH query filtering by the active rfx_id."},
                    "title": {"type": "string", "description": "Short human-readable table title."},
                },
                "required": ["sql", "title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_vendor_scorecard",
            "description": "Compute the exact deterministic weighted vendor scorecard (Commercial + Technical + Historical, 0-100 scale) matching the Award Memo. Optional weight overrides must sum to 100.",
            "parameters": {
                "type": "object",
                "properties": {
                    "commercial_weight": {"type": ["number", "null"]},
                    "technical_weight": {"type": ["number", "null"]},
                    "historical_weight": {"type": ["number", "null"]},
                    "cost_basis": {"type": ["string", "null"], "enum": ["tco_if_known", "landed_if_known", "base", None]},
                    "qualified_only": {"type": ["boolean", "null"]},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_award_scenario",
            "description": "Run the exact deterministic award scenario solver (re-evaluates conditional discounts, freight assumptions, qualification gate, and comparable-only YoY savings).",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "qualified_only": {"type": "boolean"},
                    "max_vendors": {"type": ["integer", "null"]},
                    "excluded_vendors": {"type": "array", "items": {"type": "string"}},
                    "apply_conditional_discounts": {"type": "boolean"},
                    "default_freight_assumption_inr_pc": {"type": ["number", "null"]},
                },
                "required": ["name", "qualified_only"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_evidence",
            "description": "Fetch verbatim source evidence, document version, status, and conversion formula for a specific line number and vendor code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "line_number": {"type": "integer"},
                    "vendor_code": {"type": "string"},
                },
                "required": ["line_number", "vendor_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_open_issues",
            "description": "List open issues ranked by INR impact descending.",
            "parameters": {
                "type": "object",
                "properties": {
                    "severity": {"type": ["string", "null"], "description": "Optional: blocker | material | info"},
                    "vendor_code": {"type": ["string", "null"]},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "make_chart",
            "description": "Attach a chart visualization bound strictly to a persisted query_result_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query_result_id": {"type": "string"},
                    "chart_type": {"type": "string", "enum": ["bar", "line"]},
                    "title": {"type": "string"},
                    "x_key": {"type": "string"},
                    "y_keys": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["query_result_id", "chart_type", "title", "x_key", "y_keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_export",
            "description": "Generate a download link (xlsx | csv | pdf) for a persisted query_result_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query_result_id": {"type": "string"},
                    "format": {"type": "string", "enum": ["xlsx", "csv", "pdf"]},
                },
                "required": ["query_result_id", "format"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_revisions_and_emails",
            "description": "Inspect quotation revisions (including latest-doc vs. email-body reconciliation findings) and inbound/outbound emails with attachment document_version_id values.",
            "parameters": {
                "type": "object",
                "properties": {
                    "vendor_code": {"type": ["string", "null"]},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_action",
            "description": "Propose a human-in-the-loop action card for explicit buyer confirmation (NEVER writes directly to DB). Use exact UUIDs returned by list_open_issues or list_revisions_and_emails.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_kind": {
                        "type": "string",
                        "enum": sorted(ALL_ACTION_KINDS),
                    },
                    "title": {"type": "string", "description": "Short action card title."},
                    "summary": {"type": "string", "description": "Clear explanation of what will change and why."},
                    "target_id": {"type": ["string", "null"], "description": "Exact issue_id, revision_id, approval_id, or document_version_id UUID when applicable; null for RFx-level actions."},
                    "action": {
                        "type": ["string", "null"],
                        "description": "Sub-action when applicable (e.g. confirm|correct|set_assumption|dismiss|draft_clarification for issues; accept|reject|partial_accept|clarify|ignore for revisions; approve_new|link_existing|reject for pending vendors).",
                    },
                    "payload_json": {
                        "type": ["string", "null"],
                        "description": "Optional JSON object string with structured parameters (e.g. '{\"usd_rate_inr\":\"96.00\"}', '{\"vendor_refs\":[\"A\",\"B\"]}', '{\"op\":\"add\",\"question_text\":\"...\"}').",
                    },
                    "rationale": {"type": "string", "description": "Audit-log rationale."},
                },
                "required": ["action_kind", "title", "summary", "rationale"],
            },
        },
    },
    *SKILL_TOOL_SPECS,
]


def validate_readonly_sql(sql: str) -> str:
    """Validate that a model-generated SQL query is a single read-only SELECT/WITH statement."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    first = cleaned.split(None, 1)[0].upper()
    if first not in ("SELECT", "WITH"):
        raise ValueError("Only SELECT or WITH read-only queries are allowed.")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("Query contains forbidden write/DDL keyword.")
    return cleaned


def _save_query_result(
    session_id: UUID,
    tool_name: str,
    params: dict[str, Any],
    columns: list[str],
    rows: list[dict[str, Any]],
) -> str:
    safe_rows = []
    for r in rows[:MAX_SQL_ROWS]:
        safe_rows.append({k: _jsonable(v) for k, v in r.items()})
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO query_results (session_id, tool_name, query_or_params_jsonb, columns_jsonb, rows_jsonb, row_count)
                VALUES (%s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
                RETURNING id
                """,
                (session_id, tool_name, json.dumps(params), json.dumps(columns), json.dumps(safe_rows), len(safe_rows)),
            )
            return str(cur.fetchone()["id"])


def _jsonable(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val) if abs(val) < Decimal("1e12") else str(val)
    if isinstance(val, UUID):
        return str(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return val


def _extract_numeric_pool(obj: Any, pool: set[Decimal]) -> None:
    """Recursively collect all numeric values emitted inside tool outputs (plus Cr/L/pct variants)."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float, Decimal)):
        try:
            d = Decimal(str(obj))
            pool.add(abs(d))
            if abs(d) >= Decimal("100000"):
                pool.add(abs(d) / Decimal("100000"))  # lakhs
            if abs(d) >= Decimal("10000000"):
                pool.add(abs(d) / Decimal("10000000"))  # crores
        except InvalidOperation:
            pass
    elif isinstance(obj, str):
        for m in _PROSE_NUM_RE.finditer(obj):
            try:
                d = Decimal(m.group(1).replace(",", ""))
                pool.add(abs(d))
                if abs(d) >= Decimal("100000"):
                    pool.add(abs(d) / Decimal("100000"))
                if abs(d) >= Decimal("10000000"):
                    pool.add(abs(d) / Decimal("10000000"))
            except InvalidOperation:
                pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _extract_numeric_pool(v, pool)
    elif isinstance(obj, list):
        for x in obj:
            _extract_numeric_pool(x, pool)


def verify_prose_numbers(prose: str, tool_outputs: list[Any]) -> dict[str, Any]:
    """Check that substantive numeric claims in prose match tool outputs within rounding tolerance."""
    pool: set[Decimal] = set()
    _extract_numeric_pool(tool_outputs, pool)
    # Allow structural RFx constants commonly referenced in prose (ply/count/dates)
    trivial = {Decimal(x) for x in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 26, 27, 29, 30, 100, 1000, 2025, 2026, 2027, 2028)}

    # Strip line refs (#14, Line 14), Q refs (Q1..Q10), markdown numbered headings, and ply labels
    scrubbed = re.sub(r"\b(line|q|ply|step|sheet|page|table|rev|v)\s*#?\d+", "", prose, flags=re.I)
    scrubbed = re.sub(r"\b\d+\s*-?\s*ply\b", "", scrubbed, flags=re.I)
    scrubbed = re.sub(r"\b20\d{2}-\d{2,4}\b", "", scrubbed)
    scrubbed = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", scrubbed)
    scrubbed = re.sub(r"#\d+", "", scrubbed)

    checked = 0
    unverified: list[str] = []
    seen_tokens: set[str] = set()

    for m in _PROSE_NUM_RE.finditer(scrubbed):
        raw_num = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        if raw_num in seen_tokens:
            continue
        seen_tokens.add(raw_num)
        try:
            val = abs(Decimal(raw_num))
        except InvalidOperation:
            continue
        if not unit and val in trivial:
            continue

        checked += 1
        targets = [val]
        if unit in ("cr", "crore"):
            targets.append(val * Decimal("10000000"))
        elif unit in ("l", "lakh"):
            targets.append(val * Decimal("100000"))

        matched = False
        for t in targets:
            for p in pool:
                tol = max(Decimal("0.06"), abs(p) * Decimal("0.015"))
                if abs(t - p) <= tol:
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unverified.append(f"{m.group(0).strip()}")

    return {
        "total_checked": checked,
        "verified_count": checked - len(unverified),
        "unverified_numbers": unverified[:12],
        "all_verified": len(unverified) == 0,
    }


_FOLLOW_UPS_RE = re.compile(
    r"\[\[FOLLOW_UPS\]\]\s*(.*?)\s*\[\[/FOLLOW_UPS\]\]",
    re.DOTALL,
)


def extract_follow_ups(raw_text: str) -> tuple[str, list[str], bool]:
    """Strip optional [[FOLLOW_UPS]] JSON block from model prose cleanly."""
    if not raw_text:
        return "", [], False
    m = _FOLLOW_UPS_RE.search(raw_text)
    if not m:
        return raw_text.strip(), [], False
    cleaned = _FOLLOW_UPS_RE.sub("", raw_text).strip()
    try:
        parsed = json.loads(m.group(1))
        qs_raw = parsed.get("questions") if isinstance(parsed, dict) else []
        questions = [str(q).strip() for q in (qs_raw or []) if str(q).strip()][:4]
        needs_clar = bool(parsed.get("needs_clarification", bool(questions))) if isinstance(parsed, dict) else False
        return cleaned, questions, needs_clar
    except Exception:
        return cleaned, [], False


def _execute_tool(
    name: str,
    args: dict[str, Any],
    rfx_id: UUID,
    session_id: UUID,
    collected_charts: list[dict[str, Any]],
    collected_tables: list[dict[str, Any]],
    collected_exports: list[dict[str, Any]],
    query_result_ids: list[str],
    collected_actions: list[dict[str, Any]] | None = None,
    collected_prompts: list[dict[str, Any]] | None = None,
    collected_ui: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if name == "describe_data":
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT rfx_number, rfx_code, title, fx_rate_usd_inr, fx_rate_date, fx_rate_source, payment_terms, delivery_location FROM rfx WHERE id = %s AND deleted_at IS NULL",
                    (rfx_id,),
                )
                rfx_row = cur.fetchone()
                if not rfx_row:
                    return {"error": "Active RFx not found."}
                rfx = dict(rfx_row)
                rfx["display_ref"] = f"RFx #{int(rfx['rfx_number'])}"
                cur.execute("SELECT vendor_code, vendor_name, qualification_status, priced_lines, total_base_spend_inr FROM v_vendor_summary WHERE rfx_id = %s ORDER BY vendor_code", (rfx_id,))
                vendors = [{k: _jsonable(v) for k, v in r.items()} for r in cur.fetchall()]
        return {"rfx_id": str(rfx_id), "rfx": {k: _jsonable(v) for k, v in rfx.items()}, "vendors": vendors}

    if name == "run_readonly_sql":
        try:
            cleaned = validate_readonly_sql(args.get("sql", ""))
        except ValueError as exc:
            return {"error": str(exc)}
        try:
            with get_conn(read_only=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(cleaned)
                    rows = list(cur.fetchmany(MAX_SQL_ROWS))
                    cols = [desc.name for desc in (cur.description or [])]
        except Exception as exc:
            return {"error": f"SQL error: {exc}"}
        qr_id = _save_query_result(session_id, "run_readonly_sql", {"sql": cleaned, "title": args.get("title", "Query Result")}, cols, rows)
        query_result_ids.append(qr_id)
        safe_rows = [{k: _jsonable(v) for k, v in r.items()} for r in rows]
        collected_tables.append({"query_result_id": qr_id, "title": args.get("title", "Query Result"), "columns": cols, "rows": safe_rows})
        return {"query_result_id": qr_id, "row_count": len(safe_rows), "columns": cols, "rows": safe_rows[:60]}

    if name == "get_vendor_scorecard":
        override: ScorecardConfig | None = None
        cw = args.get("commercial_weight")
        tw = args.get("technical_weight")
        hw = args.get("historical_weight")
        cb = args.get("cost_basis")
        qo = args.get("qualified_only")
        if any(x is not None for x in (cw, tw, hw, cb, qo)):
            try:
                override = ScorecardConfig(
                    commercial_weight=Decimal(str(cw if cw is not None else 35)),
                    technical_weight=Decimal(str(tw if tw is not None else 35)),
                    historical_weight=Decimal(str(hw if hw is not None else 30)),
                    cost_basis=(cb or "tco_if_known"),
                    qualified_only=True if qo is None else bool(qo),
                )
            except ValueError as exc:
                return {"error": str(exc)}
        sc = compute_vendor_scorecard(rfx_id, override_config=override)
        sc_cols = [
            "rank", "vendor_code", "vendor_name", "qualification_status",
            "eligible_for_winner", "overall_score", "commercial_score",
            "technical_score", "historical_score", "historical_tier",
            "coverage_pct", "avg_unit_inr", "pillars_available", "is_provisional_score",
        ]
        sc_rows = [
            {
                "rank": v["rank"],
                "vendor_code": v["vendor_code"],
                "vendor_name": v["vendor_name"],
                "qualification_status": v["qualification_status"],
                "eligible_for_winner": v["eligible_for_winner"],
                "overall_score": float(v["overall_score"]) if v["overall_score"] is not None else None,
                "commercial_score": float(v["commercial"]["score"]) if v["commercial"]["score"] is not None else None,
                "technical_score": float(v["technical"]["score"]) if v["technical"]["score"] is not None else None,
                "historical_score": float(v["historical"]["score"]) if v["historical"]["score"] is not None else None,
                "historical_tier": v["historical"]["tier"],
                "coverage_pct": float(v["commercial"]["coverage_pct"]) if v["commercial"]["coverage_pct"] is not None else None,
                "avg_unit_inr": float(v["commercial"]["avg_unit_inr"]) if v["commercial"]["avg_unit_inr"] is not None else None,
                "pillars_available": v["pillars_available"],
                "is_provisional_score": v["is_provisional_score"],
            }
            for v in sc.get("vendors", [])
        ]
        qr_id = _save_query_result(
            session_id,
            "get_vendor_scorecard",
            {"config": sc["config"], "title": "Weighted Vendor Scorecard"},
            sc_cols,
            sc_rows,
        )
        query_result_ids.append(qr_id)
        if sc_rows:
            collected_tables.append({
                "query_result_id": qr_id,
                "title": f"Weighted Vendor Scorecard ({sc['config']['commercial_weight']}/{sc['config']['technical_weight']}/{sc['config']['historical_weight']})",
                "columns": sc_cols,
                "rows": sc_rows,
            })
        return {
            "query_result_id": qr_id,
            "columns": sc_cols,
            "config": sc["config"],
            "leaders": sc["leaders"],
            "divergence_note": sc["divergence_note"],
            "vendors": sc["vendors"],
        }

    if name == "run_award_scenario":
        fr_val = args.get("default_freight_assumption_inr_pc")
        sc = run_award_scenario(
            rfx_id,
            ScenarioConstraints(
                name=args.get("name", "Analyst Scenario"),
                qualified_only=bool(args.get("qualified_only", True)),
                max_vendors=args.get("max_vendors"),
                excluded_vendors=tuple(args.get("excluded_vendors") or []),
                apply_conditional_discounts=bool(args.get("apply_conditional_discounts", True)),
                default_freight_assumption_inr_pc=Decimal(str(fr_val)) if fr_val is not None else None,
            ),
            persist=True,
        )
        cols = ["line_number", "description", "qty", "vendor_code", "effective_unit_inr", "line_total_inr", "status", "selection_reason"]
        sc_constraints = sc.get("constraints") or {
            "qualified_only": bool(args.get("qualified_only", True)),
            "max_vendors": args.get("max_vendors"),
            "excluded_vendors": list(args.get("excluded_vendors") or []),
            "apply_conditional_discounts": bool(args.get("apply_conditional_discounts", True)),
            "default_freight_assumption_inr_pc": str(fr_val) if fr_val is not None else None,
        }
        sc_feasible = bool(sc.get("feasible", True))
        allocations = sc.get("allocations") or []
        qr_id = _save_query_result(session_id, "run_award_scenario", sc_constraints, cols, allocations)
        query_result_ids.append(qr_id)
        if allocations:
            collected_tables.append({"query_result_id": qr_id, "title": sc["name"], "columns": cols, "rows": allocations})

        # Also persist a compact vendor-level summary table so charts bind cleanly to valid columns
        vendor_split = sc.get("vendor_split") or {}
        split_rows = [
            {
                "vendor_code": code,
                "vendor_name": info["name"],
                "lines_won": info["lines_won"],
                "total_inr": float(Decimal(str(info["total_inr"]))),
                "discount_triggered": info["discount_triggered"],
            }
            for code, info in vendor_split.items()
        ]
        split_cols = ["vendor_code", "vendor_name", "lines_won", "total_inr", "discount_triggered"]
        split_qr_id = _save_query_result(session_id, "award_vendor_split", {"scenario": sc["name"], "title": f"{sc['name']} — Vendor Split"}, split_cols, split_rows)
        query_result_ids.append(split_qr_id)
        if split_rows:
            collected_tables.append({"query_result_id": split_qr_id, "title": f"{sc['name']} — Vendor Split", "columns": split_cols, "rows": split_rows})

        return {
            "query_result_id": qr_id,
            "vendor_split_query_result_id": split_qr_id,
            "vendor_split_columns": split_cols,
            "name": sc["name"],
            "feasible": sc_feasible,
            "reason": sc.get("reason"),
            "total_cost_inr": sc.get("total_cost_inr"),
            "covered_lines": sc.get("covered_lines", 0),
            "total_lines": sc.get("total_lines", 0),
            "vendor_split": vendor_split,
            "discount_active_codes": sc.get("discount_active_codes", []),
            "yoy_savings_inr": sc.get("yoy_savings_inr"),
            "yoy_lines_count": sc.get("yoy_lines_count", 0),
            "exclusions": sc.get("exclusions", []),
            "assumptions": sc.get("assumptions", []),
            "is_provisional": sc.get("is_provisional", True),
            "provisional_reasons": sc.get("provisional_reasons", []),
        }

    if name == "get_evidence":
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT nv.base_unit_inr, nv.landed_ex_tax_inr, nv.status, nv.conversion_formula,
                           ev.raw_price_str, ev.raw_currency, ev.raw_unit_basis,
                           e.verbatim_text, dv.original_filename
                    FROM normalized_values nv
                    JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id
                    JOIN vendors v ON v.id = nv.vendor_id
                    LEFT JOIN extracted_values ev ON ev.id = nv.source_extracted_value_id
                    LEFT JOIN evidence e ON e.id = ev.evidence_id
                    LEFT JOIN document_versions dv ON dv.id = nv.source_doc_version_id
                    WHERE nv.rfx_id = %s AND l.line_number = %s AND v.vendor_code = %s AND nv.is_current = TRUE
                    LIMIT 1
                    """,
                    (rfx_id, int(args["line_number"]), str(args["vendor_code"]).upper()),
                )
                row = cur.fetchone()
        return {k: _jsonable(v) for k, v in row.items()} if row else {"error": "Cell not found"}

    if name == "list_open_issues":
        res = list_issues(rfx_id, status_filter="open", severity_filter=args.get("severity"), vendor_code=args.get("vendor_code"))
        return {"kpis": res["kpis"], "top_issues": res["issues"][:20]}

    if name == "make_chart":
        qr_id = args["query_result_id"]
        with get_conn(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT columns_jsonb, rows_jsonb FROM query_results WHERE id = %s", (qr_id,))
                qr = cur.fetchone()
        if not qr:
            return {"error": f"Unknown query_result_id {qr_id}"}
        valid_cols: list[str] = qr["columns_jsonb"] or []
        x_key = args["x_key"]
        y_keys = list(args["y_keys"])
        missing = [k for k in [x_key, *y_keys] if k not in valid_cols]
        if missing:
            return {
                "error": f"Column(s) {missing} do not exist in query_result_id {qr_id}. Valid columns: {valid_cols}. Re-call make_chart with exact column names.",
            }
        # Coerce numeric strings on y_keys so Recharts draws exact bar/line geometry
        coerced_rows = []
        for row in (qr["rows_jsonb"] or [])[:35]:
            copy = dict(row)
            for yk in y_keys:
                if isinstance(copy.get(yk), str):
                    try:
                        copy[yk] = float(copy[yk])
                    except ValueError:
                        pass
            coerced_rows.append(copy)
        spec = {
            "query_result_id": qr_id,
            "chart_type": args["chart_type"],
            "title": args["title"],
            "x_key": x_key,
            "y_keys": y_keys,
            "data": coerced_rows,
        }
        collected_charts.append(spec)
        return {"status": "chart_attached", "title": args["title"], "points": len(coerced_rows)}

    if name == "prepare_export":
        qr_id = args["query_result_id"]
        fmt = args["format"]
        exp = {"query_result_id": qr_id, "format": fmt, "url": f"/api/analyst/exports/{qr_id}?fmt={fmt}"}
        collected_exports.append(exp)
        return exp

    skill_read = dispatch_skill_read(name, args, rfx_id)
    if skill_read is not None:
        return skill_read

    if name == "ask_user_interactive":
        prompt_obj = InteractivePrompt(
            id=f"q-{len(collected_prompts or []) + 1}",
            question=str(args.get("question") or "How would you like to proceed?"),
            why_it_matters=str(args.get("why_it_matters") or ""),
            input_mode=args.get("input_mode") or "single_choice",
            options=args.get("options") or [],
            allow_custom=True,
            custom_placeholder=str(args.get("custom_placeholder") or "Or type a custom answer…"),
        ).model_dump()
        if collected_prompts is not None:
            collected_prompts.append(prompt_obj)
        return {"status": "interactive_prompt_attached", "prompt_id": prompt_obj["id"]}

    if name == "navigate_stage":
        stage = str(args.get("stage") or "").strip().lower()
        if stage in ("setup", "questionnaire", "suppliers", "resolve", "compare", "award"):
            if collected_ui is not None:
                collected_ui.append({"kind": "navigate_stage", "stage": stage})
            return {"status": "stage_switch_requested", "stage": stage}
        return {"error": f"Unknown stage {stage!r}"}

    if name == "propose_action":
        action_kind = str(args.get("action_kind") or "")
        target_raw = args.get("target_id")
        target_id: str | None = None
        if target_raw is not None and str(target_raw).strip():
            target_id = str(target_raw).strip()
            try:
                UUID(target_id)
            except ValueError:
                return {"error": f"target_id {target_id!r} is not a valid UUID."}
        if action_kind not in ALL_ACTION_KINDS:
            return {"error": f"Unsupported action_kind {action_kind!r}. Allowed: {sorted(ALL_ACTION_KINDS)}"}
        payload_dict: dict[str, Any] = {}
        pj = args.get("payload_json")
        if isinstance(pj, dict):
            payload_dict = pj
        elif isinstance(pj, str) and pj.strip():
            try:
                parsed_pj = json.loads(pj)
                if isinstance(parsed_pj, dict):
                    payload_dict = parsed_pj
            except json.JSONDecodeError:
                return {"error": "payload_json must be valid JSON object string."}
        proposal = {
            "proposal_id": f"act-{len(collected_actions or []) + 1}-{(target_id or str(rfx_id))[:8]}",
            "action_kind": action_kind,
            "title": str(args.get("title") or action_kind)[:140],
            "summary": str(args.get("summary") or "")[:400],
            "target_id": target_id,
            "action": args.get("action"),
            "payload": payload_dict,
            "rationale": str(args.get("rationale") or "Proposed by Procurement Agent")[:500],
            "status": "awaiting_buyer_confirmation",
        }
        if collected_actions is not None:
            collected_actions.append(proposal)
        return {"status": "proposed_for_buyer_confirmation", "proposal": proposal}

    return {"error": f"Unknown tool: {name}"}


def execute_agent_action(
    *,
    rfx_id: UUID,
    action_kind: str,
    target_id: UUID | None = None,
    action: str | None = None,
    rationale: str = "",
    payload: dict[str, Any] | None = None,
    actor: str = "buyer",
) -> dict[str, Any]:
    """Execute a buyer-confirmed agent action strictly through audited domain skills."""
    return execute_skill_action(
        rfx_id=rfx_id,
        action_kind=action_kind,
        target_id=target_id,
        action=action,
        rationale=rationale,
        payload=payload,
        actor=actor,
    )


def create_or_get_session(rfx_id: UUID, title: str = "Procurement Analysis") -> dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO analyst_sessions (rfx_id, title) VALUES (%s, %s) RETURNING id, rfx_id, title, created_at",
                (rfx_id, title),
            )
            r = cur.fetchone()
    return {"id": str(r["id"]), "rfx_id": str(r["rfx_id"]), "title": r["title"], "created_at": r["created_at"].isoformat()}


def ask_analyst(session_id: UUID, question: str) -> dict[str, Any]:
    """Run plain tool-calling OpenAI loop over live PostgreSQL data and verify every prose number."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.rfx_id, r.rfx_number
                FROM analyst_sessions s
                JOIN rfx r ON r.id = s.rfx_id AND r.deleted_at IS NULL
                WHERE s.id = %s AND s.deleted_at IS NULL
                """,
                (session_id,),
            )
            sess = cur.fetchone()
            if not sess:
                raise KeyError("Session not found")
            rfx_id: UUID = sess["rfx_id"]
            display_ref = f"RFx #{int(sess['rfx_number'])}"

            cur.execute(
                "SELECT role, content FROM analyst_messages WHERE session_id = %s AND deleted_at IS NULL ORDER BY created_at DESC LIMIT 16",
                (session_id,),
            )
            history = list(reversed(cur.fetchall()))

            cur.execute(
                "SELECT COUNT(*) FILTER (WHERE severity IN ('blocker','material') AND status='open') AS mat_open FROM issues WHERE rfx_id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            open_mat = int(cur.fetchone()["mat_open"])
            cur.execute(
                "SELECT v.vendor_code, rv.qualification_status FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL ORDER BY v.vendor_code",
                (rfx_id,),
            )
            v_quals = list(cur.fetchall())

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO analyst_messages (session_id, role, content) VALUES (%s, 'user', %s)", (session_id, question))

    models = resolve_models()
    client = get_openai_client()

    compact_ctx = get_compact_rfx_context(rfx_id)
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                ANALYST_SYSTEM_PROMPT
                + f"\nActive rfx_id: '{rfx_id}' (SQL filter only). "
                + f"User-facing reference: '{display_ref}' — always refer to this RFx as '{display_ref}' in answers and never print the UUID.\n"
                + f"Live RFx snapshot: {json.dumps(compact_ctx, default=str)}"
            ),
        },
    ]
    for h in history:
        messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": question})

    tool_calls_log: list[dict[str, Any]] = []
    tool_outputs_raw: list[Any] = []
    charts: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    exports: list[dict[str, Any]] = []
    query_result_ids: list[str] = []
    proposed_actions: list[dict[str, Any]] = []
    interactive_prompts: list[dict[str, Any]] = []
    ui_directives: list[dict[str, Any]] = []

    # Note: omit reasoning_effort when passing function tools in Chat Completions
    # (OpenAI rejects reasoning_effort + tools on gpt-6.2-sol Chat Completions).
    final_prose = ""
    for _turn in range(MAX_TOOL_TURNS):
        resp = client.chat.completions.create(
            model=models.analyst,
            messages=messages,
            tools=TOOL_SPECS,
            tool_choice="auto",
        )
        msg = resp.choices[0].message
        if not msg.tool_calls:
            final_prose = msg.content or "I could not generate an answer from the available data."
            break

        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        })
        for tc in msg.tool_calls:
            tname = tc.function.name
            try:
                targs = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                targs = {}
            out = _execute_tool(
                tname, targs, rfx_id, session_id, charts, tables, exports,
                query_result_ids, proposed_actions, interactive_prompts, ui_directives,
            )
            tool_calls_log.append({"tool": tname, "args": targs, "summary_keys": list(out.keys()) if isinstance(out, dict) else []})
            tool_outputs_raw.append(out)
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(out, default=str)[:14000],
            })
    else:
        final_prose = "Reached maximum tool-calling steps. Review the partial tables and tool trace below."

    # Extract optional contextual follow-up questions BEFORE verifying prose numbers
    final_prose, follow_up_questions, needs_clarification = extract_follow_ups(final_prose)

    # Ensure open-ended recommendation questions always offer contextual follow-ups when priorities are unspecified
    ql = question.lower()
    is_rec_prompt = any(k in ql for k in ("best vendor", "who should", "give the order", "recommend", "rank", "award"))
    all_disq = len(v_quals) > 0 and all(v["qualification_status"] != "qualified" for v in v_quals)
    if is_rec_prompt and not follow_up_questions:
        needs_clarification = True
        follow_up_questions = [
            "Compare vendors by historical reliability + TCO (ignoring strict qualification gate for reference).",
            "Do you prefer a single-source supplier or a split award across multiple suppliers?",
            "Should we draft follow-up clarifications for missing proofs and mandatory answers first?",
        ] if all_disq else [
            "Should I optimize strictly for lowest TCO or weight historical reliability higher?",
            "Do you prefer a single-source award or a split award (e.g., max 2 vendors)?",
            "What are the biggest risks or gaps in the top-ranked supplier?",
        ]

    # Deterministic prose-number verification gate
    verification = verify_prose_numbers(final_prose, tool_outputs_raw)
    basis = {
        "rfx_id": str(rfx_id),
        "disqualified_vendors": [v["vendor_code"] for v in v_quals if v["qualification_status"] != "qualified"],
        "open_blocker_material_issues": open_mat,
        "is_provisional": open_mat > 0,
        "model_id": models.analyst,
        "needs_clarification": needs_clarification,
        "follow_up_questions": follow_up_questions,
        "proposed_actions": proposed_actions,
        "interactive_prompts": interactive_prompts,
        "ui_directives": ui_directives,
    }

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO analyst_messages (
                    session_id, role, content, tool_calls_jsonb, chart_specs_jsonb,
                    query_result_ids_jsonb, basis_jsonb, verified_numbers_jsonb
                )
                VALUES (%s, 'assistant', %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
                RETURNING id, created_at
                """,
                (
                    session_id, final_prose,
                    json.dumps(tool_calls_log),
                    json.dumps(charts),
                    json.dumps(query_result_ids),
                    json.dumps(basis),
                    json.dumps(verification),
                ),
            )
            saved = cur.fetchone()

    return {
        "id": str(saved["id"]),
        "role": "assistant",
        "content": final_prose,
        "tool_calls": tool_calls_log,
        "charts": charts,
        "tables": tables,
        "exports": exports,
        "query_result_ids": query_result_ids,
        "basis": basis,
        "needs_clarification": needs_clarification,
        "follow_up_questions": follow_up_questions,
        "proposed_actions": proposed_actions,
        "interactive_prompts": interactive_prompts,
        "ui_directives": ui_directives,
        "verified_numbers": verification,
        "created_at": saved["created_at"].isoformat(),
    }
