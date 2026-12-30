"""Deterministic edge-case detectors for heterogeneous vendor quotations.

Covers the hard real-world procurement edge cases strictly in Python + Decimal (zero LLM math):
- Case #6:  Mixed / inconsistent unit vocabulary inside a single vendor quote
- Case #7:  Tiered / conditional quantity pricing selection & provenance
- Case #8:  Ambiguous lead-time range parsing ("4-6 weeks subject to capacity")
- Case #16: Substitute product language detection ("closest equivalent")
- Case #19: Locale-aware decimal number parsing (European "1.234,56" / "42,50" vs US/IN "1,234.56")
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

_AMBIG_LEAD_RE = re.compile(
    r"(\d+)\s*(?:-|to|–|—)\s*(\d+)\s*(day|days|week|weeks|wk|wks|month|months|mo)",
    re.I,
)
_SINGLE_LEAD_RE = re.compile(r"(\d+)\s*(day|days|week|weeks|wk|wks|month|months|mo)", re.I)
_SUBSTITUTE_RE = re.compile(
    r"\b(substitute|equivalent|alternative|closest\s+match|replacement|do\s+not\s+make|don'?t\s+make|cannot\s+supply\s+exact|similar\s+grade)\b",
    re.I,
)
_NUM_TOKEN_RE = re.compile(r"[-+]?\d[\d.,]*")


def detect_unit_vocabulary_drift(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Case #6: Flag when a single vendor mixes incompatible unit bases across lines."""
    units_seen: dict[str, list[Any]] = {}
    for r in rows:
        u = str(r.get("raw_unit_basis") or "").strip().lower()
        if not u or u in ("unknown", "missing"):
            continue
        units_seen.setdefault(u, []).append(r.get("matched_line_number") or r.get("raw_item_text"))
    distinct = sorted(units_seen.keys())
    return {
        "has_drift": len(distinct) > 1,
        "distinct_units": distinct,
        "unit_line_map": units_seen,
        "flag": "mixed_unit_vocabulary" if len(distinct) > 1 else None,
        "message": (
            f"Vendor mixes {len(distinct)} unit bases inside one response: {', '.join(distinct)}."
            if len(distinct) > 1
            else "Consistent unit basis across quoted lines."
        ),
    }


@dataclass(frozen=True)
class PriceTier:
    """Single quantity break tier."""

    min_qty: Decimal
    max_qty: Decimal | None
    unit_price: Decimal
    label: str = ""


def select_price_tier(tiers: list[PriceTier], rfx_qty: Decimal) -> dict[str, Any]:
    """Case #7: Deterministically select the applicable tier for an RFx quantity."""
    if not tiers:
        return {"selected": None, "status": "missing", "reason": "No tiers provided."}
    ordered = sorted(tiers, key=lambda t: t.min_qty)
    matched = [
        t for t in ordered
        if rfx_qty >= t.min_qty and (t.max_qty is None or rfx_qty <= t.max_qty)
    ]
    if len(matched) == 1:
        t = matched[0]
        return {
            "selected_price": str(t.unit_price),
            "selected_tier_label": t.label or f"qty >= {t.min_qty}",
            "status": "derived",
            "all_tiers": [{"min_qty": str(x.min_qty), "max_qty": str(x.max_qty) if x.max_qty is not None else None, "unit_price": str(x.unit_price)} for x in ordered],
            "reason": f"Selected tier {t.min_qty}–{t.max_qty if t.max_qty is not None else '∞'} for RFx qty {rfx_qty}.",
        }
    if len(matched) > 1:
        return {
            "selected_price": None,
            "status": "ambiguous",
            "all_tiers": [{"min_qty": str(x.min_qty), "max_qty": str(x.max_qty) if x.max_qty is not None else None, "unit_price": str(x.unit_price)} for x in ordered],
            "reason": f"Multiple overlapping price tiers match RFx qty {rfx_qty}.",
        }
    return {
        "selected_price": None,
        "status": "ambiguous",
        "all_tiers": [{"min_qty": str(x.min_qty), "max_qty": str(x.max_qty) if x.max_qty is not None else None, "unit_price": str(x.unit_price)} for x in ordered],
        "reason": f"RFx qty {rfx_qty} falls outside all quoted quantity tiers.",
    }


def _unit_to_days(val: int, unit: str) -> int:
    u = unit.lower()
    if u.startswith("week") or u.startswith("wk"):
        return val * 7
    if u.startswith("month") or u.startswith("mo"):
        return val * 30
    return val


