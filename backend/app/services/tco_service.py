"""Total Landed & Risk-Adjusted Cost (TCO) Engine + Ranking-Stability Flip Thresholds.

Pure Decimal math — zero LLM arithmetic.
Models what an experienced procurement manager actually compares beyond sticker price:
1. Shipping / Freight (stated, assumed, or flagged missing)
2. Location & Cross-Border Tolls / Interstate Entry Taxes / Import Duties
3. Credit / Payment Terms Working Capital Cost (explicit buyer cost_of_capital_pct_annual; 0% = disabled)
4. Lead Time / Turnaround Delay Cost (explicit buyer target_lead_time_days + delay_cost_pct_per_day; 0% = disabled)
5. Ranking-Stability Flip Thresholds: exact ₹/pc delta where #2 vendor overtakes #1!
"""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
DAYS_IN_YEAR = Decimal("365")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def classify_cross_border(
    origin_state: str | None,
    origin_country: str | None,
    buyer_state: str | None,
    buyer_country: str | None,
) -> str:
    """Deterministically classify same_state | interstate | international | unknown."""
    oc = (origin_country or "").strip().upper()
    bc = (buyer_country or "").strip().upper()
    if oc and bc and oc != bc:
        return "international"
    os_norm = (origin_state or "").strip().lower()
    bs_norm = (buyer_state or "").strip().lower()
    if not os_norm or not bs_norm:
        if oc and bc and oc == bc:
            return "unknown"
        return "unknown"
    return "same_state" if os_norm == bs_norm else "interstate"


def compute_tco_components(
    *,
    base_unit_inr: Decimal,
    freight_per_piece_inr: Decimal | None,
    annual_qty: Decimal,
    toll_duty_pct: Decimal | None,
    toll_duty_fixed_inr: Decimal | None,
    vendor_credit_days: int | None,
    credit_benchmark_days: int,
    cost_of_capital_pct_annual: Decimal,
    vendor_lead_time_days: int | None,
    target_lead_time_days: int | None,
    delay_cost_pct_per_day: Decimal,
) -> dict[str, Any]:
    """Compute exact Decimal TCO breakdown per piece and explanatory formula steps."""
    base_plus_freight = base_unit_inr + (freight_per_piece_inr or Decimal("0"))
    notes: list[str] = []

    # 1. Tolls / interstate entry tax / import customs duty
    toll_duty_pc: Decimal | None = None
    if toll_duty_pct is not None or toll_duty_fixed_inr is not None:
        pct_part = base_unit_inr * (toll_duty_pct or Decimal("0")) / Decimal("100")
        fixed_part = (toll_duty_fixed_inr / annual_qty) if (toll_duty_fixed_inr is not None and annual_qty > 0) else Decimal("0")
        toll_duty_pc = _q4(pct_part + fixed_part)
        notes.append(f"Tolls/duty: {toll_duty_pct or 0}% + ₹{toll_duty_fixed_inr or 0}/yr → ₹{toll_duty_pc}/pc")

    # 2. Credit / Working Capital cost (positive = costs buyer more; negative = buyer saves via longer credit)
    credit_cost_pc: Decimal | None = None
    if cost_of_capital_pct_annual > Decimal("0") and vendor_credit_days is not None:
        day_diff = Decimal(int(credit_benchmark_days) - int(vendor_credit_days))
        credit_cost_pc = _q4(base_plus_freight * (cost_of_capital_pct_annual / Decimal("100")) * (day_diff / DAYS_IN_YEAR))
        notes.append(
            f"Credit ({vendor_credit_days}d vs {credit_benchmark_days}d @ {cost_of_capital_pct_annual}% p.a.) → ₹{credit_cost_pc}/pc"
        )

    # 3. Lead time / turnaround delay cost (only applies beyond buyer's target lead time)
    lead_cost_pc: Decimal | None = None
    if delay_cost_pct_per_day > Decimal("0") and target_lead_time_days is not None and vendor_lead_time_days is not None:
        late_days = max(0, int(vendor_lead_time_days) - int(target_lead_time_days))
        lead_cost_pc = _q4(base_plus_freight * (delay_cost_pct_per_day / Decimal("100")) * Decimal(late_days))
        if late_days > 0:
            notes.append(
                f"Lead time ({vendor_lead_time_days}d vs {target_lead_time_days}d target, +{late_days}d @ {delay_cost_pct_per_day}%/d) → ₹{lead_cost_pc}/pc"
            )

    tco_unit = _q4(
        base_plus_freight
        + (toll_duty_pc or Decimal("0"))
        + (credit_cost_pc or Decimal("0"))
        + (lead_cost_pc or Decimal("0"))
    )
    return {
        "toll_duty_per_piece_inr": toll_duty_pc,
        "credit_cost_per_piece_inr": credit_cost_pc,
        "lead_time_cost_per_piece_inr": lead_cost_pc,
        "tco_unit_inr": tco_unit,
        "notes": notes,
    }


