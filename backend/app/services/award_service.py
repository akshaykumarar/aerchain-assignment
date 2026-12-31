"""Exact deterministic award scenario solver & Award Memo builder.

Uses exact subset enumeration (2^N - 1 subsets; for N=5 vendors = 31 subsets!) so every
conditional volume discount, freight basis, qualification gate, and vendor-count constraint
is evaluated transparently with pure Decimal math — zero opaque MILP solvers, zero LLMs.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.services.recalc_service import _parse_vendor_header_profile

Q2 = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ScenarioConstraints:
    """Parameterized constraints shared by Award Memo and NL Analyst."""

    name: str
    qualified_only: bool = True
    max_vendors: int | None = None
    excluded_vendors: tuple[str, ...] = ()
    apply_conditional_discounts: bool = True
    default_freight_assumption_inr_pc: Decimal | None = None  # applied ONLY to 'extra_unknown' if buyer chooses
    use_landed_if_known: bool = True
    required_coverage_pct: Decimal = Decimal("100")


def _evaluate_subset(
    *,
    subset_ids: tuple[UUID, ...],
    lines: list[dict[str, Any]],
    cell_map: dict[tuple[UUID, UUID], dict[str, Any]],
    vendor_by_id: dict[UUID, dict[str, Any]],
    profiles: dict[UUID, dict[str, Any]],
    ly_bench: dict[UUID, Decimal],
    fx_rate: Decimal,
    constraints: ScenarioConstraints,
    fx_eur_rate: Decimal = Decimal("93.50"),
) -> dict[str, Any]:
    """Allocate each line to cheapest eligible vendor in subset and re-evaluate conditional discounts."""
    allocations: list[dict[str, Any]] = []
    spend_by_vendor: dict[UUID, Decimal] = {vid: Decimal("0") for vid in subset_ids}
    uncovered_lines: list[int] = []
    assumptions_used: list[str] = []

    def effective_unit(nr: dict[str, Any], vid: UUID) -> tuple[Decimal | None, Decimal | None, bool]:
        if nr["base_unit_inr"] is None:
            return None, None, False
        base = Decimal(str(nr["base_unit_inr"]))
        freight = Decimal(str(nr["freight_per_piece_inr"])) if nr["freight_per_piece_inr"] is not None else None
        assumed_freight = False
        if constraints.use_landed_if_known:
            if freight is None and constraints.default_freight_assumption_inr_pc is not None:
                freight = constraints.default_freight_assumption_inr_pc
                assumed_freight = True
            return base + (freight or Decimal("0")), freight, assumed_freight
        return base, Decimal("0"), False

    # Pass 1: Allocate without conditional discount
    discount_active: set[UUID] = set()
    for _pass in range(2):  # fixed-point re-evaluation after conditional discounts trigger
        allocations = []
        spend_by_vendor = {vid: Decimal("0") for vid in subset_ids}
        uncovered_lines = []
        for line in lines:
            lid = line["id"]
            qty = Decimal(str(line["annual_qty"]))
            best: tuple[Decimal, UUID, dict[str, Any], Decimal | None, bool, bool] | None = None
            for vid in subset_ids:
                nr = cell_map.get((lid, vid))
                if not nr or nr["base_unit_inr"] is None or nr["status"] in ("missing", "ambiguous"):
                    continue
                unit, freight, assumed_fr = effective_unit(nr, vid)
                if unit is None:
                    continue
                disc_applied = False
                if constraints.apply_conditional_discounts and vid in discount_active:
                    cd = profiles[vid].get("conditional_discount")
                    if cd:
                        pct = Decimal(str(cd["pct"]))
                        # Discount applies on base ex-tax ex-freight price
                        base_only = Decimal(str(nr["base_unit_inr"]))
                        unit = unit - (base_only * pct / Decimal("100"))
                        disc_applied = True
                if best is None or unit < best[0]:
                    best = (unit, vid, nr, freight, assumed_fr, disc_applied)
            if best is None:
                uncovered_lines.append(int(line["line_number"]))
                allocations.append({
                    "line_id": lid,
                    "line_number": int(line["line_number"]),
                    "item_code": line["item_code"],
                    "description": line["description"],
                    "qty": qty,
                    "vendor_id": None,
                    "vendor_code": None,
                    "effective_unit_inr": None,
                    "freight_inr": None,
                    "discount_applied": None,
                    "line_total_inr": None,
                    "status": "missing",
                    "selection_reason": "No eligible priced quote in this scenario subset",
                })
                continue

            unit_eff, vid, nr, freight, assumed_fr, disc_applied = best
            line_total = _q2(unit_eff * qty)
            base_line_total = _q2(Decimal(str(nr["base_unit_inr"])) * qty)
            spend_by_vendor[vid] += base_line_total
            disc_meta = None
            if disc_applied:
                cd = profiles[vid]["conditional_discount"]
                disc_meta = {"pct": cd["pct"], "threshold": cd["threshold_amount"], "currency": cd["currency"]}
            allocations.append({
                "line_id": lid,
                "line_number": int(line["line_number"]),
                "item_code": line["item_code"],
                "description": line["description"],
                "qty": qty,
                "vendor_id": vid,
                "vendor_code": vendor_by_id[vid]["vendor_code"],
                "effective_unit_inr": _q2(unit_eff),
                "freight_inr": _q2(freight * qty) if freight is not None else None,
                "discount_applied": disc_meta,
                "line_total_inr": line_total,
                "status": "assumed" if assumed_fr else nr["status"],
                "selection_reason": f"Lowest eligible unit price ({vendor_by_id[vid]['vendor_code']})" + (" incl. conditional rebate" if disc_applied else ""),
            })

        # Check which conditional discounts actually trigger at current allocation
        new_active: set[UUID] = set()
        if constraints.apply_conditional_discounts:
            for vid in subset_ids:
                cd = profiles[vid].get("conditional_discount")
                if not cd or not cd.get("threshold_amount"):
                    continue
                thresh = Decimal(str(cd["threshold_amount"]))
                cur_code = str(cd.get("currency") or "INR").upper()
                if cur_code == "USD":
                    thresh_inr = thresh * fx_rate
                elif cur_code == "EUR":
                    thresh_inr = thresh * fx_eur_rate
                else:
                    thresh_inr = thresh
                if spend_by_vendor[vid] >= thresh_inr:
                    new_active.add(vid)
        if new_active == discount_active:
            break
        discount_active = new_active

    covered = len(lines) - len(uncovered_lines)
    total_cost = sum((a["line_total_inr"] for a in allocations if a["line_total_inr"] is not None), Decimal("0"))
    coverage_pct = (Decimal(covered) / Decimal(len(lines)) * Decimal("100")) if lines else Decimal("0")

    # Compute YoY savings STRICTLY on lines where BOTH last-year benchmark & allocated current exist
    yoy_ly_total = Decimal("0")
    yoy_cur_total = Decimal("0")
    yoy_lines_count = 0
    for a in allocations:
        ly = ly_bench.get(a["line_id"])
        if ly is not None and a["line_total_inr"] is not None:
            yoy_ly_total += _q2(ly * a["qty"])
            yoy_cur_total += a["line_total_inr"]
            yoy_lines_count += 1
    yoy_savings = _q2(yoy_ly_total - yoy_cur_total) if yoy_lines_count > 0 else None

    if constraints.default_freight_assumption_inr_pc is not None:
        assumptions_used.append(f"Assumed freight ₹{constraints.default_freight_assumption_inr_pc:.2f}/pc applied where vendor quoted 'freight extra' without a rate.")
    for vid in discount_active:
        cd = profiles[vid]["conditional_discount"]
        assumptions_used.append(f"Vendor {vendor_by_id[vid]['vendor_code']} conditional {cd['pct']}% rebate APPLIED (threshold {cd['currency']} {cd['threshold_amount']} met).")
    for vid in subset_ids:
        cd = profiles[vid].get("conditional_discount")
        if cd and vid not in discount_active and spend_by_vendor[vid] > 0:
            assumptions_used.append(f"Vendor {vendor_by_id[vid]['vendor_code']} conditional {cd['pct']}% rebate NOT applied (threshold {cd['currency']} {cd['threshold_amount']} NOT met in split).")

    vendor_split = {}
    for vid in subset_ids:
        v_lines = [a for a in allocations if a["vendor_id"] == vid]
        if v_lines:
            vendor_split[vendor_by_id[vid]["vendor_code"]] = {
                "name": vendor_by_id[vid]["name"],
                "lines_won": len(v_lines),
                "total_inr": str(_q2(sum((a["line_total_inr"] for a in v_lines if a["line_total_inr"] is not None), Decimal("0")))),
                "discount_triggered": vid in discount_active,
            }

    return {
        "subset_codes": [vendor_by_id[vid]["vendor_code"] for vid in subset_ids],
        "covered_lines": covered,
        "total_lines": len(lines),
        "coverage_pct": _q2(coverage_pct),
        "uncovered_lines": uncovered_lines,
        "total_cost_inr": _q2(total_cost),
        "yoy_savings_inr": yoy_savings,
        "yoy_ly_total_inr": _q2(yoy_ly_total) if yoy_lines_count > 0 else None,
        "yoy_lines_count": yoy_lines_count,
        "vendor_split": vendor_split,
        "discount_active_codes": [vendor_by_id[vid]["vendor_code"] for vid in discount_active],
        "assumptions_used": assumptions_used,
        "allocations": allocations,
    }


def run_award_scenario(rfx_id: UUID, constraints: ScenarioConstraints, *, persist: bool = True) -> dict[str, Any]:
    """Solve one award scenario deterministically by exact subset enumeration."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("RFx not found")
            fx_rate = Decimal(str(rfx["fx_rate_usd_inr"]))
            fx_eur_rate = Decimal(str(rfx.get("fx_rate_eur_inr") or "93.50"))
            default_gst = Decimal(str(rfx["gst_default_rate_pct"]))

            cur.execute("SELECT * FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE ORDER BY line_number", (rfx_id,))
            lines = list(cur.fetchall())

            cur.execute(
                """
                SELECT v.id, v.vendor_code, v.name, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id
                WHERE rv.rfx_id = %s ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            vendors = list(cur.fetchall())
            vendor_by_id = {v["id"]: dict(v) for v in vendors}

            cur.execute("SELECT * FROM normalized_values WHERE rfx_id = %s AND is_current = TRUE", (rfx_id,))
            cell_map = {(r["rfx_line_item_id"], r["vendor_id"]): dict(r) for r in cur.fetchall()}

            cur.execute("SELECT rfx_line_item_id, price_inr_per_piece FROM historical_prices WHERE rfx_id = %s AND vendor_id IS NULL", (rfx_id,))
            ly_bench = {r["rfx_line_item_id"]: Decimal(str(r["price_inr_per_piece"])) for r in cur.fetchall()}

            cur.execute("SELECT * FROM extracted_header_terms WHERE rfx_id = %s AND is_active = TRUE", (rfx_id,))
            ht_by_v: dict[UUID, list[dict[str, Any]]] = {}
            for ht in cur.fetchall():
                ht_by_v.setdefault(ht["vendor_id"], []).append(dict(ht))
            profiles = {v["id"]: _parse_vendor_header_profile(ht_by_v.get(v["id"], []), default_gst) for v in vendors}

            cur.execute(
                "SELECT id, severity, title FROM issues WHERE rfx_id = %s AND status = 'open' AND severity IN ('blocker', 'material') ORDER BY inr_impact DESC NULLS LAST",
                (rfx_id,),
            )
            open_material = list(cur.fetchall())

    excluded_set = {c.upper() for c in constraints.excluded_vendors}
    eligible_ids: list[UUID] = []
    exclusions: list[dict[str, str]] = []
    for v in vendors:
        vc = v["vendor_code"]
        if vc.upper() in excluded_set:
            exclusions.append({"vendor_code": vc, "name": v["name"], "reason": "Explicitly excluded by scenario constraint"})
        elif constraints.qualified_only and v["qualification_status"] != "qualified":
            fails = (v["qualification_reasons_jsonb"] or {}).get("failures", [])
            exclusions.append({"vendor_code": vc, "name": v["name"], "reason": "; ".join(fails) or "Disqualified on mandatory questionnaire"})
        else:
            eligible_ids.append(v["id"])

    constraints_dict = {
        "qualified_only": constraints.qualified_only,
        "max_vendors": constraints.max_vendors,
        "excluded_vendors": list(constraints.excluded_vendors),
        "apply_conditional_discounts": constraints.apply_conditional_discounts,
        "default_freight_assumption_inr_pc": str(constraints.default_freight_assumption_inr_pc) if constraints.default_freight_assumption_inr_pc is not None else None,
        "use_landed_if_known": constraints.use_landed_if_known,
    }

    if not eligible_ids:
        return {
            "scenario_id": None,
            "name": constraints.name,
            "feasible": False,
            "constraints": constraints_dict,
            "reason": "No eligible vendors match constraints.",
            "total_cost_inr": None,
            "covered_lines": 0,
            "total_lines": len(lines),
            "uncovered_lines": [int(l["line_number"]) for l in lines],
            "yoy_savings_inr": None,
            "yoy_ly_total_inr": None,
            "yoy_lines_count": 0,
            "vendor_split": {},
            "discount_active_codes": [],
            "exclusions": exclusions,
            "assumptions": [],
            "open_material_issues": [{"id": str(i["id"]), "severity": i["severity"], "title": i["title"]} for i in open_material[:12]],
            "allocations": [],
            "is_provisional": True,
            "provisional_reasons": [
                "No eligible vendors match constraints (check unanswered mandatory questionnaire items or exclusions)."
            ],
        }

    max_k = min(constraints.max_vendors or len(eligible_ids), len(eligible_ids))
    best_res: dict[str, Any] | None = None

    for k in range(1, max_k + 1):
        for subset in itertools.combinations(eligible_ids, k):
            cand = _evaluate_subset(
                subset_ids=subset,
                lines=lines,
                cell_map=cell_map,
                vendor_by_id=vendor_by_id,
                profiles=profiles,
                ly_bench=ly_bench,
                fx_rate=fx_rate,
                fx_eur_rate=fx_eur_rate,
                constraints=constraints,
            )
            if cand["coverage_pct"] < constraints.required_coverage_pct and best_res is not None:
                continue
            if best_res is None:
                best_res = cand
            else:
                # Prefer meeting coverage first, then lowest total cost
                b_meets = best_res["coverage_pct"] >= constraints.required_coverage_pct
                c_meets = cand["coverage_pct"] >= constraints.required_coverage_pct
                if c_meets and not b_meets:
                    best_res = cand
                elif c_meets == b_meets and (
                    cand["covered_lines"] > best_res["covered_lines"]
                    or (cand["covered_lines"] == best_res["covered_lines"] and cand["total_cost_inr"] < best_res["total_cost_inr"])
                ):
                    best_res = cand

    assert best_res is not None
    provisional_reasons: list[str] = []
    if open_material:
        provisional_reasons.append(f"{len(open_material)} blocker/material issue(s) remain open.")
    if best_res["uncovered_lines"]:
        provisional_reasons.append(f"{len(best_res['uncovered_lines'])} line(s) uncovered: {best_res['uncovered_lines']}.")
    if any(a["status"] == "assumed" for a in best_res["allocations"]):
        provisional_reasons.append("One or more allocated prices rely on explicit assumptions (not vendor-confirmed).")

    is_provisional = len(provisional_reasons) > 0
    constraints_dict = {
        "qualified_only": constraints.qualified_only,
        "max_vendors": constraints.max_vendors,
        "excluded_vendors": list(constraints.excluded_vendors),
        "apply_conditional_discounts": constraints.apply_conditional_discounts,
        "default_freight_assumption_inr_pc": str(constraints.default_freight_assumption_inr_pc) if constraints.default_freight_assumption_inr_pc is not None else None,
        "use_landed_if_known": constraints.use_landed_if_known,
    }

    scenario_id_str: str | None = None
    if persist:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO award_scenarios (
                        rfx_id, name, constraints_jsonb, total_cost_inr,
                        covered_lines_count, total_lines_count,
                        comparable_yoy_savings_inr, comparable_yoy_lines_count,
                        is_provisional, provisional_reasons_jsonb, exclusions_jsonb,
                        assumptions_jsonb, open_blocker_issue_ids_jsonb
                    )
                    VALUES (%s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
                    RETURNING id
                    """,
                    (
                        rfx_id, constraints.name, json.dumps(constraints_dict),
                        best_res["total_cost_inr"], best_res["covered_lines"], best_res["total_lines"],
                        best_res["yoy_savings_inr"], best_res["yoy_lines_count"],
                        is_provisional, json.dumps(provisional_reasons), json.dumps(exclusions),
                        json.dumps(best_res["assumptions_used"]),
                        json.dumps([str(i["id"]) for i in open_material]),
                    ),
                )
                sid: UUID = cur.fetchone()["id"]
                scenario_id_str = str(sid)
                for a in best_res["allocations"]:
                    cur.execute(
                        """
                        INSERT INTO award_allocations (
                            scenario_id, rfx_line_item_id, vendor_id, allocated_qty,
                            effective_unit_inr, freight_inr, discount_applied_jsonb,
                            line_total_inr, status, selection_reason
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                        """,
                        (
                            sid, a["line_id"], a["vendor_id"], a["qty"],
                            a["effective_unit_inr"], a["freight_inr"],
                            json.dumps(a["discount_applied"]) if a["discount_applied"] else None,
                            a["line_total_inr"], a["status"], a["selection_reason"],
                        ),
                    )

    return {
        "scenario_id": scenario_id_str,
        "name": constraints.name,
        "feasible": True,
        "constraints": constraints_dict,
        "total_cost_inr": str(best_res["total_cost_inr"]),
        "covered_lines": best_res["covered_lines"],
        "total_lines": best_res["total_lines"],
        "uncovered_lines": best_res["uncovered_lines"],
        "yoy_savings_inr": str(best_res["yoy_savings_inr"]) if best_res["yoy_savings_inr"] is not None else None,
        "yoy_ly_total_inr": str(best_res["yoy_ly_total_inr"]) if best_res["yoy_ly_total_inr"] is not None else None,
        "yoy_lines_count": best_res["yoy_lines_count"],
        "vendor_split": best_res["vendor_split"],
        "discount_active_codes": best_res["discount_active_codes"],
        "is_provisional": is_provisional,
        "provisional_reasons": provisional_reasons,
        "exclusions": exclusions,
        "assumptions": best_res["assumptions_used"],
        "open_material_issues": [{"id": str(i["id"]), "severity": i["severity"], "title": i["title"]} for i in open_material[:12]],
        "allocations": [
            {
                "line_number": a["line_number"],
                "item_code": a["item_code"],
                "description": a["description"],
                "qty": str(int(a["qty"])),
                "vendor_code": a["vendor_code"],
                "effective_unit_inr": str(a["effective_unit_inr"]) if a["effective_unit_inr"] is not None else None,
                "freight_inr": str(a["freight_inr"]) if a["freight_inr"] is not None else None,
                "discount_applied": a["discount_applied"],
                "line_total_inr": str(a["line_total_inr"]) if a["line_total_inr"] is not None else None,
                "status": a["status"],
                "selection_reason": a["selection_reason"],
            }
            for a in best_res["allocations"]
        ],
    }