def parse_lead_time_range(raw_text: str | None) -> dict[str, Any]:
    """Case #8: Parse exact or ranged/conditional lead times honestly (never collapsing ranges silently)."""
    text = (raw_text or "").strip()
    if not text:
        return {"min_days": None, "max_days": None, "status": "missing", "flags": ["missing_lead_time"]}

    low = text.lower()
    conditional = any(tok in low for tok in ("subject to", "approx", "estimate", "depending on", "tbd", "tentative"))
    m_range = _AMBIG_LEAD_RE.search(text)
    if m_range:
        d1 = _unit_to_days(int(m_range.group(1)), m_range.group(3))
        d2 = _unit_to_days(int(m_range.group(2)), m_range.group(3))
        lo, hi = min(d1, d2), max(d1, d2)
        flags = ["lead_time_range"]
        if conditional:
            flags.append("conditional_capacity")
        return {
            "min_days": lo,
            "max_days": hi,
            "status": "ambiguous",
            "raw_text": text,
            "flags": flags,
        }

    m_single = _SINGLE_LEAD_RE.search(text)
    if m_single:
        d = _unit_to_days(int(m_single.group(1)), m_single.group(2))
        return {
            "min_days": d,
            "max_days": d,
            "status": "assumed" if conditional else "stated",
            "raw_text": text,
            "flags": ["conditional_capacity"] if conditional else [],
        }

    return {"min_days": None, "max_days": None, "status": "ambiguous", "raw_text": text, "flags": ["unparseable_lead_time"]}


def detect_substitution_language(raw_text: str | None) -> dict[str, Any]:
    """Case #16: Detect proposed product substitutions requiring separate buyer review."""
    text = (raw_text or "").strip()
    hits = sorted({m.group(0).lower() for m in _SUBSTITUTE_RE.finditer(text)})
    if hits:
        return {
            "is_substitute": True,
            "status": "ambiguous",
            "flag": "proposed_substitute",
            "matched_phrases": hits,
            "note": "Vendor appears to quote an alternative/substitute product — not directly comparable without buyer review.",
        }
    return {"is_substitute": False, "status": "stated", "flag": None, "matched_phrases": []}


def parse_locale_decimal(raw_price_str: str | None) -> dict[str, Any]:
    """Case #19: Locale-aware Decimal parser supporting European comma decimals and US/IN commas.

    Examples:
      - "1.234,56" -> 1234.56 (european_dot_thousands_comma_dec)
      - "42,50"    -> 42.50   (european_comma_decimal)
      - "1,234.56" -> 1234.56 (standard_comma_thousands_dot_dec)
      - "1,234"    -> 1234    (flagged locale_ambiguous — could be 1.234 or 1234!)
      - "638.00"   -> 638.00  (standard)
    """
    if not raw_price_str:
        return {"value": None, "locale_format": "empty", "is_ambiguous": False}
    m = _NUM_TOKEN_RE.search(raw_price_str)
    if not m:
        return {"value": None, "locale_format": "non_numeric", "is_ambiguous": False}
    tok = m.group(0)

    fmt = "standard"
    is_ambiguous = False
    cleaned = tok

    if "," in tok and "." in tok:
        if tok.rfind(",") > tok.rfind("."):
            # European: 1.234,56
            cleaned = tok.replace(".", "").replace(",", ".")
            fmt = "european_dot_thousands_comma_dec"
        else:
            # Standard US/IN: 1,234.56
            cleaned = tok.replace(",", "")
            fmt = "standard_comma_thousands_dot_dec"
    elif "," in tok:
        parts = tok.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            # Clearly decimal comma: 42,50 or 1,5
            cleaned = tok.replace(",", ".")
            fmt = "european_comma_decimal"
        elif len(parts) == 2 and len(parts[1]) == 3:
            # Ambiguous: could be 1,234 (thousands) or 1,234 (European 3 decimals)
            cleaned = tok.replace(",", "")
            fmt = "locale_ambiguous_three_digits"
            is_ambiguous = True
        else:
            # Multiple commas (e.g. 1,23,456 Indian grouping or 1,234,567)
            cleaned = tok.replace(",", "")
            fmt = "thousands_grouped"

    try:
        val = Decimal(cleaned)
    except InvalidOperation:
        return {"value": None, "locale_format": "invalid", "is_ambiguous": False}

    return {"value": val, "locale_format": fmt, "is_ambiguous": is_ambiguous, "raw_token": tok}