def update_rfx_tco_config(rfx_id: UUID, patch: dict[str, Any], actor: str = "buyer") -> dict[str, Any]:
    """Update buyer location & explicit TCO assumptions, then recompute TCO values for the RFx."""
    updates: dict[str, Any] = {}
    if "buyer_state" in patch and patch["buyer_state"] is not None:
        updates["buyer_state"] = str(patch["buyer_state"]).strip()
    if "buyer_country" in patch and patch["buyer_country"] is not None:
        updates["buyer_country"] = str(patch["buyer_country"]).strip().upper() or "IN"
    if "cost_of_capital_pct_annual" in patch and patch["cost_of_capital_pct_annual"] is not None:
        val = Decimal(str(patch["cost_of_capital_pct_annual"]))
        if val < 0 or val > 100:
            raise ValueError("cost_of_capital_pct_annual must be between 0 and 100.")
        updates["cost_of_capital_pct_annual"] = val
    if "delay_cost_pct_per_day" in patch and patch["delay_cost_pct_per_day"] is not None:
        val = Decimal(str(patch["delay_cost_pct_per_day"]))
        if val < 0 or val > 10:
            raise ValueError("delay_cost_pct_per_day must be between 0 and 10.")
        updates["delay_cost_pct_per_day"] = val
    if "credit_benchmark_days" in patch and patch["credit_benchmark_days"] is not None:
        iv = int(patch["credit_benchmark_days"])
        if iv < 0 or iv > 365:
            raise ValueError("credit_benchmark_days must be between 0 and 365.")
        updates["credit_benchmark_days"] = iv
    if "target_lead_time_days" in patch:
        raw_t = patch["target_lead_time_days"]
        updates["target_lead_time_days"] = None if raw_t in (None, "") else max(0, int(raw_t))

    if updates:
        set_sql = ", ".join(f"{k} = %s" for k in updates)
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE rfx SET {set_sql}, updated_at = NOW() WHERE id = %s AND deleted_at IS NULL",
                    [*updates.values(), rfx_id],
                )
                cur.execute(
                    """
                    INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                    VALUES (%s, 'rfx', %s, 'tco_config_updated', %s, 'Updated TCO assumptions', %s::jsonb)
                    """,
                    (rfx_id, rfx_id, actor, json.dumps({k: str(v) for k, v in updates.items()})),
                )
    return recompute_rfx_tco(rfx_id)


