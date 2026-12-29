"""INR-impact-ranked Issue Queue, Buyer Resolution Actions, Clarification Drafts & Immutable Decision Log."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from backend.app.db.connection import get_conn
from backend.app.services.recalc_service import _parse_vendor_header_profile, run_recalculation
from backend.app.tools.openai_client import call_structured, resolve_models

Q2 = Decimal("0.01")
EST_DEFAULT_FREIGHT_INR_PC = Decimal("1.50")  # Conservative placeholder ONLY for ₹-at-stake ranking

CLARIFICATION_SYSTEM_PROMPT = """You are a senior procurement manager writing a crisp, polite, specific vendor clarification email.
Base the email strictly on the supplied issue facts. Do NOT fabricate numbers, do NOT promise award, and keep it concise and actionable."""


class ClarificationDraftPayload(BaseModel):
    subject: str
    body_text: str


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def sync_issues_from_state(rfx_id: UUID) -> dict[str, Any]:
    """Deterministically generate/refresh issues ranked by estimated INR impact.

    Existing resolved/dismissed issues keep their status via dedup_key ON CONFLICT DO NOTHING
    (or update impact only while still open).
    """
    created_or_kept = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError(f"RFx {rfx_id} not found")
            fx_rate = Decimal(str(rfx["fx_rate_usd_inr"]))
            fx_eur_rate = Decimal(str(rfx.get("fx_rate_eur_inr") or "93.50"))
            default_gst = Decimal(str(rfx["gst_default_rate_pct"]))

            cur.execute("SELECT * FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE", (rfx_id,))
            lines_by_id = {r["id"]: dict(r) for r in cur.fetchall()}

            cur.execute(
                "SELECT rfx_line_item_id, price_inr_per_piece FROM historical_prices WHERE rfx_id = %s AND vendor_id IS NULL",
                (rfx_id,),
            )
            ly_bench = {r["rfx_line_item_id"]: Decimal(str(r["price_inr_per_piece"])) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id
                WHERE rv.rfx_id = %s ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())

            cur.execute(
                "SELECT * FROM normalized_values WHERE rfx_id = %s AND is_current = TRUE",
                (rfx_id,),
            )
            norm_rows = list(cur.fetchall())

            # Peer median per line for missing/ambiguous INR-at-stake estimate
            line_prices: dict[UUID, list[Decimal]] = {}
            vendor_spend: dict[UUID, Decimal] = {v["id"]: Decimal("0") for v in vendors}
            vendor_qty: dict[UUID, Decimal] = {v["id"]: Decimal("0") for v in vendors}
            for nr in norm_rows:
                if nr["base_unit_inr"] is not None:
                    line_prices.setdefault(nr["rfx_line_item_id"], []).append(Decimal(str(nr["base_unit_inr"])))
                    vendor_spend[nr["vendor_id"]] += Decimal(str(nr["annual_line_spend_inr"] or "0"))
                    qty = Decimal(str(lines_by_id[nr["rfx_line_item_id"]]["annual_qty"]))
                    vendor_qty[nr["vendor_id"]] += qty

            def peer_est_price(lid: UUID) -> Decimal:
                if lid in ly_bench:
                    return ly_bench[lid]
                ps = line_prices.get(lid) or []
                if ps:
                    return Decimal(str(median([float(x) for x in ps])))
                return Decimal("0")

            def upsert_issue(
                *,
                vendor_id: UUID | None,
                line_id: UUID | None,
                doc_version_id: UUID | None,
                issue_type: str,
                severity: str,
                title: str,
                description: str,
                inr_impact: Decimal | None,
                impact_basis: str,
                dedup_key: str,
            ) -> None:
                nonlocal created_or_kept
                imp = _q2(inr_impact) if inr_impact is not None else None
                cur.execute(
                    """
                    INSERT INTO issues (
                        rfx_id, vendor_id, rfx_line_item_id, document_version_id,
                        issue_type, severity, title, description, inr_impact, impact_basis, dedup_key
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (rfx_id, dedup_key) WHERE dedup_key IS NOT NULL DO UPDATE
                        SET inr_impact = CASE WHEN issues.status = 'open' THEN EXCLUDED.inr_impact ELSE issues.inr_impact END,
                            impact_basis = CASE WHEN issues.status = 'open' THEN EXCLUDED.impact_basis ELSE issues.impact_basis END
                    """,
                    (rfx_id, vendor_id, line_id, doc_version_id, issue_type, severity, title, description, imp, impact_basis, dedup_key),
                )
                created_or_kept += 1

            vendor_by_id = {v["id"]: v for v in vendors}

            # 1. Cell-level issues (missing lines, unstated bundles, spec deviations, RSC weight sensitivity, assumed)
            rsc_by_vendor: dict[UUID, tuple[Decimal, list[int]]] = {}
            for nr in norm_rows:
                vid = nr["vendor_id"]
                lid = nr["rfx_line_item_id"]
                v = vendor_by_id[vid]
                line = lines_by_id[lid]
                qty = Decimal(str(line["annual_qty"]))
                flags = nr["flags_jsonb"] or []
                ln = line["line_number"]

                if nr["status"] == "missing":
                    est = peer_est_price(lid)
                    impact = est * qty if est > 0 else None
                    desc = f"Vendor {v['vendor_code']} did not quote Line #{ln} ({line['description']}). Never treated as ₹0."
                    if "last_year_reference_missing" in flags:
                        desc += " Email stated 'same as last year' but no historical vendor price exists for this SKU."
                    upsert_issue(
                        vendor_id=vid, line_id=lid, doc_version_id=nr["source_doc_version_id"],
                        issue_type="missing_line", severity="material",
                        title=f"Missing quote: Vendor {v['vendor_code']} · Line #{ln}",
                        description=desc, inr_impact=impact,
                        impact_basis=f"Est. qty ({int(qty):,}) × benchmark ₹{est:.2f}/pc",
                        dedup_key=f"missing:{vid}:{lid}",
                    )

                if "unit_ambiguity" in flags:
                    est = peer_est_price(lid)
                    impact = est * qty if est > 0 else None
                    upsert_issue(
                        vendor_id=vid, line_id=lid, doc_version_id=nr["source_doc_version_id"],
                        issue_type="unit_ambiguity", severity="blocker",
                        title=f"Unstated bundle size: Vendor {v['vendor_code']} · Line #{ln}",
                        description=f"Quoted per bundle without pieces-per-bundle specified on Line #{ln} ({line['description']}). Cannot convert to INR/pc without buyer assumption or vendor clarification.",
                        inr_impact=impact,
                        impact_basis=f"Full line spend at stake: {int(qty):,} × est. ₹{est:.2f}/pc",
                        dedup_key=f"unit_ambig:{vid}:{lid}",
                    )

                if "ambiguous_spec" in flags:
                    unit_val = Decimal(str(nr["base_unit_inr"] or peer_est_price(lid)))
                    upsert_issue(
                        vendor_id=vid, line_id=lid, doc_version_id=nr["source_doc_version_id"],
                        issue_type="ambiguous_spec", severity="material",
                        title=f"Specification deviation: Vendor {v['vendor_code']} · Line #{ln}",
                        description=f"Vendor quoted an alternate specification on Line #{ln} ({line['description']}). Review GSM/material equivalence before award.",
                        inr_impact=unit_val * qty,
                        impact_basis=f"Annual line value affected: {int(qty):,} × ₹{unit_val:.2f}/pc",
                        dedup_key=f"spec_dev:{vid}:{lid}",
                    )

                if "currency_inferred_assumed" in flags or "unit_inferred_assumed" in flags:
                    unit_val = Decimal(str(nr["base_unit_inr"] or "0"))
                    upsert_issue(
                        vendor_id=vid, line_id=lid, doc_version_id=nr["source_doc_version_id"],
                        issue_type="unit_inferred_assumed", severity="material",
                        title=f"Assumed INR/kg unit: Vendor {v['vendor_code']} · Line #{ln}",
                        description=f"Vendor omitted repeating currency/unit on Line #{ln}; inferred from sibling clause in same email. Marked Assumed until confirmed.",
                        inr_impact=unit_val * qty,
                        impact_basis=f"Annual line spend under assumption: {int(qty):,} × ₹{unit_val:.2f}/pc",
                        dedup_key=f"inferred_unit:{vid}:{lid}",
                    )

                if "weight_estimated_rsc" in flags and nr["sensitivity_low_inr"] is not None and nr["sensitivity_high_inr"] is not None:
                    spread = (Decimal(str(nr["sensitivity_high_inr"])) - Decimal(str(nr["sensitivity_low_inr"]))) * qty
                    prev_spread, prev_lines = rsc_by_vendor.get(vid, (Decimal("0"), []))
                    rsc_by_vendor[vid] = (prev_spread + spread, [*prev_lines, ln])

            # Group RSC derived weight uncertainty cleanly per vendor
            for vid, (spread_inr, lns) in rsc_by_vendor.items():
                v = vendor_by_id[vid]
                upsert_issue(
                    vendor_id=vid, line_id=None, doc_version_id=None,
                    issue_type="weight_estimated_rsc", severity="material",
                    title=f"RSC-estimated box weights: Vendor {v['vendor_code']} ({len(lns)} lines)",
                    description=f"Lines {sorted(lns)} lack RFx nominal weight; per-kg prices use derived RSC blank weight (±7% sensitivity range).",
                    inr_impact=spread_inr,
                    impact_basis="Sum of ±7% RSC weight sensitivity band × annual qty",
                    dedup_key=f"rsc_est:{vid}",
                )

            # 2. Vendor-level commercial header & qualification issues
            for v in vendors:
                vid = v["id"]
                v_spend = vendor_spend[vid]
                v_qty = vendor_qty[vid]

                cur.execute(
                    "SELECT * FROM extracted_header_terms WHERE rfx_id = %s AND vendor_id = %s AND is_active = TRUE",
                    (rfx_id, vid),
                )
                hts = list(cur.fetchall())
                profile = _parse_vendor_header_profile(hts, default_gst)

                if profile["freight_basis"] == "extra_unknown":
                    est_freight = v_qty * EST_DEFAULT_FREIGHT_INR_PC
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type="freight_unknown", severity="material",
                        title=f"Freight extra (no rate quoted): Vendor {v['vendor_code']}",
                        description=f"{v['name']} quoted freight extra with no fixed figure. Landed cost is unknown until buyer sets a freight assumption or vendor quotes freight.",
                        inr_impact=est_freight,
                        impact_basis=f"Illustrative ranking proxy: {int(v_qty):,} pcs × ₹{EST_DEFAULT_FREIGHT_INR_PC}/pc (not used in prices)",
                        dedup_key=f"freight_unknown:{vid}",
                    )

                if profile["tax_basis"] == "inclusive":
                    tax_amt = v_spend * (Decimal(str(profile["tax_rate_pct"] or 12)) / Decimal("100"))
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type="tax_inclusive_backed_out", severity="info",
                        title=f"GST inclusive backed out: Vendor {v['vendor_code']}",
                        description=f"Prices backed out from {profile['tax_rate_pct']}% GST-inclusive quotes to ex-GST INR/pc basis.",
                        inr_impact=tax_amt,
                        impact_basis=f"{profile['tax_rate_pct']}% GST component backed out",
                        dedup_key=f"tax_incl:{vid}",
                    )

                if profile["conditional_discount"]:
                    cd = profile["conditional_discount"]
                    pct = Decimal(str(cd["pct"]))
                    disc_val = v_spend * (pct / Decimal("100"))
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type="conditional_discount", severity="material",
                        title=f"Conditional {pct}% volume rebate: Vendor {v['vendor_code']}",
                        description=f"{cd['raw_value']} — Rebate is evaluated per award scenario and vanishes if split below threshold.",
                        inr_impact=disc_val,
                        impact_basis=f"{pct}% × Vendor {v['vendor_code']} base spend ₹{_q2(v_spend):,}",
                        dedup_key=f"cond_disc:{vid}",
                    )

                # FX exposure check if vendor quoted any USD or EUR rows
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM extracted_values WHERE rfx_id = %s AND vendor_id = %s AND UPPER(COALESCE(raw_currency,'')) = 'USD' AND is_active = TRUE AND deleted_at IS NULL",
                    (rfx_id, vid),
                )
                if int(cur.fetchone()["cnt"]) > 0:
                    fx_swing = v_spend * Decimal("0.02")
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type="currency_fx", severity="material",
                        title=f"USD FX exposure: Vendor {v['vendor_code']} (1 USD = ₹{fx_rate:.2f})",
                        description=f"Converted using locked editable reference rate (1 USD = ₹{fx_rate:.2f}). A ±2% FX move shifts total award by ±₹{_q2(fx_swing):,}.",
                        inr_impact=fx_swing,
                        impact_basis="2% FX sensitivity × vendor annual spend",
                        dedup_key=f"fx_exp:{vid}",
                    )
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM extracted_values WHERE rfx_id = %s AND vendor_id = %s AND UPPER(COALESCE(raw_currency,'')) = 'EUR' AND is_active = TRUE AND deleted_at IS NULL",
                    (rfx_id, vid),
                )
                if int(cur.fetchone()["cnt"]) > 0:
                    fx_swing = v_spend * Decimal("0.02")
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type="currency_fx", severity="material",
                        title=f"EUR FX exposure: Vendor {v['vendor_code']} (1 EUR = ₹{fx_eur_rate:.2f})",
                        description=f"Converted using locked editable reference rate (1 EUR = ₹{fx_eur_rate:.2f}). A ±2% FX move shifts total award by ±₹{_q2(fx_swing):,}.",
                        inr_impact=fx_swing,
                        impact_basis="2% FX sensitivity × vendor annual spend",
                        dedup_key=f"fx_exp_eur:{vid}",
                    )

                # Qualification failures & optional warnings
                q_reasons = v["qualification_reasons_jsonb"] or {}
                for fail_msg in q_reasons.get("failures", []):
                    itype = "expired_certificate" if "expired" in fail_msg.lower() else "missing_certificate" if "missing" in fail_msg.lower() or "proof" in fail_msg.lower() else "missing_questionnaire"
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type=itype, severity="blocker",
                        title=f"Mandatory qualification failure: Vendor {v['vendor_code']}",
                        description=fail_msg,
                        inr_impact=v_spend,
                        impact_basis="Full vendor addressable spend excluded if disqualified",
                        dedup_key=f"qual_fail:{vid}:{fail_msg[:48]}",
                    )
                for warn_msg in q_reasons.get("warnings", []):
                    itype = "expired_certificate" if "expired" in warn_msg.lower() else "missing_questionnaire"
                    upsert_issue(
                        vendor_id=vid, line_id=None, doc_version_id=None,
                        issue_type=itype, severity="info",
                        title=f"Optional compliance warning: Vendor {v['vendor_code']}",
                        description=warn_msg,
                        inr_impact=Decimal("0"),
                        impact_basis="Optional item — does not disqualify vendor",
                        dedup_key=f"qual_warn:{vid}:{warn_msg[:48]}",
                    )

    return {"synced_count": created_or_kept}


def list_issues(
    rfx_id: UUID,
    *,
    status_filter: str | None = None,
    severity_filter: str | None = None,
    vendor_code: str | None = None,
) -> dict[str, Any]:
    """Return issues ranked by INR impact descending plus aggregate KPIs."""
    clauses = ["i.rfx_id = %s"]
    params: list[Any] = [rfx_id]
    if status_filter:
        clauses.append("i.status = %s")
        params.append(status_filter)
    if severity_filter:
        clauses.append("i.severity = %s")
        params.append(severity_filter)
    if vendor_code:
        clauses.append("v.vendor_code = %s")
        params.append(vendor_code)
    where_sql = " AND ".join(clauses)

    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT i.*, v.vendor_code, v.name AS vendor_name, l.line_number, l.item_code, l.description AS line_description
                FROM issues i
                LEFT JOIN vendors v ON v.id = i.vendor_id
                LEFT JOIN rfx_line_items l ON l.id = i.rfx_line_item_id
                WHERE {where_sql}
                ORDER BY (i.status = 'open') DESC,
                         CASE i.severity WHEN 'blocker' THEN 1 WHEN 'material' THEN 2 ELSE 3 END,
                         i.inr_impact DESC NULLS LAST,
                         i.created_at DESC
                """,
                params,
            )
            rows = list(cur.fetchall())

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE status = 'open') AS open_total,
                    COUNT(*) FILTER (WHERE status = 'open' AND severity = 'blocker') AS open_blockers,
                    COUNT(*) FILTER (WHERE status = 'open' AND severity = 'material') AS open_material,
                    COALESCE(SUM(inr_impact) FILTER (WHERE status = 'open' AND severity IN ('blocker', 'material')), 0) AS inr_at_stake
                FROM issues WHERE rfx_id = %s
                """,
                (rfx_id,),
            )
            kpi = cur.fetchone()

    items = []
    for r in rows:
        items.append({
            "id": str(r["id"]),
            "vendor_id": str(r["vendor_id"]) if r["vendor_id"] else None,
            "vendor_code": r["vendor_code"],
            "vendor_name": r["vendor_name"],
            "line_id": str(r["rfx_line_item_id"]) if r["rfx_line_item_id"] else None,
            "line_number": r["line_number"],
            "item_code": r["item_code"],
            "line_description": r["line_description"],
            "issue_type": r["issue_type"],
            "severity": r["severity"],
            "title": r["title"],
            "description": r["description"],
            "inr_impact": str(r["inr_impact"]) if r["inr_impact"] is not None else None,
            "impact_basis": r["impact_basis"],
            "status": r["status"],
            "created_at": r["created_at"].isoformat(),
            "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
        })
    return {
        "kpis": {
            "open_total": int(kpi["open_total"]),
            "open_blockers": int(kpi["open_blockers"]),
            "open_material": int(kpi["open_material"]),
            "inr_at_stake": str(_q2(Decimal(str(kpi["inr_at_stake"])))),
        },
        "issues": items,
    }


def resolve_issue(
    *,
    rfx_id: UUID,
    issue_id: UUID,
    action_type: str,
    rationale: str,
    override_type: str | None = None,
    override_value: Decimal | None = None,
    override_text: str | None = None,
    send_stub_email: bool = False,
) -> dict[str, Any]:
    """Execute one of the 4 buyer resolution actions + dismiss, logging an immutable decision."""
    allowed = {"confirm", "correct", "set_assumption", "draft_clarification", "dismiss"}
    if action_type not in allowed:
        raise ValueError(f"Unsupported action_type {action_type!r}. Allowed: {sorted(allowed)}")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT i.*, r.rfx_number, v.name AS vendor_name, v.email AS vendor_email, v.vendor_code,
                       l.line_number, l.description AS line_description
                FROM issues i
                JOIN rfx r ON r.id = i.rfx_id AND r.deleted_at IS NULL
                LEFT JOIN vendors v ON v.id = i.vendor_id AND v.deleted_at IS NULL
                LEFT JOIN rfx_line_items l ON l.id = i.rfx_line_item_id AND l.deleted_at IS NULL
                WHERE i.id = %s AND i.rfx_id = %s AND i.deleted_at IS NULL
                """,
                (issue_id, rfx_id),
            )
            issue = cur.fetchone()
            if not issue:
                raise KeyError("Issue not found")

    prev_val = {"status": issue["status"], "title": issue["title"]}
    clarification_email_id: UUID | None = None
    draft_email_payload: dict[str, str] | None = None
    new_issue_status = {
        "confirm": "confirmed",
        "correct": "corrected",
        "set_assumption": "assumed",
        "draft_clarification": "clarification_sent",
        "dismiss": "dismissed",
    }[action_type]

    # Real OpenAI clarification email draft (stored in stubbed outbox!)
    if action_type == "draft_clarification":
        models = resolve_models()
        display_ref = f"RFx #{int(issue['rfx_number'])}"
        prompt = (
            f"RFx Reference: {display_ref}\n"
            f"Vendor: {issue['vendor_name'] or 'Vendor'} ({issue['vendor_email'] or ''})\n"
            f"Issue: {issue['title']}\n"
            f"Details: {issue['description']}\n"
            f"Buyer Note: {rationale}\n"
            f"Line: {('#' + str(issue['line_number']) + ' ' + str(issue['line_description'])) if issue['line_number'] else 'General / Commercial'}"
        )
        res = call_structured(
            model_id=models.copilot,
            system_prompt=CLARIFICATION_SYSTEM_PROMPT,
            user_text=prompt,
            response_model=ClarificationDraftPayload,
        )
        if res.status == "succeeded" and res.parsed is not None:
            subject = res.parsed.subject  # type: ignore[attr-defined]
            body = res.parsed.body_text  # type: ignore[attr-defined]
        else:
            subject = f"{display_ref} — Clarification Required: {issue['title']}"
            body = f"Dear {issue['vendor_name'] or 'Team'},\n\nRegarding {display_ref}, please clarify:\n{issue['description']}\n\n{rationale}\n\nRegards,\nProcurement Team"
        draft_email_payload = {"subject": subject, "body_text": body}
        if issue["vendor_id"]:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO emails (rfx_id, vendor_id, direction, email_type, subject, body_text, to_addr, status, is_stubbed, sent_at)
                        VALUES (%s, %s, 'outbound', 'clarification_request', %s, %s, %s, %s, TRUE, CASE WHEN %s THEN NOW() ELSE NULL END)
                        RETURNING id
                        """,
                        (rfx_id, issue["vendor_id"], subject, body, issue["vendor_email"] or "", "sent_stub" if send_stub_email else "draft", send_stub_email),
                    )
                    clarification_email_id = cur.fetchone()["id"]

    db_action = "confirm" if action_type == "dismiss" else action_type
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decisions (
                    rfx_id, issue_id, action_type, target_table, target_id,
                    previous_value_jsonb, new_value_jsonb, rationale, clarification_email_id
                )
                VALUES (%s, %s, %s, 'issues', %s, %s::jsonb, %s::jsonb, %s, %s)
                RETURNING id
                """,
                (
                    rfx_id, issue_id, db_action, str(issue_id),
                    json.dumps(prev_val),
                    json.dumps({
                        "status": new_issue_status,
                        "override_type": override_type,
                        "override_value": str(override_value) if override_value is not None else None,
                        "override_text": override_text,
                        "dismissed": action_type == "dismiss",
                    }),
                    rationale,
                    clarification_email_id,
                ),
            )
            decision_id: UUID = cur.fetchone()["id"]

            if action_type in ("correct", "set_assumption") and override_type:
                status_label = "buyer_confirmed" if action_type == "correct" else "assumed"
                cur.execute(
                    """
                    INSERT INTO buyer_overrides (
                        rfx_id, vendor_id, rfx_line_item_id, override_type,
                        override_value_dec, override_value_text, status_label, decision_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        rfx_id, issue["vendor_id"], issue["rfx_line_item_id"], override_type,
                        override_value, override_text, status_label, decision_id,
                    ),
                )

            cur.execute(
                "UPDATE issues SET status = %s, resolved_at = NOW() WHERE id = %s",
                (new_issue_status, issue_id),
            )

    # Trigger full deterministic recalculation after commercial correction/assumption
    recalc_summary = None
    if action_type in ("correct", "set_assumption"):
        recalc_summary = run_recalculation(rfx_id, trigger_reason=f"decision:{action_type}:{issue['issue_type']}")
        with get_conn() as conn:
            with conn.cursor() as cur:
                # Re-sync issue impacts without overwriting resolved status
                pass
        sync_issues_from_state(rfx_id)

    return {
        "decision_id": str(decision_id),
        "issue_status": new_issue_status,
        "clarification_email_id": str(clarification_email_id) if clarification_email_id else None,
        "draft_email": draft_email_payload,
        "recalc": recalc_summary,
    }


def get_currency_config(rfx_id: UUID) -> dict[str, Any]:
    """Return persisted USD & EUR converter configuration, previews, and change history."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, rfx_number, fx_rate_usd_inr, fx_rate_source, fx_rate_date, fx_usd_default_amount,
                       fx_rate_eur_inr, fx_eur_rate_source, fx_eur_rate_date, fx_eur_default_amount
                FROM rfx WHERE id = %s AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("RFx not found")
            cur.execute(
                """
                SELECT id, currency_code, previous_rate_inr, new_rate_inr, default_amount,
                       rate_source, effective_date, rationale, actor, created_at
                FROM currency_rate_history
                WHERE rfx_id = %s
                ORDER BY created_at DESC LIMIT 20
                """,
                (rfx_id,),
            )
            hist = [
                {
                    "id": str(h["id"]),
                    "currency_code": h["currency_code"],
                    "previous_rate_inr": str(h["previous_rate_inr"]) if h["previous_rate_inr"] is not None else None,
                    "new_rate_inr": str(h["new_rate_inr"]),
                    "default_amount": str(h["default_amount"]),
                    "rate_source": h["rate_source"],
                    "effective_date": h["effective_date"],
                    "rationale": h["rationale"],
                    "actor": h["actor"],
                    "created_at": h["created_at"].isoformat(),
                }
                for h in cur.fetchall()
            ]

    usd_rate = Decimal(str(r["fx_rate_usd_inr"]))
    usd_amt = Decimal(str(r["fx_usd_default_amount"]))
    eur_rate = Decimal(str(r["fx_rate_eur_inr"]))
    eur_amt = Decimal(str(r["fx_eur_default_amount"]))
    return {
        "rfx_id": str(r["id"]),
        "rfx_number": int(r["rfx_number"]),
        "display_ref": f"RFx #{int(r['rfx_number'])}",
        "usd": {
            "currency": "USD",
            "default_amount": str(usd_amt.normalize()),
            "rate_inr": str(usd_rate.normalize()),
            "converted_inr": str(_q2(usd_amt * usd_rate)),
            "rate_source": r["fx_rate_source"],
            "effective_date": r["fx_rate_date"],
        },
        "eur": {
            "currency": "EUR",
            "default_amount": str(eur_amt.normalize()),
            "rate_inr": str(eur_rate.normalize()),
            "converted_inr": str(_q2(eur_amt * eur_rate)),
            "rate_source": r["fx_eur_rate_source"],
            "effective_date": r["fx_eur_rate_date"],
        },
        "history": hist,
    }


def update_currency_config(
    rfx_id: UUID,
    *,
    usd_rate_inr: Decimal | None = None,
    usd_default_amount: Decimal | None = None,
    usd_rate_source: str | None = None,
    usd_effective_date: str | None = None,
    eur_rate_inr: Decimal | None = None,
    eur_default_amount: Decimal | None = None,
    eur_rate_source: str | None = None,
    eur_effective_date: str | None = None,
    rationale: str = "Updated currency conversion settings",
    actor: str = "buyer",
) -> dict[str, Any]:
    """Persist USD and/or EUR FX rates & default amounts atomically, audit, and recalculate."""
    clean_rationale = rationale.strip() or "Updated currency conversion settings"
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rfx_number, fx_rate_usd_inr, fx_rate_source, fx_rate_date, fx_usd_default_amount,
                       fx_rate_eur_inr, fx_eur_rate_source, fx_eur_rate_date, fx_eur_default_amount
                FROM rfx WHERE id = %s AND deleted_at IS NULL FOR UPDATE
                """,
                (rfx_id,),
            )
            old = cur.fetchone()
            if not old:
                raise KeyError("RFx not found")

            new_usd_rate = usd_rate_inr if usd_rate_inr is not None else Decimal(str(old["fx_rate_usd_inr"]))
            new_usd_amt = usd_default_amount if usd_default_amount is not None else Decimal(str(old["fx_usd_default_amount"]))
            new_usd_src = (usd_rate_source.strip() if usd_rate_source and usd_rate_source.strip() else old["fx_rate_source"])
            new_usd_date = (usd_effective_date.strip() if usd_effective_date and usd_effective_date.strip() else old["fx_rate_date"])

            new_eur_rate = eur_rate_inr if eur_rate_inr is not None else Decimal(str(old["fx_rate_eur_inr"]))
            new_eur_amt = eur_default_amount if eur_default_amount is not None else Decimal(str(old["fx_eur_default_amount"]))
            new_eur_src = (eur_rate_source.strip() if eur_rate_source and eur_rate_source.strip() else old["fx_eur_rate_source"])
            new_eur_date = (eur_effective_date.strip() if eur_effective_date and eur_effective_date.strip() else old["fx_eur_rate_date"])

            if new_usd_rate <= 0 or new_usd_amt <= 0 or new_eur_rate <= 0 or new_eur_amt <= 0:
                raise ValueError("Exchange rates and default amounts must be strictly greater than zero.")

            cur.execute(
                """
                UPDATE rfx
                SET fx_rate_usd_inr = %s, fx_rate_source = %s, fx_rate_date = %s, fx_usd_default_amount = %s,
                    fx_rate_eur_inr = %s, fx_eur_rate_source = %s, fx_eur_rate_date = %s, fx_eur_default_amount = %s,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (new_usd_rate, new_usd_src, new_usd_date, new_usd_amt, new_eur_rate, new_eur_src, new_eur_date, new_eur_amt, rfx_id),
            )
            cur.execute(
                """
                INSERT INTO decisions (rfx_id, action_type, target_table, target_id, previous_value_jsonb, new_value_jsonb, rationale, actor)
                VALUES (%s, 'override_fx', 'rfx', %s, %s::jsonb, %s::jsonb, %s, %s)
                RETURNING id
                """,
                (
                    rfx_id,
                    str(rfx_id),
                    json.dumps({
                        "usd_rate_inr": str(old["fx_rate_usd_inr"]),
                        "usd_default_amount": str(old["fx_usd_default_amount"]),
                        "eur_rate_inr": str(old["fx_rate_eur_inr"]),
                        "eur_default_amount": str(old["fx_eur_default_amount"]),
                    }),
                    json.dumps({
                        "usd_rate_inr": str(new_usd_rate),
                        "usd_default_amount": str(new_usd_amt),
                        "usd_rate_source": new_usd_src,
                        "usd_effective_date": new_usd_date,
                        "eur_rate_inr": str(new_eur_rate),
                        "eur_default_amount": str(new_eur_amt),
                        "eur_rate_source": new_eur_src,
                        "eur_effective_date": new_eur_date,
                    }),
                    clean_rationale,
                    actor,
                ),
            )
            dec_id = cur.fetchone()["id"]

            for code, prev_r, new_r, amt, src, dt in (
                ("USD", old["fx_rate_usd_inr"], new_usd_rate, new_usd_amt, new_usd_src, new_usd_date),
                ("EUR", old["fx_rate_eur_inr"], new_eur_rate, new_eur_amt, new_eur_src, new_eur_date),
            ):
                cur.execute(
                    """
                    INSERT INTO currency_rate_history (
                        rfx_id, currency_code, previous_rate_inr, new_rate_inr, default_amount,
                        rate_source, effective_date, rationale, decision_id, actor
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (rfx_id, code, prev_r, new_r, amt, src, dt, clean_rationale, dec_id, actor),
                )

            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, 'currency_updated', %s, %s, %s::jsonb)
                """,
                (
                    rfx_id, int(old["rfx_number"]), rfx_id, actor, clean_rationale,
                    json.dumps({
                        "usd_rate_inr": str(new_usd_rate),
                        "usd_default_amount": str(new_usd_amt),
                        "eur_rate_inr": str(new_eur_rate),
                        "eur_default_amount": str(new_eur_amt),
                    }),
                ),
            )

    recalc = run_recalculation(rfx_id, trigger_reason="currency_updated")
    sync_issues_from_state(rfx_id)
    cfg = get_currency_config(rfx_id)
    return {**cfg, "decision_id": str(dec_id), "recalc": recalc}


