"""Deterministic Relative Commercial Rules Engine (pure Decimal arithmetic).

Handles real vendor shorthand such as:
- "+10% more than last year" (scope=all_items, operator=percent_delta, value=+10)
- "-15% discount for plastics" (scope=category, scope_value=plastics, operator=percent_delta, value=-15)
- "+5% increase for paper products" (scope=category, scope_value=paper_products, operator=percent_delta, value=+5)
- "+10% increase in packing tape" (scope=category, scope_value=packing_tape, operator=percent_delta, value=+10)
- "same as last year" (operator=exact_same)

Non-negotiable honesty rules:
- Overlapping rules matching the same item (e.g., kraft paper tape belonging to both
  `paper_products` and `packing_tape`) NEVER silently pick a winner — both candidates
  are preserved and status is `ambiguous` with exact INR spread.
- Missing historical anchor (new SKU with no prior quote from this vendor) ALWAYS
  returns status `missing` — never zero, never averaged.
- Conflicting historical anchors (e.g., last_quoted != last_awarded) return `ambiguous`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from backend.app.db.connection import get_conn
from backend.app.models.enums import ValueStatus

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")


def _q4(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def _norm_token(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "").strip().lower()).strip("_")


@dataclass(frozen=True)
class RuleInput:
    """Typed relative pricing rule (parsed by LLM or entered by buyer)."""

    rule_id: str
    scope_type: str  # all_items | category | sku | line_item | ply | print_type
    scope_value: str
    anchor_type: str  # last_awarded | last_quoted | last_contract | unspecified_last_year
    operator: str  # percent_delta | abs_delta | exact_same
    adjustment_value: Decimal | None
    adjustment_unit: str | None
    raw_span: str


@dataclass(frozen=True)
class ItemContext:
    """Target RFx item metadata used to match relative rules."""

    line_item_id: str
    item_code: str
    description: str
    ply: int | None
    is_printed: bool | None
    category_tags: tuple[str, ...]


@dataclass(frozen=True)
class AnchorQuote:
    """Historical quote anchor from org-wide vendor_quote_history."""

    quote_history_id: str
    quote_kind: str  # last_awarded | last_quoted | contract_active | imported_benchmark
    price_inr_per_piece: Decimal
    original_price: Decimal
    currency: str
    unit_basis: str
    period_label: str
    effective_date: str


def rule_matches_item(rule: RuleInput, item: ItemContext) -> bool:
    """Check deterministically whether a rule applies to an item."""
    st = (rule.scope_type or "").lower()
    sv = _norm_token(rule.scope_value)
    if st == "all_items" or sv in ("*", "all", ""):
        return True
    if st == "sku" or st == "line_item":
        return sv == _norm_token(item.item_code) or sv == _norm_token(item.line_item_id)
    if st == "ply":
        return item.ply is not None and (sv == str(item.ply) or sv == f"{item.ply}_ply" or sv == f"{item.ply}ply")
    if st == "print_type":
        if item.is_printed is None:
            return False
        if sv in ("printed", "print"):
            return bool(item.is_printed)
        if sv in ("plain", "unprinted"):
            return not bool(item.is_printed)
        return False
    if st == "category":
        norm_tags = {_norm_token(t) for t in item.category_tags}
        if sv in norm_tags:
            return True
        # Soft substring check for multi-word category aliases (e.g. "paper" matches "paper_products")
        return any(sv in t or t in sv for t in norm_tags if t and sv)
    return False


def apply_rule_to_anchor(anchor_price: Decimal, rule: RuleInput) -> Decimal:
    """Apply a single relative pricing rule strictly in Decimal."""
    if rule.operator == "exact_same" or rule.adjustment_value is None:
        return _q4(anchor_price)
    if rule.operator == "percent_delta":
        multiplier = Decimal("1") + (rule.adjustment_value / Decimal("100"))
        return _q4(anchor_price * multiplier)
    if rule.operator == "abs_delta":
        return _q4(anchor_price + rule.adjustment_value)
    return _q4(anchor_price)


def select_anchors_for_rule(
    anchors: list[AnchorQuote],
    preferred_kind: str,
) -> tuple[list[AnchorQuote], str]:
    """Select matching historical anchors; flag ambiguity when distinct prices conflict."""
    if not anchors:
        return [], "missing_historical_anchor"
    if preferred_kind and preferred_kind != "unspecified_last_year":
        kind_map = {
            "last_awarded": "last_awarded",
            "last_quoted": "last_quoted",
            "last_contract": "contract_active",
        }
        want = kind_map.get(preferred_kind, preferred_kind)
        filtered = [a for a in anchors if a.quote_kind == want]
        if filtered:
            anchors = filtered

    distinct_prices = {_q4(a.price_inr_per_piece) for a in anchors}
    if len(distinct_prices) == 1:
        # Sort latest first
        ordered = sorted(anchors, key=lambda a: (a.effective_date or "", a.period_label or ""), reverse=True)
        return [ordered[0]], "unique_anchor"

    # Multiple differing historical prices — surface ambiguity honestly
    return sorted(anchors, key=lambda a: (a.effective_date or "", a.quote_kind), reverse=True), "conflicting_anchors"


def resolve_item_relative_price(
    *,
    item: ItemContext,
    rules: list[RuleInput],
    historical_anchors: list[AnchorQuote],
) -> dict[str, Any]:
    """Resolve relative pricing rules for one (vendor, item) with full provenance & collision detection."""
    matching_rules = [r for r in rules if rule_matches_item(r, item)]
    if not matching_rules:
        return {
            "matched": False,
            "status": None,
            "resolved_price_inr": None,
            "candidates": [],
            "formula": "",
            "flags": [],
        }

    # Precedence rule: SKU/line_item rule is more specific than category/ply/all_items.
    # ONLY collapse if a strictly more specific tier matches; rules within the SAME
    # highest-specificity tier ALWAYS collide transparently as `ambiguous`.
    specificity_rank = {
        "sku": 4,
        "line_item": 4,
        "category": 3,
        "ply": 2,
        "print_type": 2,
        "all_items": 1,
    }
    max_spec = max(specificity_rank.get(r.scope_type, 0) for r in matching_rules)
    top_rules = [r for r in matching_rules if specificity_rank.get(r.scope_type, 0) == max_spec]

    if not historical_anchors:
        return {
            "matched": True,
            "status": ValueStatus.MISSING.value,
            "resolved_price_inr": None,
            "candidates": [],
            "formula": f"Relative rule '{top_rules[0].raw_span}' matched, but NO historical quote exists for {item.item_code}.",
            "flags": ["missing_historical_anchor"],
            "rules_applied": [r.rule_id for r in top_rules],
        }

    candidates: list[dict[str, Any]] = []
    flags: list[str] = []

    for rule in top_rules:
        chosen_anchors, anchor_state = select_anchors_for_rule(historical_anchors, rule.anchor_type)
        if anchor_state == "conflicting_anchors":
            flags.append("conflicting_historical_anchors")
        for anc in chosen_anchors:
            computed = apply_rule_to_anchor(anc.price_inr_per_piece, rule)
            op_desc = (
                "exact same"
                if rule.operator == "exact_same"
                else (f"{rule.adjustment_value:+}%" if rule.operator == "percent_delta" else f"{rule.adjustment_value:+} {rule.adjustment_unit or 'INR'}")
            )
            candidates.append({
                "rule_id": rule.rule_id,
                "raw_span": rule.raw_span,
                "scope": f"{rule.scope_type}:{rule.scope_value}",
                "anchor_quote_id": anc.quote_history_id,
                "anchor_kind": anc.quote_kind,
                "anchor_period": anc.period_label,
                "anchor_price_inr": str(_q4(anc.price_inr_per_piece)),
                "adjustment": op_desc,
                "computed_price_inr": str(computed),
                "formula": f"₹{_q4(anc.price_inr_per_piece)} ({anc.period_label} {anc.quote_kind}) → {op_desc} → ₹{computed}/pc",
            })

    distinct_computed = {Decimal(c["computed_price_inr"]) for c in candidates}

    if len(top_rules) > 1 and len(distinct_computed) > 1:
        spread = _q2(max(distinct_computed) - min(distinct_computed))
        return {
            "matched": True,
            "status": ValueStatus.AMBIGUOUS.value,
            "resolved_price_inr": None,
            "sensitivity_low_inr": str(min(distinct_computed)),
            "sensitivity_high_inr": str(max(distinct_computed)),
            "spread_inr": str(spread),
            "candidates": candidates,
            "formula": f"COLLISION: {len(top_rules)} overlapping rules ({', '.join(c['scope'] for c in candidates)}) produce ₹{min(distinct_computed)}–₹{max(distinct_computed)}/pc (spread ₹{spread}).",
            "flags": sorted(set(["relative_rule_collision", *flags])),
        }

    if "conflicting_historical_anchors" in flags and len(distinct_computed) > 1:
        spread = _q2(max(distinct_computed) - min(distinct_computed))
        return {
            "matched": True,
            "status": ValueStatus.AMBIGUOUS.value,
            "resolved_price_inr": None,
            "sensitivity_low_inr": str(min(distinct_computed)),
            "sensitivity_high_inr": str(max(distinct_computed)),
            "spread_inr": str(spread),
            "candidates": candidates,
            "formula": f"Multiple differing historical anchors produce ₹{min(distinct_computed)}–₹{max(distinct_computed)}/pc (spread ₹{spread}).",
            "flags": sorted(set(flags)),
        }

    winner = candidates[0]
    status = ValueStatus.DERIVED.value
    # If buyer used 'all_items' or unspecified anchor, keep transparent derived note
    if top_rules[0].anchor_type == "unspecified_last_year" and len(historical_anchors) > 1:
        flags.append("anchor_assumed_latest")
        status = ValueStatus.ASSUMED.value

    return {
        "matched": True,
        "status": status,
        "resolved_price_inr": winner["computed_price_inr"],
        "sensitivity_low_inr": winner["computed_price_inr"],
        "sensitivity_high_inr": winner["computed_price_inr"],
        "spread_inr": "0.00",
        "candidates": candidates,
        "formula": winner["formula"],
        "flags": sorted(set(["relative_rule_applied", *flags])),
    }


def list_relative_rules(rfx_id: UUID, vendor_id: UUID | None = None) -> list[dict[str, Any]]:
    conditions = ["rr.rfx_id = %s", "rr.deleted_at IS NULL", "rr.is_active = TRUE"]
    params: list[Any] = [rfx_id]
    if vendor_id:
        conditions.append("rr.vendor_id = %s")
        params.append(vendor_id)
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT rr.*, v.vendor_code, v.name AS vendor_name
                FROM relative_price_rules rr
                JOIN vendors v ON v.id = rr.vendor_id
                WHERE {' AND '.join(conditions)}
                ORDER BY v.vendor_code ASC, rr.created_at DESC
                """,
                params,
            )
            out = []
            for r in cur.fetchall():
                d = dict(r)
                for k, val in list(d.items()):
                    if isinstance(val, Decimal):
                        d[k] = str(val.normalize()) if val != 0 else "0"
                    elif isinstance(val, UUID):
                        d[k] = str(val)
                    elif hasattr(val, "isoformat"):
                        d[k] = val.isoformat()
                out.append(d)
            return out