def update_rfx_vendor_logistics(rfx_id: UUID, vendor_id: UUID, patch: dict[str, Any]) -> dict[str, Any]:
    """Update per-RFx vendor origin, lead time, credit days, shipping responsibility, and tolls/duties."""
    updates: dict[str, Any] = {}
    for sk in ("origin_city", "origin_state", "origin_country", "shipping_responsibility"):
        if sk in patch and patch[sk] is not None:
            sv = str(patch[sk]).strip()
            updates[sk] = sv.upper() if sk == "origin_country" else sv
    if "quoted_lead_time_days" in patch:
        raw = patch["quoted_lead_time_days"]
        updates["quoted_lead_time_days"] = None if raw in (None, "") else max(0, int(raw))
        updates["lead_time_status"] = "buyer_confirmed" if raw not in (None, "") else "missing"
    if "quoted_credit_days" in patch:
        raw = patch["quoted_credit_days"]
        updates["quoted_credit_days"] = None if raw in (None, "") else max(0, int(raw))
        updates["credit_status"] = "buyer_confirmed" if raw not in (None, "") else "missing"
    if "toll_duty_pct" in patch:
        raw = patch["toll_duty_pct"]
        updates["toll_duty_pct"] = None if raw in (None, "") else Decimal(str(raw))
        updates["toll_duty_status"] = "buyer_confirmed" if raw not in (None, "") else "missing"
    if "toll_duty_fixed_inr" in patch:
        raw = patch["toll_duty_fixed_inr"]
        updates["toll_duty_fixed_inr"] = None if raw in (None, "") else Decimal(str(raw))
        if raw not in (None, ""):
            updates["toll_duty_status"] = "buyer_confirmed"

    if updates:
        set_sql = ", ".join(f"{k} = %s" for k in updates)
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE rfx_vendors SET {set_sql}, updated_at = NOW() WHERE rfx_id = %s AND vendor_id = %s AND deleted_at IS NULL",
                    [*updates.values(), rfx_id, vendor_id],
                )
    return recompute_rfx_tco(rfx_id)


