"""Weighted Vendor Scorecard engine (Commercial + Technical + Historical).

Pure Decimal arithmetic — zero LLM math, zero hardcoded vendor names, zero fake zeros.
Evaluates every vendor linked to an RFx across three transparent 0–100 pillars:
1. Commercial (default 35%): 0.75 × line-by-line price index + 0.25 × basket coverage %.
2. Technical  (default 35%): mandatory questionnaire compliance (60 pts) + verified
   unexpired proof certificates (25 pts) + optional completeness (15 pts), renormalized
   when a denominator is 0.
3. Historical (default 30%): org-wide vendor feedback score (-2..+2 mapped linearly to 0..100).

When a pillar is genuinely missing (e.g., no scored org notes for a new vendor, no quotes yet,
or no questionnaire responses yet), its score stays None ('Insufficient Data' / 'missing') and
the composite score renormalizes across available pillars with is_provisional_score=True.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from backend.app.db.connection import get_conn
from backend.app.services.qualification import is_answer_compliant
from backend.app.services.vendor_profile_service import compute_vendor_history_rankings

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
HUNDRED = Decimal("100")
ZERO = Decimal("0")


def _q2(val: Decimal) -> Decimal:
    """Quantize a Decimal to 2 decimal places using ROUND_HALF_UP."""
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    """Quantize a Decimal to 4 decimal places using ROUND_HALF_UP."""
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


class ScorecardConfig(BaseModel):
    """Configurable weighted scorecard parameters persisted per RFx."""

    commercial_weight: Decimal = Field(default=Decimal("35"), ge=0, le=100)
    technical_weight: Decimal = Field(default=Decimal("35"), ge=0, le=100)
    historical_weight: Decimal = Field(default=Decimal("30"), ge=0, le=100)
    cost_basis: Literal["tco_if_known", "landed_if_known", "base"] = "tco_if_known"
    qualified_only: bool = True
    coverage_blend_weight: Decimal = Field(default=Decimal("25"), ge=0, le=50)

    @model_validator(mode="after")
    def _check_weights_sum(self) -> ScorecardConfig:
        total = _q2(self.commercial_weight + self.technical_weight + self.historical_weight)
        if abs(total - HUNDRED) > Decimal("0.05"):
            raise ValueError(
                f"Scorecard weights must sum to 100% (got {total}%)."
            )
        return self

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize configuration with stringified Decimals for exact JSON storage."""
        return {
            "commercial_weight": str(_q2(self.commercial_weight)),
            "technical_weight": str(_q2(self.technical_weight)),
            "historical_weight": str(_q2(self.historical_weight)),
            "cost_basis": self.cost_basis,
            "qualified_only": self.qualified_only,
            "coverage_blend_weight": str(_q2(self.coverage_blend_weight)),
        }


DEFAULT_SCORECARD_CONFIG = ScorecardConfig()

SCORECARD_PRESETS: list[dict[str, Any]] = [
    {
        "key": "balanced",
        "label": "Balanced",
        "commercial_weight": "35",
        "technical_weight": "35",
        "historical_weight": "30",
    },
    {
        "key": "cost_first",
        "label": "Cost-First",
        "commercial_weight": "60",
        "technical_weight": "25",
        "historical_weight": "15",
    },
    {
        "key": "quality_reliability",
        "label": "Quality & Reliability",
        "commercial_weight": "25",
        "technical_weight": "40",
        "historical_weight": "35",
    },
]


def _parse_config_dict(raw: Any) -> ScorecardConfig:
    """Safely parse persisted JSONB config dict into a validated ScorecardConfig."""
    if not raw or not isinstance(raw, dict):
        return DEFAULT_SCORECARD_CONFIG
    try:
        return ScorecardConfig(
            commercial_weight=Decimal(str(raw.get("commercial_weight", "35"))),
            technical_weight=Decimal(str(raw.get("technical_weight", "35"))),
            historical_weight=Decimal(str(raw.get("historical_weight", "30"))),
            cost_basis=raw.get("cost_basis", "tco_if_known"),
            qualified_only=bool(raw.get("qualified_only", True)),
            coverage_blend_weight=Decimal(str(raw.get("coverage_blend_weight", "25"))),
        )
    except Exception:
        return DEFAULT_SCORECARD_CONFIG