def create_relative_rule(rfx_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    vendor_id = payload.get("vendor_id")
    if not vendor_id:
        raise ValueError("vendor_id is required.")
    scope_type = str(payload.get("scope_type") or "all_items").lower()
    if scope_type not in ("all_items", "category", "sku", "line_item", "ply", "print_type"):
        raise ValueError(f"Invalid scope_type: {scope_type}")
    operator = str(payload.get("operator") or "percent_delta").lower()
    if operator not in ("percent_delta", "abs_delta", "exact_same"):
        raise ValueError(f"Invalid operator: {operator}")
    anchor_type = str(payload.get("anchor_type") or "unspecified_last_year").lower()
    if anchor_type not in ("last_awarded", "last_quoted", "last_contract", "unspecified_last_year"):
        anchor_type = "unspecified_last_year"
    adj_val = None
    if operator != "exact_same" and payload.get("adjustment_value") is not None and payload.get("adjustment_value") != "":
        adj_val = Decimal(str(payload["adjustment_value"]))
    raw_span = str(payload.get("raw_span") or f"{operator} {adj_val or ''} on {scope_type}:{payload.get('scope_value', '*')}").strip()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO relative_price_rules (
                    rfx_id, vendor_id, scope_type, scope_value, anchor_type,
                    operator, adjustment_value, adjustment_unit, raw_span, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'derived')
                RETURNING *
                """,
                (
                    rfx_id,
                    vendor_id,
                    scope_type,
                    str(payload.get("scope_value") or "*").strip(),
                    anchor_type,
                    operator,
                    adj_val,
                    payload.get("adjustment_unit"),
                    raw_span,
                ),
            )
            row = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, 'relative_price_rule', %s, 'relative_rule_resolved', 'buyer', 'Rule created', %s::jsonb)
                """,
                (rfx_id, row["id"], json.dumps({"raw_span": raw_span, "scope_type": scope_type})),
            )
            return {
                k: (str(v) if isinstance(v, (Decimal, UUID)) else (v.isoformat() if hasattr(v, "isoformat") else v))
                for k, v in row.items()
            }