def recompute_rfx_tco(rfx_id: UUID) -> dict[str, Any]:
    """Recompute and persist TCO fields on rfx_vendors and current normalized_values (Decimal only)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found.")

            buyer_state = rfx.get("buyer_state") or ""
            buyer_country = rfx.get("buyer_country") or "IN"
            cost_of_cap = Decimal(str(rfx.get("cost_of_capital_pct_annual") or "0"))
            delay_pct = Decimal(str(rfx.get("delay_cost_pct_per_day") or "0"))
            credit_bench = int(rfx.get("credit_benchmark_days") if rfx.get("credit_benchmark_days") is not None else 30)
            target_lead = int(rfx["target_lead_time_days"]) if rfx.get("target_lead_time_days") is not None else None

            cur.execute(
                """
                SELECT rv.*, v.vendor_code, v.name AS vendor_name,
                       v.origin_city AS v_city, v.origin_state AS v_state, v.origin_country AS v_country,
                       v.typical_lead_time_days, v.typical_credit_days,
                       v.typical_toll_duty_pct, v.typical_toll_duty_fixed_inr,
                       v.shipping_responsibility AS v_ship_resp
                FROM rfx_vendors rv
                JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
                WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            rv_rows = list(cur.fetchall())

            vendor_params: dict[UUID, dict[str, Any]] = {}
            for rv in rv_rows:
                origin_state = rv.get("origin_state") or rv.get("v_state") or ""
                origin_country = rv.get("origin_country") or rv.get("v_country") or ""
                cb_kind = classify_cross_border(origin_state, origin_country, buyer_state, buyer_country)

                # Explicit RFx value wins; org vendor profile is surfaced transparently as 'assumed' prior
                lead_days = rv["quoted_lead_time_days"]
                lead_status = rv.get("lead_time_status") or "missing"
                if lead_days is None and rv.get("typical_lead_time_days") is not None:
                    lead_days = rv["typical_lead_time_days"]
                    lead_status = "assumed"

                credit_days = rv["quoted_credit_days"]
                credit_status = rv.get("credit_status") or "missing"
                if credit_days is None and rv.get("typical_credit_days") is not None:
                    credit_days = rv["typical_credit_days"]
                    credit_status = "assumed"

                toll_pct = Decimal(str(rv["toll_duty_pct"])) if rv.get("toll_duty_pct") is not None else (
                    Decimal(str(rv["typical_toll_duty_pct"])) if rv.get("typical_toll_duty_pct") is not None else None
                )
                toll_fixed = Decimal(str(rv["toll_duty_fixed_inr"])) if rv.get("toll_duty_fixed_inr") is not None else (
                    Decimal(str(rv["typical_toll_duty_fixed_inr"])) if rv.get("typical_toll_duty_fixed_inr") is not None else None
                )
                toll_status = rv.get("toll_duty_status") or "missing"
                if toll_status == "missing" and (toll_pct is not None or toll_fixed is not None):
                    toll_status = "assumed"

                cur.execute(
                    "UPDATE rfx_vendors SET cross_border_kind = %s WHERE id = %s",
                    (cb_kind, rv["id"]),
                )
                vendor_params[rv["vendor_id"]] = {
                    "vendor_code": rv["vendor_code"],
                    "vendor_name": rv["vendor_name"],
                    "origin_city": rv.get("origin_city") or rv.get("v_city") or "",
                    "origin_state": origin_state,
                    "origin_country": origin_country,
                    "cross_border_kind": cb_kind,
                    "shipping_responsibility": rv.get("shipping_responsibility") if rv.get("shipping_responsibility") != "unknown" else (rv.get("v_ship_resp") or "unknown"),
                    "lead_days": lead_days,
                    "lead_status": lead_status,
                    "credit_days": credit_days,
                    "credit_status": credit_status,
                    "toll_pct": toll_pct,
                    "toll_fixed": toll_fixed,
                    "toll_status": toll_status,
                }

            cur.execute(
                """
                SELECT nv.id, nv.vendor_id, nv.base_unit_inr, nv.freight_per_piece_inr, l.annual_qty
                FROM normalized_values nv
                JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id AND l.deleted_at IS NULL
                WHERE nv.rfx_id = %s AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                """,
                (rfx_id,),
            )
            norm_rows = list(cur.fetchall())
            updated_cells = 0
            for nr in norm_rows:
                if nr["base_unit_inr"] is None:
                    continue
                vp = vendor_params.get(nr["vendor_id"])
                if not vp:
                    continue
                res = compute_tco_components(
                    base_unit_inr=Decimal(str(nr["base_unit_inr"])),
                    freight_per_piece_inr=Decimal(str(nr["freight_per_piece_inr"])) if nr["freight_per_piece_inr"] is not None else None,
                    annual_qty=Decimal(str(nr["annual_qty"])),
                    toll_duty_pct=vp["toll_pct"],
                    toll_duty_fixed_inr=vp["toll_fixed"],
                    vendor_credit_days=vp["credit_days"],
                    credit_benchmark_days=credit_bench,
                    cost_of_capital_pct_annual=cost_of_cap,
                    vendor_lead_time_days=vp["lead_days"],
                    target_lead_time_days=target_lead,
                    delay_cost_pct_per_day=delay_pct,
                )
                cur.execute(
                    """
                    UPDATE normalized_values
                    SET toll_duty_per_piece_inr = %s,
                        credit_cost_per_piece_inr = %s,
                        lead_time_cost_per_piece_inr = %s,
                        tco_unit_inr = %s
                    WHERE id = %s
                    """,
                    (
                        res["toll_duty_per_piece_inr"],
                        res["credit_cost_per_piece_inr"],
                        res["lead_time_cost_per_piece_inr"],
                        res["tco_unit_inr"],
                        nr["id"],
                    ),
                )
                updated_cells += 1

    return get_rfx_tco_summary(rfx_id) | {"updated_cells": updated_cells}