def build_award_memo(rfx_id: UUID) -> dict[str, Any]:
    """Compute the 4 canonical comparison scenarios and full Award Memo payload."""
    scenarios = [
        run_award_scenario(rfx_id, ScenarioConstraints(name="Cheapest Split — Qualified Only", qualified_only=True), persist=False),
        run_award_scenario(rfx_id, ScenarioConstraints(name="Max 2 Vendors — Qualified Split", qualified_only=True, max_vendors=2), persist=False),
        run_award_scenario(rfx_id, ScenarioConstraints(name="Single Vendor — Best Qualified", qualified_only=True, max_vendors=1), persist=False),
        run_award_scenario(rfx_id, ScenarioConstraints(name="Cheapest Split — All Vendors (Unfiltered)", qualified_only=False), persist=False),
        run_award_scenario(rfx_id, ScenarioConstraints(name="Single Vendor — All Vendors (Checks Rebate)", qualified_only=False, max_vendors=1), persist=False),
    ]
    recommended = scenarios[0]  # Qualified-only cheapest split
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT rfx_number FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("RFx not found")
            rfx_num = int(rfx_row["rfx_number"])
            cur.execute(
                """
                SELECT v.vendor_code, v.name, rv.qualification_status, rv.qualification_reasons_jsonb
                FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL ORDER BY v.vendor_code
                """,
                (rfx_id,),
            )
            qual_table = [
                {
                    "vendor_code": r["vendor_code"],
                    "name": r["name"],
                    "qualification_status": r["qualification_status"],
                    "reasons": r["qualification_reasons_jsonb"] or {},
                }
                for r in cur.fetchall()
            ]

    return {
        "rfx_number": rfx_num,
        "display_ref": f"RFx #{rfx_num}",
        "recommended_scenario": recommended,
        "scenarios": scenarios,
        "qualification_gate": qual_table,
        "is_provisional": recommended["is_provisional"],
        "provisional_reasons": recommended["provisional_reasons"],
        "scorecard": _safe_scorecard(rfx_id),
        "final_award": get_final_award(rfx_id),
    }