def resolve_rfx_relative_rules_preview(rfx_id: UUID, vendor_id: UUID | None = None) -> list[dict[str, Any]]:
    """Deterministically evaluate all active relative rules for an RFx against org-wide quote history."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, item_code, description, ply, is_printed, catalog_item_id, category_tags_jsonb
                FROM rfx_line_items
                WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL
                ORDER BY line_number ASC
                """,
                (rfx_id,),
            )
            lines = list(cur.fetchall())

            # Load category links for any catalog-linked line items
            cat_by_catalog_id: dict[UUID, list[str]] = {}
            cur.execute(
                """
                SELECT icl.catalog_item_id, ic.code
                FROM item_category_links icl
                JOIN item_categories ic ON ic.id = icl.category_id AND ic.deleted_at IS NULL
                """
            )
            for row in cur.fetchall():
                cat_by_catalog_id.setdefault(row["catalog_item_id"], []).append(row["code"])

            r_cond = "rr.rfx_id = %s AND rr.is_active = TRUE AND rr.deleted_at IS NULL"
            r_params: list[Any] = [rfx_id]
            if vendor_id:
                r_cond += " AND rr.vendor_id = %s"
                r_params.append(vendor_id)
            cur.execute(
                f"""
                SELECT rr.*, v.vendor_code, v.name AS vendor_name
                FROM relative_price_rules rr
                JOIN vendors v ON v.id = rr.vendor_id
                WHERE {r_cond}
                """,
                r_params,
            )
            db_rules = list(cur.fetchall())

            rules_by_vendor: dict[UUID, tuple[str, str, list[RuleInput]]] = {}
            for r in db_rules:
                entry = rules_by_vendor.setdefault(r["vendor_id"], (r["vendor_code"], r["vendor_name"], []))
                entry[2].append(RuleInput(
                    rule_id=str(r["id"]),
                    scope_type=r["scope_type"],
                    scope_value=r["scope_value"],
                    anchor_type=r["anchor_type"],
                    operator=r["operator"],
                    adjustment_value=Decimal(str(r["adjustment_value"])) if r["adjustment_value"] is not None else None,
                    adjustment_unit=r["adjustment_unit"],
                    raw_span=r["raw_span"],
                ))

            results: list[dict[str, Any]] = []
            for vid, (vcode, vname, vrules) in rules_by_vendor.items():
                cur.execute(
                    """
                    SELECT id, item_code, catalog_item_id, quote_kind, price_inr_per_piece,
                           unit_price, currency, unit_basis, period_label, effective_date
                    FROM vendor_quote_history
                    WHERE vendor_id = %s AND deleted_at IS NULL AND price_inr_per_piece IS NOT NULL
                    """,
                    (vid,),
                )
                hist_rows = list(cur.fetchall())

                for ln in lines:
                    tags = list(ln["category_tags_jsonb"] or [])
                    if ln.get("catalog_item_id") and ln["catalog_item_id"] in cat_by_catalog_id:
                        tags.extend(cat_by_catalog_id[ln["catalog_item_id"]])
                    # Derive ply tag automatically when missing so "corrugated_5ply" rules work seamlessly
                    if ln.get("ply"):
                        tags.append(f"corrugated_{ln['ply']}ply")

                    item_ctx = ItemContext(
                        line_item_id=str(ln["id"]),
                        item_code=ln["item_code"],
                        description=ln["description"],
                        ply=int(ln["ply"]) if ln.get("ply") is not None else None,
                        is_printed=ln.get("is_printed"),
                        category_tags=tuple(sorted(set(tags))),
                    )
                    anchors = [
                        AnchorQuote(
                            quote_history_id=str(h["id"]),
                            quote_kind=h["quote_kind"],
                            price_inr_per_piece=Decimal(str(h["price_inr_per_piece"])),
                            original_price=Decimal(str(h["unit_price"])),
                            currency=h["currency"],
                            unit_basis=h["unit_basis"],
                            period_label=h["period_label"],
                            effective_date=h["effective_date"] or "",
                        )
                        for h in hist_rows
                        if (ln.get("catalog_item_id") and h.get("catalog_item_id") == ln["catalog_item_id"])
                        or (_norm_token(h.get("item_code") or "") == _norm_token(ln["item_code"]))
                    ]
                    outcome = resolve_item_relative_price(item=item_ctx, rules=vrules, historical_anchors=anchors)
                    if outcome["matched"]:
                        results.append({
                            "vendor_id": str(vid),
                            "vendor_code": vcode,
                            "vendor_name": vname,
                            "line_item_id": str(ln["id"]),
                            "item_code": ln["item_code"],
                            "description": ln["description"],
                            "category_tags": list(item_ctx.category_tags),
                            **outcome,
                        })
            return results