def get_rfx_tco_summary(rfx_id: UUID) -> dict[str, Any]:
    """Return RFx TCO configuration, vendor logistics breakdown, and ranking-stability flip thresholds."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found.")
            cur.execute(
                """
                SELECT * FROM v_vendor_tco_summary
                WHERE rfx_id = %s
                ORDER BY vendor_code ASC
                """,
                (rfx_id,),
            )
            vendors = []
            for r in cur.fetchall():
                d = dict(r)
                vendors.append({
                    k: (str(_q2(v)) if isinstance(v, Decimal) else (str(v) if isinstance(v, UUID) else v))
                    for k, v in d.items()
                })

    flips = compute_ranking_flip_thresholds(rfx_id)
    return {
        "config": {
            "buyer_state": rfx.get("buyer_state") or "",
            "buyer_country": rfx.get("buyer_country") or "IN",
            "cost_of_capital_pct_annual": str(rfx.get("cost_of_capital_pct_annual") or "0"),
            "target_lead_time_days": rfx.get("target_lead_time_days"),
            "delay_cost_pct_per_day": str(rfx.get("delay_cost_pct_per_day") or "0"),
            "credit_benchmark_days": int(rfx.get("credit_benchmark_days") if rfx.get("credit_benchmark_days") is not None else 30),
        },
        "vendors": vendors,
        "flip_thresholds": flips,
    }


def compute_ranking_flip_thresholds(rfx_id: UUID, *, qualified_only: bool = True) -> list[dict[str, Any]]:
    """Compute exact ₹/pc gap where #2 overtakes #1 on each line (uncertainty sensitivity)."""
    q_filter = "AND rv.qualification_status = 'qualified'" if qualified_only else ""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT l.line_number, l.item_code, l.description, l.annual_qty,
                       v.vendor_code, nv.base_unit_inr, nv.freight_per_piece_inr,
                       nv.freight_basis, nv.tco_unit_inr, nv.landed_ex_tax_inr, nv.status
                FROM rfx_line_items l
                JOIN normalized_values nv ON nv.rfx_line_item_id = l.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL
                JOIN vendors v ON v.id = nv.vendor_id AND v.deleted_at IS NULL
                JOIN rfx_vendors rv ON rv.rfx_id = l.rfx_id AND rv.vendor_id = v.id AND rv.deleted_at IS NULL {q_filter}
                WHERE l.rfx_id = %s AND l.active = TRUE AND l.deleted_at IS NULL
                  AND nv.base_unit_inr IS NOT NULL
                  AND nv.status NOT IN ('missing', 'ambiguous')
                ORDER BY l.line_number ASC
                """,
                (rfx_id,),
            )
            rows = list(cur.fetchall())

    by_line: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        by_line.setdefault(int(r["line_number"]), []).append(dict(r))

    flips: list[dict[str, Any]] = []
    for lnum, candidates in sorted(by_line.items()):
        if len(candidates) < 2:
            continue
        ranked = sorted(
            candidates,
            key=lambda c: Decimal(str(c["tco_unit_inr"] if c["tco_unit_inr"] is not None else (c["landed_ex_tax_inr"] if c["landed_ex_tax_inr"] is not None else c["base_unit_inr"]))),
        )
        best = ranked[0]
        second = ranked[1]
        p1 = Decimal(str(best["tco_unit_inr"] if best["tco_unit_inr"] is not None else (best["landed_ex_tax_inr"] if best["landed_ex_tax_inr"] is not None else best["base_unit_inr"])))
        p2 = Decimal(str(second["tco_unit_inr"] if second["tco_unit_inr"] is not None else (second["landed_ex_tax_inr"] if second["landed_ex_tax_inr"] is not None else second["base_unit_inr"])))
        gap_pc = _q4(p2 - p1)
        qty = Decimal(str(best["annual_qty"]))
        # Only surface contested lines or lines where winner has unknown freight / assumption
        winner_uncertain = (best["freight_basis"] in ("extra_unknown", "unknown")) or (best["status"] in ("assumed", "derived"))
        if gap_pc <= Decimal("5.00") or winner_uncertain:
            flips.append({
                "line_number": lnum,
                "item_code": best["item_code"],
                "description": best["description"],
                "winner_vendor": best["vendor_code"],
                "winner_unit_inr": str(_q2(p1)),
                "runner_up_vendor": second["vendor_code"],
                "runner_up_unit_inr": str(_q2(p2)),
                "flip_gap_per_pc_inr": str(_q2(gap_pc)),
                "flip_gap_annual_inr": str(_q2(gap_pc * qty)),
                "winner_freight_basis": best["freight_basis"],
                "winner_status": best["status"],
                "is_fragile": winner_uncertain and gap_pc <= Decimal("3.00"),
                "explanation": (
                    f"{best['vendor_code']} loses to {second['vendor_code']} on line {lnum} if unknown freight/tolls exceed ₹{_q2(gap_pc)}/pc."
                ),
            })
    flips.sort(key=lambda x: (not x["is_fragile"], Decimal(x["flip_gap_per_pc_inr"])))
    return flips
