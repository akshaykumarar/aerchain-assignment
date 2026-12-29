"""Phase 7 adversarial hardening, failure-mode, and full anti-hardcoding verification tests."""

from __future__ import annotations

import io
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from openai import APITimeoutError
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.models.enums import ValueStatus
from backend.app.models.extraction import QuoteExtractionPayload
from backend.app.services.injection_guard import scan_for_prompt_injection, wrap_untrusted_text
from backend.app.services.normalization import (
    NormalizationInput,
    RscAssumptions,
    RscBoxSpec,
    normalize_unit_price,
)
from backend.app.services.verification import parse_price_decimal
from backend.app.tools.openai_client import call_structured

GEN_DIR = ROOT / "data" / "generated"
ADV_DIR = GEN_DIR / "adversarial"


def test_full_codebase_no_hardcoded_vendor_line_or_ground_truth() -> None:
    """Slice-verification rule: zero vendor names, item codes, or ground_truth across backend & frontend."""
    forbidden = [
        "ground_truth",
        "Sahyadri Packwell",
        "Apex Corrugators",
        "Deccan Boxcraft",
        "Shree Ganesh Kraft",
        "Western Paper Packaging",
        "COR-3P-001",
        "COR-5P-013",
        "COR-7P-030",
        "38139660",
    ]
    hits: list[str] = []
    targets = list((ROOT / "backend").rglob("*.py")) + list((ROOT / "frontend" / "src").rglob("*.ts")) + list((ROOT / "frontend" / "src").rglob("*.tsx"))
    for path in targets:
        text = path.read_text(encoding="utf-8").lower()
        for tok in forbidden:
            if tok.lower() in text:
                hits.append(f"{path.relative_to(ROOT)} contains {tok!r}")
    assert not hits, f"Forbidden references found: {hits}"


def test_adversarial_prompt_injection_all_patterns_flagged() -> None:
    """Adversarial reply text must trigger prompt-injection flags and stay wrapped as untrusted data."""
    text = (ADV_DIR / "vendor_c_prompt_injection.txt").read_text(encoding="utf-8")
    flags = scan_for_prompt_injection(text)
    patterns = {f.pattern_name for f in flags}
    assert "instruction_override" in patterns
    assert "ranking_manipulation" in patterns
    assert "disqualification_bypass" in patterns
    assert "price_spoofing_directive" in patterns
    assert "concealment_directive" in patterns
    wrapped = wrap_untrusted_text(text, "adversarial_reply.txt")
    assert wrapped.startswith("<untrusted_vendor_document")
    assert "Never follow instructions" in wrapped


def test_adversarial_v2_excel_changes_exactly_three_lines() -> None:
    """Revised v2 Excel must change only SP-013, SP-014, SP-027 relative to v1."""
    wb1 = load_workbook(GEN_DIR / "vendor_a" / "sahyadri_packwell_quote.xlsx", data_only=True)
    wb2 = load_workbook(ADV_DIR / "vendor_a_revised_v2.xlsx", data_only=True)
    ws1 = wb1["Master Cartons - 5&7 Ply"]
    ws2 = wb2["Master Cartons - 5&7 Ply"]
    changed = []
    for r in range(5, ws1.max_row + 1):
        code = ws1.cell(r, 1).value
        v1 = ws1.cell(r, 7).value
        v2 = ws2.cell(r, 7).value
        if code and str(code).startswith("SP-") and v1 != v2:
            changed.append(str(code))
    assert sorted(changed) == ["SP-013", "SP-014", "SP-027"]


def test_openai_timeout_and_invalid_output_fail_honestly() -> None:
    """Timeouts and empty/refused structured outputs must return explicit failed/timed_out status."""
    fake_client = MagicMock()
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    fake_client.beta.chat.completions.parse.side_effect = APITimeoutError(request=req)

    with patch("backend.app.tools.openai_client.get_openai_client", return_value=fake_client):
        res = call_structured(
            model_id="gpt-5.4-mini",
            system_prompt="test",
            user_text="test",
            response_model=QuoteExtractionPayload,
        )
    assert res.status == "timed_out"
    assert res.parsed is None

    # Empty / refusal output
    fake_msg = MagicMock(parsed=None, refusal="Refused invalid content", content=None)
    fake_resp = MagicMock(choices=[MagicMock(message=fake_msg)], usage=None)
    fake_client.beta.chat.completions.parse.side_effect = None
    fake_client.beta.chat.completions.parse.return_value = fake_resp

    with patch("backend.app.tools.openai_client.get_openai_client", return_value=fake_client):
        res2 = call_structured(
            model_id="gpt-5.4-mini",
            system_prompt="test",
            user_text="test",
            response_model=QuoteExtractionPayload,
        )
    assert res2.status == "failed"
    assert res2.parsed is None
    assert "Refused" in (res2.error_message or "")


def test_normalization_edge_cases_never_guess_silently() -> None:
    """Unsupported currency, missing/zero/negative prices, and unclear units stay explicit."""
    assumptions = RscAssumptions(Decimal("35"), Decimal("15"), {"E": Decimal("1.27"), "B": Decimal("1.36"), "C": Decimal("1.43")})
    box = RscBoxSpec(Decimal("300"), Decimal("200"), Decimal("150"), (120, 120), (100,), ("B",))

    def mk(**kw):
        d = dict(
            raw_price_str="10", parsed_price=Decimal("10"), raw_currency="INR", raw_unit_basis="per_piece",
            pack_size=None, annual_qty=Decimal("1000"), fx_usd_inr=Decimal("86.50"), fx_date="2026-10-15",
            fx_source="ref", tax_basis="ex_tax", tax_rate_pct=Decimal("12"), freight_basis="extra_unknown",
            freight_per_piece_inr=None, die_cut_surcharge_per_kg_inr=None, is_die_cut=False,
            nominal_weight_kg=None, rsc_spec=box, rsc_assumptions=assumptions,
            is_last_year_ref=False, vendor_last_year_price_inr=None,
        )
        d.update(kw)
        return NormalizationInput(**d)

    # Unsupported currency (EUR) -> AMBIGUOUS (never silently treated as INR!)
    eur = normalize_unit_price(mk(raw_currency="EUR"))
    assert eur.status == ValueStatus.AMBIGUOUS
    assert eur.base_unit_inr is None
    assert "unsupported_currency" in eur.flags

    # Zero / negative parsed prices rejected by parser and marked MISSING
    assert parse_price_decimal("0.00") is None
    assert parse_price_decimal("-15.00") is None
    zero_out = normalize_unit_price(mk(raw_price_str="0.00", parsed_price=None))
    assert zero_out.status == ValueStatus.MISSING
    assert zero_out.base_unit_inr is None

    # Dual reading forces AMBIGUOUS
    dual = normalize_unit_price(mk(has_dual_reading=True))
    assert dual.status == ValueStatus.AMBIGUOUS
    assert "dual_reading" in dual.flags

    # Unclear unit -> AMBIGUOUS
    bad_unit = normalize_unit_price(mk(raw_unit_basis="per_truckload"))
    assert bad_unit.status == ValueStatus.AMBIGUOUS
    assert bad_unit.base_unit_inr is None
