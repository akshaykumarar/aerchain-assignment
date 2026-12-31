"""Deterministic verification checks for extracted vendor values (no LLM self-scores)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any

from backend.app.models.enums import ValueStatus

_NUM_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_VALID_UNITS = {
    "per_piece", "per_100_pieces", "per_1000_pieces",
    "per_bundle", "per_box", "per_pack", "per_kg",
    "per_roll", "per_meter", "per_set",
}


def parse_price_decimal(raw_price_str: str | None) -> Decimal | None:
    """Safely parse a verbatim price string into Decimal (locale-aware), returning None for non-numeric phrases."""
    if not raw_price_str:
        return None
    low = raw_price_str.lower()
    if any(tok in low for tok in ("same as last year", "as per last", "tbd", "n/a", "not quoted", "regret")):
        return None
    from backend.app.services.edge_case_detectors import parse_locale_decimal
    parsed = parse_locale_decimal(raw_price_str)
    val = parsed.get("value")
    if val is None or val <= Decimal("0"):
        return None
    return val


def normalize_token_for_match(text: str) -> str:
    """Collapse whitespace/punctuation lightly for substring evidence verification."""
    return re.sub(r"\s+", " ", text or "").strip().lower()


def verify_verbatim_in_source(snippet: str, price_str: str, source_text: str) -> bool:
    """Check whether verbatim price or snippet actually appears in rendered source text."""
    if not source_text:
        return False
    norm_src = normalize_token_for_match(source_text)
    if snippet:
        norm_snip = normalize_token_for_match(snippet)
        if len(norm_snip) >= 6 and norm_snip in norm_src:
            return True
    if price_str:
        norm_p = normalize_token_for_match(price_str)
        if norm_p and norm_p in norm_src:
            return True
        # Also accept bare numeric part (e.g. "638.00" inside "638" or "$0.0657")
        m = _NUM_RE.search(price_str)
        if m and m.group(0).replace(",", "") in norm_src.replace(",", ""):
            return True
    return False


def check_peer_price_band(value: Decimal | None, peer_values: list[Decimal], *, factor: Decimal = Decimal("3.0")) -> tuple[bool, str]:
    """Flag extreme outliers outside [median/factor, median*factor]."""
    if value is None or len(peer_values) < 2:
        return True, "insufficient_peers"
    med = Decimal(str(median([float(p) for p in peer_values])))
    if med <= 0:
        return True, "invalid_median"
    low = med / factor
    high = med * factor
    if value < low or value > high:
        return False, f"outlier_vs_peer_median_{med:.2f}"
    return True, "within_peer_band"


@dataclass(frozen=True)
class VerificationResult:
    """Deterministic checks outcome driving canonical status (never LLM self-confidence)."""

    checks: dict[str, Any]
    status: ValueStatus
    flags: list[str]


def compute_extraction_status(
    *,
    raw_price_str: str,
    parsed_price: Decimal | None,
    raw_unit_basis: str | None,
    pack_size: Decimal | None,
    verbatim_snippet: str,
    source_text: str,
    is_image_source: bool,
    image_pass2_agrees: bool | None,
    spec_deviation_note: str | None,
    ambiguity_note: str | None,
    match_status: str,
) -> VerificationResult:
    """Compute canonical status strictly from deterministic checks."""
    flags: list[str] = []
    checks: dict[str, Any] = {}

    low_price = (raw_price_str or "").lower()
    is_last_year_ref = "same as last year" in low_price or "as per last" in low_price

    # 1. Verbatim source existence check (skipped only for pure image sources where OCR isn't embedded text)
    if is_image_source:
        checks["verbatim_in_source"] = "n/a_image"
    else:
        hit = verify_verbatim_in_source(verbatim_snippet, raw_price_str, source_text)
        checks["verbatim_in_source"] = hit
        if not hit:
            flags.append("evidence_text_unverified")

    # 2. Numeric parse check
    checks["numeric_parsed"] = parsed_price is not None
    if parsed_price is None and not is_last_year_ref:
        flags.append("unparseable_price")

    # 3. Unit plausibility check
    unit_ok = raw_unit_basis in _VALID_UNITS if raw_unit_basis else False
    checks["unit_plausible"] = unit_ok
    if not unit_ok and not is_last_year_ref:
        flags.append("unit_unclear")

    # 4. Pack size check for bundle/box/pack quotes
    pack_missing = raw_unit_basis in ("per_bundle", "per_box", "per_pack") and (pack_size is None or pack_size <= 0)
    checks["pack_size_present"] = not pack_missing
    if pack_missing:
        flags.append("unit_ambiguity")

    # 5. Image 2-pass agreement
    if is_image_source:
        checks["image_pass2_agrees"] = image_pass2_agrees
        if image_pass2_agrees is False:
            flags.append("dual_reading")
        elif image_pass2_agrees is None:
            flags.append("image_single_pass_only")

    # 6. Spec deviation or explicit ambiguity
    if spec_deviation_note:
        checks["spec_deviation"] = True
        flags.append("ambiguous_spec")
    if ambiguity_note:
        checks["model_noted_ambiguity"] = True
        flags.append("extraction_ambiguity")
    if match_status == "ambiguous":
        flags.append("line_match_ambiguous")

    # Determine canonical status deterministically
    if is_last_year_ref:
        return VerificationResult(checks=checks, status=ValueStatus.ASSUMED, flags=["last_year_reference", *flags])

    hard_ambiguous = (
        pack_missing
        or image_pass2_agrees is False
        or bool(spec_deviation_note)
        or bool(ambiguity_note)
        or match_status == "ambiguous"
        or "evidence_text_unverified" in flags
        or "unparseable_price" in flags
        or not unit_ok
    )
    if hard_ambiguous:
        return VerificationResult(checks=checks, status=ValueStatus.AMBIGUOUS, flags=sorted(set(flags)))

    # If exact stated per-piece INR with no conversion needed -> STATED; otherwise normalization upgrades to DERIVED
    return VerificationResult(checks=checks, status=ValueStatus.STATED, flags=sorted(set(flags)))