def _effective_unit_price(nr: dict[str, Any], cost_basis: str) -> tuple[Decimal | None, bool]:
    """Return effective comparable unit price per piece and whether freight was unknown."""
    if nr.get("base_unit_inr") is None or nr.get("status") in ("missing", "ambiguous"):
        return None, False
    base = Decimal(str(nr["base_unit_inr"]))
    freight_raw = nr.get("freight_per_piece_inr")
    freight = Decimal(str(freight_raw)) if freight_raw is not None else None
    freight_missing = freight is None
    if cost_basis == "base":
        return base, False
    if cost_basis == "landed_if_known":
        return base + (freight or ZERO), freight_missing
    # tco_if_known
    if nr.get("tco_unit_inr") is not None:
        return Decimal(str(nr["tco_unit_inr"])), freight_missing
    return base + (freight or ZERO), freight_missing


def compute_scorecard_from_data(
    *,
    rfx_number: int,
    config: ScorecardConfig,
    lines: list[dict[str, Any]],
    vendors: list[dict[str, Any]],
    cell_map: dict[tuple[UUID, UUID], dict[str, Any]],
    questions: list[dict[str, Any]],
    responses_by_vendor: dict[UUID, dict[UUID, dict[str, Any]]],
    certs_by_vendor: dict[UUID, dict[str, dict[str, Any]]],
    history_by_code: dict[str, dict[str, Any]],
    eval_date: date | None = None,
) -> dict[str, Any]:
    """Pure deterministic scorecard calculator (no DB I/O) — ideal for unit testing."""
    today = eval_date or date.today()
    total_lines = len(lines)
    cov_w = config.coverage_blend_weight / HUNDRED
    price_w = Decimal("1") - cov_w

    # 1. Precompute per-line best unit price across all cleanly priced vendors
    eff_prices: dict[tuple[UUID, UUID], tuple[Decimal, bool]] = {}
    best_per_line: dict[UUID, Decimal] = {}
    for line in lines:
        lid = line["id"]
        best_val: Decimal | None = None
        for v in vendors:
            vid = v["id"]
            nr = cell_map.get((lid, vid))
            if not nr:
                continue
            val, fr_miss = _effective_unit_price(nr, config.cost_basis)
            if val is None or val <= ZERO:
                continue
            eff_prices[(lid, vid)] = (val, fr_miss)
            if best_val is None or val < best_val:
                best_val = val
        if best_val is not None:
            best_per_line[lid] = best_val

    rows: list[dict[str, Any]] = []
    for v in vendors:
        vid = v["id"]
        vcode = str(v["vendor_code"])
        qual_status = str(v.get("qualification_status") or "pending_review")
        is_eligible = True if not config.qualified_only else (qual_status == "qualified")

        # --- Pillar 1: Commercial ---
        ratios: list[Decimal] = []
        unit_sum = ZERO
        total_spend = ZERO
        missing_count = 0
        ambiguous_count = 0
        freight_unknown_count = 0

        for line in lines:
            lid = line["id"]
            qty = Decimal(str(line.get("annual_qty") or "0"))
            nr = cell_map.get((lid, vid))
            if not nr or nr.get("status") == "missing" or nr.get("base_unit_inr") is None:
                missing_count += 1
                continue
            if nr.get("status") == "ambiguous":
                ambiguous_count += 1
                continue
            pair = eff_prices.get((lid, vid))
            if pair is None:
                missing_count += 1
                continue
            uval, fr_miss = pair
            if fr_miss:
                freight_unknown_count += 1
            best_i = best_per_line.get(lid)
            if best_i is not None and uval > ZERO:
                ratio = min(HUNDRED, (best_i / uval) * HUNDRED)
                ratios.append(ratio)
            unit_sum += uval
            total_spend += _q2(uval * qty)

        priced_clean = len(ratios)
        if priced_clean > 0 and total_lines > 0:
            price_index = _q2(sum(ratios, ZERO) / Decimal(priced_clean))
            coverage_pct = _q2((Decimal(priced_clean) / Decimal(total_lines)) * HUNDRED)
            comm_score = _q2((price_index * price_w) + (coverage_pct * cov_w))
            avg_unit = _q2(unit_sum / Decimal(priced_clean))
            comm_formula = (
                f"{_q2(price_w * HUNDRED)}% × price index ({price_index}) "
                f"+ {_q2(cov_w * HUNDRED)}% × coverage ({coverage_pct}%) = {comm_score}"
            )
            comm_status = "derived"
        else:
            price_index = None
            coverage_pct = ZERO if total_lines > 0 else None
            comm_score = None
            avg_unit = None
            comm_formula = "No cleanly priced lines available for comparison."
            comm_status = "missing"

        # --- Pillar 2: Technical ---
        v_resps = responses_by_vendor.get(vid, {})
        v_certs = certs_by_vendor.get(vid, {})
        has_any_tech_submission = bool(v_resps) or bool(v_certs)

        mandatory_total = 0
        mandatory_passed = 0
        optional_total = 0
        optional_passed = 0
        proof_total = 0
        proof_verified = 0
        tech_failures: list[str] = []
        tech_warnings: list[str] = []

        for q in questions:
            qid = q["id"]
            is_mand = bool(q.get("is_mandatory"))
            req_att = bool(q.get("requires_attachment"))
            cert_type = str(q.get("required_cert_type") or "").strip().upper()
            resp = v_resps.get(qid)
            q_label = f"Q{q.get('q_num')} ({q.get('category') or 'General'})"

            compliant = (
                False
                if resp is None
                else is_answer_compliant(
                    expected_answer_type=q.get("expected_answer_type"),
                    raw_answer=resp.get("raw_answer"),
                    normalized_answer=resp.get("normalized_answer"),
                    status=resp.get("status"),
                )
            )
            ans_norm = str((resp or {}).get("normalized_answer") or "").strip().lower()
            is_blank = resp is None or resp.get("status") == "missing" or ans_norm == "blank"

            proof_ok = True
            if req_att and cert_type:
                proof_total += 1
                cert = v_certs.get(cert_type)
                pstat = str((resp or {}).get("proof_status") or "").strip().lower()
                if pstat == "verified":
                    proof_verified += 1
                elif cert is not None:
                    exp_str = cert.get("cert_valid_until")
                    expired = False
                    if exp_str:
                        try:
                            expired = date.fromisoformat(str(exp_str)[:10]) < today
                        except ValueError:
                            expired = False
                    if expired:
                        proof_ok = False
                        (tech_failures if is_mand else tech_warnings).append(
                            f"{q_label}: {cert_type} certificate expired ({exp_str})"
                        )
                    else:
                        proof_verified += 1
                else:
                    proof_ok = False
                    if is_mand:
                        tech_failures.append(f"{q_label}: {cert_type} proof missing")
                    elif not is_blank:
                        tech_warnings.append(f"{q_label}: {cert_type} proof missing")

            if is_mand:
                mandatory_total += 1
                if compliant and (not req_att or not cert_type or proof_ok):
                    mandatory_passed += 1
                elif not compliant:
                    tech_failures.append(f"{q_label}: missing or non-compliant answer")
            else:
                optional_total += 1
                if compliant:
                    optional_passed += 1
                elif is_blank:
                    tech_warnings.append(f"Optional {q_label} unanswered")

        if has_any_tech_submission and questions:
            parts: list[tuple[Decimal, Decimal, str]] = []
            if mandatory_total > 0:
                m_pct = (Decimal(mandatory_passed) / Decimal(mandatory_total)) * HUNDRED
                parts.append((m_pct, Decimal("60"), f"mandatory {mandatory_passed}/{mandatory_total} ({_q2(m_pct)}%)"))
            if proof_total > 0:
                p_pct = (Decimal(proof_verified) / Decimal(proof_total)) * HUNDRED
                parts.append((p_pct, Decimal("25"), f"proofs {proof_verified}/{proof_total} ({_q2(p_pct)}%)"))
            if optional_total > 0:
                o_pct = (Decimal(optional_passed) / Decimal(optional_total)) * HUNDRED
                parts.append((o_pct, Decimal("15"), f"optional {optional_passed}/{optional_total} ({_q2(o_pct)}%)"))

            if parts:
                w_sum = sum((w for _, w, _ in parts), ZERO)
                tech_score = _q2(sum((s * w for s, w, _ in parts), ZERO) / w_sum)
                tech_formula = " + ".join(lbl for _, _, lbl in parts) + f" → {tech_score}"
                tech_status = "derived"
            else:
                tech_score = None
                tech_formula = "No scorable technical criteria configured."
                tech_status = "missing"
        else:
            tech_score = None
            tech_formula = "No questionnaire responses or certificates received yet."
            tech_status = "missing"

        # --- Pillar 3: Historical ---
        hist_row = history_by_code.get(vcode.upper())
        hist_raw_avg: Decimal | None = None
        if hist_row and hist_row.get("overall_avg_score") is not None:
            hist_raw_avg = Decimal(str(hist_row["overall_avg_score"]))
            hist_score = _q2(((hist_raw_avg + Decimal("2")) / Decimal("4")) * HUNDRED)
            hist_formula = (
                f"Org avg {hist_raw_avg:+.2f} on [-2, +2] mapped linearly: "
                f"({hist_raw_avg:+.2f} + 2) / 4 × 100 = {hist_score}"
            )
            hist_tier = str(hist_row.get("tier") or "Conditional")
            hist_status = "derived"
        else:
            hist_score = None
            hist_formula = "No scored org-wide feedback notes yet (excluded, never faked as 0)."
            hist_tier = "Insufficient Data"
            hist_status = "missing"

        # --- Composite Weighted Score (renormalized over non-missing pillars) ---
        pillar_entries: list[tuple[str, Decimal | None, Decimal]] = [
            ("commercial", comm_score, config.commercial_weight),
            ("technical", tech_score, config.technical_weight),
            ("historical", hist_score, config.historical_weight),
        ]
        avail = [(k, s, w) for k, s, w in pillar_entries if s is not None and w > ZERO]
        missing_pillars = [k for k, s, w in pillar_entries if s is None and w > ZERO]
        eff_weight_sum = sum((w for _, _, w in avail), ZERO)

        effective_weights: dict[str, str] = {}
        contributions: dict[str, str] = {}
        if avail and eff_weight_sum > ZERO:
            total_weighted = sum((s * w for _, s, w in avail), ZERO) / eff_weight_sum
            overall_score = _q2(total_weighted)
            formula_parts: list[str] = []
            for k, s, w in avail:
                ew = _q2((w / eff_weight_sum) * HUNDRED)
                contrib = _q2((s * w) / eff_weight_sum)
                effective_weights[k] = str(ew)
                contributions[k] = str(contrib)
                formula_parts.append(f"{ew}%×{k}({s})={contrib}")
            overall_formula = " + ".join(formula_parts) + f" = {overall_score}"
            is_provisional_score = len(missing_pillars) > 0
        else:
            overall_score = None
            overall_formula = "Insufficient data across all weighted pillars."
            is_provisional_score = True

        notes_summary = ""
        if missing_pillars:
            pretty = ", ".join(p.title() for p in missing_pillars)
            notes_summary = (
                f"Missing pillar(s): {pretty}. Weights renormalized across available pillars — "
                "verify references / open gaps before PO."
            )

        rows.append({
            "vendor_id": str(vid),
            "vendor_code": vcode,
            "vendor_name": str(v.get("name") or vcode),
            "city": str(v.get("city") or ""),
            "qualification_status": qual_status,
            "eligible_for_winner": is_eligible,
            "overall_score": str(overall_score) if overall_score is not None else None,
            "_sort_overall": overall_score,
            "is_provisional_score": is_provisional_score,
            "pillars_available": f"{len(avail)}/{len([1 for _, _, w in pillar_entries if w > ZERO])}",
            "missing_pillars": missing_pillars,
            "effective_weights": effective_weights,
            "contributions": contributions,
            "overall_formula": overall_formula,
            "scoring_note": notes_summary,
            "commercial": {
                "score": str(comm_score) if comm_score is not None else None,
                "status": comm_status,
                "price_index": str(price_index) if price_index is not None else None,
                "coverage_pct": str(coverage_pct) if coverage_pct is not None else None,
                "priced_clean_lines": priced_clean,
                "total_lines": total_lines,
                "missing_lines": missing_count,
                "ambiguous_lines": ambiguous_count,
                "freight_unknown_lines": freight_unknown_count,
                "avg_unit_inr": str(avg_unit) if avg_unit is not None else None,
                "total_quoted_spend_inr": str(_q2(total_spend)) if priced_clean > 0 else None,
                "formula": comm_formula,
            },
            "technical": {
                "score": str(tech_score) if tech_score is not None else None,
                "status": tech_status,
                "mandatory_passed": mandatory_passed,
                "mandatory_total": mandatory_total,
                "proofs_verified": proof_verified,
                "proofs_total": proof_total,
                "optional_passed": optional_passed,
                "optional_total": optional_total,
                "failures": tech_failures,
                "warnings": tech_warnings,
                "formula": tech_formula,
            },
            "historical": {
                "score": str(hist_score) if hist_score is not None else None,
                "status": hist_status,
                "org_avg_score": str(hist_raw_avg) if hist_raw_avg is not None else None,
                "tier": hist_tier,
                "trend": str(hist_row.get("trend") or "insufficient_data") if hist_row else "insufficient_data",
                "trend_delta": hist_row.get("trend_delta") if hist_row else None,
                "scored_notes": int(hist_row.get("scored_notes") or 0) if hist_row else 0,
                "total_notes": int(hist_row.get("total_notes") or 0) if hist_row else 0,
                "positive_count": int(hist_row.get("positive_count") or 0) if hist_row else 0,
                "mixed_count": int(hist_row.get("mixed_count") or 0) if hist_row else 0,
                "negative_count": int(hist_row.get("negative_count") or 0) if hist_row else 0,
                "top_strengths": (hist_row.get("top_strengths") or []) if hist_row else [],
                "top_watchouts": (hist_row.get("top_watchouts") or []) if hist_row else [],
                "formula": hist_formula,
            },
            "_sort_comm": comm_score,
            "_sort_avg_unit": avg_unit,
            "_sort_tech": tech_score,
            "_sort_hist": hist_score,
            "_sort_cov": coverage_pct or ZERO,
        })

    # Deterministic ranking: eligible first, scored first, highest overall_score desc
    rows.sort(
        key=lambda r: (
            0 if r["eligible_for_winner"] else 1,
            0 if r["_sort_overall"] is not None else 1,
            -(r["_sort_overall"] if r["_sort_overall"] is not None else ZERO),
            -(r["_sort_comm"] if r["_sort_comm"] is not None else ZERO),
            r["vendor_code"],
        )
    )
    for idx, r in enumerate(rows, start=1):
        r["rank"] = idx if r["_sort_overall"] is not None else None

    eligible_rows = [r for r in rows if r["eligible_for_winner"]]
    pool = eligible_rows if eligible_rows else rows

    # Leaders (strictly from real non-None values)
    cost_cands = [r for r in pool if r["_sort_avg_unit"] is not None]
    # Prefer vendors covering >= 50% of basket when selecting lowest-cost headline winner
    full_cost_cands = [r for r in cost_cands if r["_sort_cov"] >= Decimal("50")] or cost_cands
    lowest_cost = min(full_cost_cands, key=lambda r: (r["_sort_avg_unit"], -r["_sort_cov"], r["vendor_code"])) if full_cost_cands else None

    tech_cands = [r for r in pool if r["_sort_tech"] is not None]
    best_tech = (
        sorted(tech_cands, key=lambda r: (-r["_sort_tech"], -(r["_sort_overall"] if r["_sort_overall"] is not None else ZERO), r["vendor_code"]))[0]
        if tech_cands
        else None
    )

    hist_cands = [r for r in pool if r["_sort_hist"] is not None]
    best_hist = (
        sorted(hist_cands, key=lambda r: (-r["_sort_hist"], -(r["_sort_overall"] if r["_sort_overall"] is not None else ZERO), r["vendor_code"]))[0]
        if hist_cands
        else None
    )

    overall_cands = [r for r in eligible_rows if r["_sort_overall"] is not None]
    best_overall = overall_cands[0] if overall_cands else None

    def _leader_brief(row: dict[str, Any] | None, metric_key: str, metric_val: str | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "vendor_code": row["vendor_code"],
            "vendor_name": row["vendor_name"],
            "qualification_status": row["qualification_status"],
            "overall_score": row["overall_score"],
            "metric": metric_key,
            "metric_value": metric_val,
            "coverage_pct": row["commercial"]["coverage_pct"],
            "avg_unit_inr": row["commercial"]["avg_unit_inr"],
        }

    divergence_note: str | None = None
    if lowest_cost and best_overall and lowest_cost["vendor_code"] != best_overall["vendor_code"]:
        ov_best = Decimal(best_overall["overall_score"])
        ov_low = Decimal(lowest_cost["overall_score"]) if lowest_cost["overall_score"] is not None else ZERO
        gap = _q2(ov_best - ov_low)
        divergence_note = (
            f"Lowest unit cost is Vendor {lowest_cost['vendor_code']} "
            f"(₹{lowest_cost['commercial']['avg_unit_inr']}/unit avg), "
            f"but Best Overall under {config.commercial_weight}/{config.technical_weight}/{config.historical_weight} "
            f"weights is Vendor {best_overall['vendor_code']} (+{gap} pts) "
            "due to stronger technical compliance and/or historical reliability."
        )

    # Strip internal sort keys before returning
    for r in rows:
        for sk in ("_sort_overall", "_sort_comm", "_sort_avg_unit", "_sort_tech", "_sort_hist", "_sort_cov"):
            r.pop(sk, None)

    return {
        "rfx_number": rfx_number,
        "display_ref": f"RFx #{rfx_number}",
        "config": config.to_json_dict(),
        "presets": SCORECARD_PRESETS,
        "total_lines": total_lines,
        "vendors_evaluated": len(rows),
        "eligible_vendors_count": len(eligible_rows),
        "leaders": {
            "lowest_cost": _leader_brief(lowest_cost, "avg_unit_inr", lowest_cost["commercial"]["avg_unit_inr"] if lowest_cost else None),
            "best_technical": _leader_brief(best_tech, "technical_score", best_tech["technical"]["score"] if best_tech else None),
            "best_historical": _leader_brief(best_hist, "historical_score", best_hist["historical"]["score"] if best_hist else None),
            "best_overall": _leader_brief(best_overall, "overall_score", best_overall["overall_score"] if best_overall else None),
        },
        "divergence_note": divergence_note,
        "vendors": rows,
    }


