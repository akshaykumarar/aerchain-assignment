"""Regression tests for bugs caught by real E2E testing (revision isolation & partial amendments)."""

from __future__ import annotations

import inspect
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services import comms_service
from backend.app.services.revision_service import parse_partial_amendment_text


def test_parse_partial_amendment_line_num_and_item_code() -> None:
    p1 = parse_partial_amendment_text("The price for line 12 is revised from ₹42 to ₹39 per piece.")
    assert len(p1) == 1
    assert p1[0]["line_number"] == 12
    assert p1[0]["currency"] == "INR"
    assert p1[0]["new_price"] == Decimal("39")

    p2 = parse_partial_amendment_text("Please revise ONLY line CP-005 to INR 58.00 (all other lines remain unchanged).")
    assert len(p2) == 1
    assert p2[0]["item_code"] == "CP-005"
    assert p2[0]["currency"] == "INR"
    assert p2[0]["new_price"] == Decimal("58.00")


def test_prior_accepted_version_captured_before_ingest() -> None:
    src = inspect.getsource(comms_service.ingest_vendor_reply_and_extract)
    idx_prior = src.index("prior_accepted_ver_id = get_accepted_quote_version(")
    idx_ingest = src.index("ing = ingest_document(")
    assert idx_prior < idx_ingest, "get_accepted_quote_version must run BEFORE ingest_document()!"
