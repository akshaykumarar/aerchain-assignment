"""Canonical status enum and buyer-facing display mapping."""

from __future__ import annotations

from enum import StrEnum


class ValueStatus(StrEnum):
    """Canonical internal/DB status values mandated by AGENTS.md."""

    STATED = "stated"
    DERIVED = "derived"
    ASSUMED = "assumed"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"
    BUYER_CONFIRMED = "buyer_confirmed"


STATUS_DISPLAY_LABELS: dict[ValueStatus, str] = {
    ValueStatus.STATED: "Quoted",
    ValueStatus.DERIVED: "Derived",
    ValueStatus.ASSUMED: "Assumed",
    ValueStatus.AMBIGUOUS: "Ambiguous",
    ValueStatus.MISSING: "Missing",
    ValueStatus.BUYER_CONFIRMED: "Confirmed",
}