def get_scorecard_config(rfx_id: UUID) -> ScorecardConfig:
    """Load persisted scorecard config for an active RFx, falling back to default 35/35/30."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT award_scorecard_config_jsonb FROM rfx WHERE id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError("Active RFx not found.")
            return _parse_config_dict(row.get("award_scorecard_config_jsonb"))


def compute_vendor_scorecard(
    rfx_id: UUID,
    *,
    override_config: ScorecardConfig | None = None,
) -> dict[str, Any]:
    """Load live PostgreSQL RFx data and compute the deterministic weighted vendor scorecard."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rfx_number, award_scorecard_config_jsonb FROM rfx WHERE id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("Active RFx not found.")
            rfx_num = int(rfx_row["rfx_number"])
            cfg = override_config or _parse_config_dict(rfx_row.get("award_scorecard_config_jsonb"))

            cur.execute(
                "SELECT id, line_number, item_code, annual_qty FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL ORDER BY line_number",
                (rfx_id,),
            )
            lines = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, v.city, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT rfx_line_item_id, vendor_id, base_unit_inr, freight_per_piece_inr, tco_unit_inr, status FROM normalized_values WHERE rfx_id = %s AND is_current = TRUE AND deleted_at IS NULL",
                (rfx_id,),
            )
            cell_map = {(r["rfx_line_item_id"], r["vendor_id"]): dict(r) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT id, q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type
                FROM questionnaire_questions
                WHERE rfx_id = %s AND deleted_at IS NULL
                ORDER BY q_num
                """,
                (rfx_id,),
            )
            questions = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT vendor_id, question_id, raw_answer, normalized_answer, proof_status, status
                FROM questionnaire_responses
                WHERE rfx_id = %s AND is_active = TRUE AND deleted_at IS NULL
                """,
                (rfx_id,),
            )
            responses_by_vendor: dict[UUID, dict[UUID, dict[str, Any]]] = {}
            for r in cur.fetchall():
                responses_by_vendor.setdefault(r["vendor_id"], {})[r["question_id"]] = dict(r)

            cur.execute(
                """
                SELECT d.vendor_id, d.cert_type, dv.cert_valid_until
                FROM documents d
                JOIN document_versions dv ON dv.document_id = d.id AND dv.version_num = d.current_version_num AND dv.deleted_at IS NULL
                WHERE d.rfx_id = %s AND d.vendor_id IS NOT NULL AND d.doc_kind IN ('certificate', 'test_report') AND d.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            certs_by_vendor: dict[UUID, dict[str, dict[str, Any]]] = {}
            for c in cur.fetchall():
                ctype = str(c.get("cert_type") or "").strip().upper()
                if ctype:
                    certs_by_vendor.setdefault(c["vendor_id"], {})[ctype] = dict(c)

    vendor_codes = [str(v["vendor_code"]) for v in vendors]
    hist_payload = compute_vendor_history_rankings(vendor_codes) if vendor_codes else {"vendors": []}
    history_by_code = {str(h["vendor_code"]).upper(): h for h in hist_payload.get("vendors", [])}

    return compute_scorecard_from_data(
        rfx_number=rfx_num,
        config=cfg,
        lines=lines,
        vendors=vendors,
        cell_map=cell_map,
        questions=questions,
        responses_by_vendor=responses_by_vendor,
        certs_by_vendor=certs_by_vendor,
        history_by_code=history_by_code,
    )


def update_scorecard_config(rfx_id: UUID, config: ScorecardConfig, actor: str = "buyer") -> dict[str, Any]:
    """Persist validated scorecard weights/options for an active RFx and log immutable audit event."""
    cfg_dict = config.to_json_dict()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rfx_number FROM rfx WHERE id = %s AND deleted_at IS NULL",
                (rfx_id,),
            )
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("Active RFx not found.")
            rfx_num = int(rfx_row["rfx_number"])
            cur.execute(
                "UPDATE rfx SET award_scorecard_config_jsonb = %s::jsonb, updated_at = NOW() WHERE id = %s",
                (json.dumps(cfg_dict), rfx_id),
            )
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, 'scorecard_config_updated', %s, 'Updated weighted award scorecard weights', %s::jsonb)
                """,
                (rfx_id, rfx_num, rfx_id, actor, json.dumps(cfg_dict)),
            )
    return compute_vendor_scorecard(rfx_id)