def update_fx_rate(rfx_id: UUID, new_fx_rate: Decimal, fx_source: str, fx_date: str, rationale: str) -> dict[str, Any]:
    """Update locked editable USD FX rate (backwards-compatible wrapper over update_currency_config)."""
    res = update_currency_config(
        rfx_id,
        usd_rate_inr=new_fx_rate,
        usd_rate_source=fx_source,
        usd_effective_date=fx_date,
        rationale=rationale,
    )
    return {
        "decision_id": res["decision_id"],
        "fx_rate_usd_inr": res["usd"]["rate_inr"],
        "recalc": res["recalc"],
        "currency": res,
    }


def list_decisions(rfx_id: UUID) -> list[dict[str, Any]]:
    """Return immutable buyer decision log newest-first."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.*, i.title AS issue_title
                FROM decisions d
                LEFT JOIN issues i ON i.id = d.issue_id
                WHERE d.rfx_id = %s
                ORDER BY d.created_at DESC
                """,
                (rfx_id,),
            )
            rows = list(cur.fetchall())
    return [
        {
            "id": str(r["id"]),
            "issue_id": str(r["issue_id"]) if r["issue_id"] else None,
            "issue_title": r["issue_title"],
            "action_type": r["action_type"],
            "target_table": r["target_table"],
            "previous_value": r["previous_value_jsonb"],
            "new_value": r["new_value_jsonb"],
            "rationale": r["rationale"],
            "actor": r["actor"],
            "clarification_email_id": str(r["clarification_email_id"]) if r["clarification_email_id"] else None,
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    ]