def _safe_scorecard(rfx_id: UUID) -> dict[str, Any]:
    """Compute weighted vendor scorecard for Award Memo without breaking empty RFx events."""
    from backend.app.services.scorecard_service import compute_vendor_scorecard

    return compute_vendor_scorecard(rfx_id)


def get_final_award(rfx_id: UUID) -> dict[str, Any] | None:
    """Return the persisted final award record and vendor split for an RFx, if awarded."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.status, r.rfx_number, r.awarded_scenario_id, r.awarded_at, r.awarded_by, r.award_note,
                       s.name AS scenario_name, s.total_cost_inr, s.covered_lines_count, s.total_lines_count,
                       s.is_provisional, s.provisional_reasons_jsonb, s.constraints_jsonb
                FROM rfx r
                LEFT JOIN award_scenarios s ON s.id = r.awarded_scenario_id AND s.deleted_at IS NULL
                WHERE r.id = %s AND r.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            row = cur.fetchone()
            if not row or not row.get("awarded_scenario_id"):
                return None

            sid: UUID = row["awarded_scenario_id"]
            cur.execute(
                """
                SELECT v.vendor_code, v.name AS vendor_name,
                       COUNT(*) AS lines_won,
                       SUM(aa.line_total_inr) AS total_inr
                FROM award_allocations aa
                JOIN vendors v ON v.id = aa.vendor_id
                WHERE aa.scenario_id = %s AND aa.vendor_id IS NOT NULL AND aa.deleted_at IS NULL
                GROUP BY v.vendor_code, v.name
                ORDER BY v.vendor_code
                """,
                (sid,),
            )
            vendor_split: dict[str, dict[str, Any]] = {}
            for vs in cur.fetchall():
                vendor_split[vs["vendor_code"]] = {
                    "name": vs["vendor_name"],
                    "lines_won": int(vs["lines_won"]),
                    "total_inr": str(_q2(Decimal(str(vs["total_inr"] or "0")))),
                }

            cur.execute(
                """
                SELECT id FROM decisions
                WHERE rfx_id = %s AND action_type = 'approve_award' AND target_id = %s
                ORDER BY created_at DESC LIMIT 1
                """,
                (rfx_id, str(sid)),
            )
            dec_row = cur.fetchone()

    return {
        "scenario_id": str(sid),
        "scenario_name": row["scenario_name"] or "Final Award",
        "total_cost_inr": str(_q2(Decimal(str(row["total_cost_inr"] or "0")))),
        "covered_lines": int(row["covered_lines_count"] or 0),
        "total_lines": int(row["total_lines_count"] or 0),
        "is_provisional": bool(row["is_provisional"]),
        "provisional_reasons": row["provisional_reasons_jsonb"] or [],
        "constraints": row["constraints_jsonb"] or {},
        "vendor_split": vendor_split,
        "awarded_at": row["awarded_at"].isoformat() if row["awarded_at"] else None,
        "awarded_by": row["awarded_by"] or "buyer",
        "award_note": row["award_note"] or "",
        "decision_id": str(dec_row["id"]) if dec_row else None,
        "status": row["status"],
    }


def finalize_award(
    rfx_id: UUID,
    constraints: ScenarioConstraints,
    *,
    rationale: str,
    approved_by: str = "buyer",
    acknowledge_provisional: bool = False,
) -> dict[str, Any]:
    """Persist a final award scenario, mark RFx as 'awarded', and log immutable audit trail."""
    clean_rationale = (rationale or "").strip()
    if len(clean_rationale) < 5:
        raise ValueError("Please provide an award approval rationale (at least 5 characters).")
    approver = (approved_by or "buyer").strip()[:120] or "buyer"

    solved = run_award_scenario(rfx_id, constraints, persist=True)
    if not solved.get("feasible") or not solved.get("scenario_id") or int(solved.get("covered_lines") or 0) == 0:
        raise ValueError("Cannot finalize an infeasible award scenario with zero covered lines.")
    if solved.get("is_provisional") and not acknowledge_provisional:
        raise ValueError(
            "This scenario has open provisional conditions. Check acknowledgement before finalizing."
        )

    scenario_uuid = UUID(str(solved["scenario_id"]))
    scorecard_snapshot = _safe_scorecard(rfx_id)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, rfx_number, awarded_scenario_id FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx_row = cur.fetchone()
            if not rfx_row:
                raise KeyError("Active RFx not found.")
            prev_status = rfx_row["status"]
            prev_sid = str(rfx_row["awarded_scenario_id"]) if rfx_row["awarded_scenario_id"] else None
            rfx_num = int(rfx_row["rfx_number"])

            cur.execute(
                "UPDATE award_scenarios SET scorecard_jsonb = %s::jsonb WHERE id = %s",
                (json.dumps(scorecard_snapshot), scenario_uuid),
            )

            cur.execute(
                """
                UPDATE rfx
                SET status = 'awarded',
                    awarded_scenario_id = %s,
                    awarded_at = NOW(),
                    awarded_by = %s,
                    award_note = %s,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (scenario_uuid, approver, clean_rationale, rfx_id),
            )

            new_val = {
                "status": "awarded",
                "awarded_scenario_id": str(scenario_uuid),
                "scenario_name": solved["name"],
                "total_cost_inr": solved["total_cost_inr"],
                "covered_lines": solved["covered_lines"],
                "total_lines": solved["total_lines"],
                "vendor_split": solved["vendor_split"],
                "is_provisional": solved["is_provisional"],
            }
            cur.execute(
                """
                INSERT INTO decisions (
                    rfx_id, action_type, target_table, target_id,
                    previous_value_jsonb, new_value_jsonb, rationale, actor
                )
                VALUES (%s, 'approve_award', 'award_scenarios', %s, %s::jsonb, %s::jsonb, %s, %s)
                RETURNING id
                """,
                (
                    rfx_id,
                    str(scenario_uuid),
                    json.dumps({"status": prev_status, "awarded_scenario_id": prev_sid}),
                    json.dumps(new_val),
                    clean_rationale,
                    approver,
                ),
            )
            dec_id = cur.fetchone()["id"]

            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, 'award_finalized', %s, %s, %s::jsonb)
                """,
                (
                    rfx_id,
                    rfx_num,
                    scenario_uuid,
                    approver,
                    clean_rationale,
                    json.dumps({"scenario_name": solved["name"], "total_cost_inr": solved["total_cost_inr"], "decision_id": str(dec_id)}),
                ),
            )

    return get_final_award(rfx_id) or {}
