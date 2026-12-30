"""Multi-signal Uncertainty Quantification & Empirical Selective-Prediction Metrics.

Honest UQ philosophy:
- We do NOT claim formal Split Conformal Prediction coverage guarantees on small,
  non-exchangeable heterogeneous vendor packets.
- Instead we measure and surface:
  1. Cross-strategy extraction disagreement ("Hunter" schema-guided vs "Mapper" document-salient)
  2. Evidence/unit/anchor/assumption signals
  3. Empirical selective-prediction risk vs coverage curves built from verified outcomes
     (which naturally prepares the calibration set for future Mondrian CP once the org
      accumulates sufficient exchangeable buyer decisions).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def evaluate_cross_strategy_disagreement(
    primary_rows: list[dict[str, Any]],
    secondary_rows: list[dict[str, Any]],
    *,
    rel_tol: Decimal = Decimal("0.005"),
) -> dict[str, Any]:
    """Compare two independent extraction passes (Hunter vs Mapper) and flag disagreements."""
    def _key(r: dict[str, Any]) -> str:
        return str(r.get("matched_line_number") or r.get("raw_item_text") or "").strip().lower()

    map_a = {_key(r): r for r in primary_rows if _key(r)}
    map_b = {_key(r): r for r in secondary_rows if _key(r)}
    all_keys = sorted(set(map_a) | set(map_b))

    agreed = 0
    disagreements: list[dict[str, Any]] = []

    for k in all_keys:
        ra = map_a.get(k)
        rb = map_b.get(k)
        if ra is None or rb is None:
            disagreements.append({
                "key": k,
                "reason": "present_in_only_one_pass",
                "primary": ra.get("raw_price_str") if ra else None,
                "secondary": rb.get("raw_price_str") if rb else None,
            })
            continue
        pa = ra.get("parsed_price")
        pb = rb.get("parsed_price")
        ua = (ra.get("raw_unit_basis") or "").strip().lower()
        ub = (rb.get("raw_unit_basis") or "").strip().lower()
        if pa is not None and pb is not None:
            da, db = Decimal(str(pa)), Decimal(str(pb))
            denom = max(abs(da), abs(db), Decimal("0.0001"))
            if abs(da - db) / denom > rel_tol:
                disagreements.append({
                    "key": k,
                    "reason": "price_disagreement",
                    "primary": str(da),
                    "secondary": str(db),
                })
                continue
        if ua != ub:
            disagreements.append({
                "key": k,
                "reason": "unit_disagreement",
                "primary": ua,
                "secondary": ub,
            })
            continue
        agreed += 1

    total = len(all_keys)
    return {
        "total_items": total,
        "agreed_count": agreed,
        "disagreement_count": len(disagreements),
        "agreement_rate": round(agreed / total, 4) if total > 0 else 1.0,
        "disagreements": disagreements,
    }


def compute_selective_prediction_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute empirical selective-prediction coverage vs error rate.

    Each record expects:
      - `status`: canonical status ('stated' | 'derived' | 'assumed' | 'ambiguous' | 'missing' | 'buyer_confirmed')
      - `is_correct`: bool (whether value matches ground truth / verified buyer decision)
    Auto-accept band = {'stated', 'buyer_confirmed'}.
    Human-routed band = {'derived', 'assumed', 'ambiguous', 'missing'}.
    """
    total = len(records)
    if total == 0:
        return {
            "total": 0,
            "auto_accept_count": 0,
            "coverage": 0.0,
            "selective_accuracy": 0.0,
            "selective_risk": 0.0,
            "routed_to_human_count": 0,
            "errors_caught_by_routing": 0,
            "silent_errors_in_auto_accept": 0,
            "calibration_note": "No evaluated records.",
        }

    auto_band = {"stated", "buyer_confirmed"}
    auto = [r for r in records if r.get("status") in auto_band]
    routed = [r for r in records if r.get("status") not in auto_band]

    auto_correct = sum(1 for r in auto if r.get("is_correct"))
    silent_errors = len(auto) - auto_correct
    errors_caught = sum(1 for r in routed if not r.get("is_correct"))
    total_errors = sum(1 for r in records if not r.get("is_correct"))

    return {
        "total": total,
        "auto_accept_count": len(auto),
        "coverage": round(len(auto) / total, 4),
        "selective_accuracy": round(auto_correct / len(auto), 4) if auto else 1.0,
        "selective_risk": round(silent_errors / len(auto), 4) if auto else 0.0,
        "routed_to_human_count": len(routed),
        "errors_caught_by_routing": errors_caught,
        "total_errors": total_errors,
        "routing_error_recall": round(errors_caught / total_errors, 4) if total_errors > 0 else 1.0,
        "silent_errors_in_auto_accept": silent_errors,
        "calibration_note": (
            "Empirical selective-prediction metrics only (not formal Split Conformal Prediction; "
            "Mondrian CP requires >= 19 exchangeable buyer-verified examples per modality/field stratum)."
        ),
    }
