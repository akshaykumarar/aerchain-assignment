"""Phase 5 unit tests for read-only SQL guard and prose-number verification gate."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services.analyst_service import validate_readonly_sql, verify_prose_numbers


def test_validate_readonly_sql_allows_select_and_blocks_mutations() -> None:
    assert validate_readonly_sql("SELECT vendor_code FROM v_vendor_summary;") == "SELECT vendor_code FROM v_vendor_summary"
    assert validate_readonly_sql("WITH x AS (SELECT 1) SELECT * FROM x").startswith("WITH")

    for bad in [
        "DELETE FROM rfx",
        "UPDATE normalized_values SET base_unit_inr = 0",
        "DROP TABLE decisions",
        "SELECT 1; DROP TABLE rfx",
        "INSERT INTO vendors (name) VALUES ('x')",
        "COPY rfx TO '/tmp/x'",
    ]:
        with pytest.raises(ValueError):
            validate_readonly_sql(bad)


def test_verify_prose_numbers_catches_hallucinated_figures() -> None:
    tool_outputs = [
        {"total_cost_inr": "38139660.00", "yoy_savings_inr": "1221930.00", "yoy_lines_count": 26},
    ]
    good_prose = "The qualified split totals ₹3.81 Cr (₹38,139,660), saving ₹12.22 L across 26 comparable lines."
    res_ok = verify_prose_numbers(good_prose, tool_outputs)
    assert res_ok["all_verified"] is True, f"Unexpected unverified: {res_ok}"

    bad_prose = "The qualified split totals ₹2.19 Cr saving ₹98.5 L on Line #14."
    res_bad = verify_prose_numbers(bad_prose, tool_outputs)
    assert res_bad["all_verified"] is False
    assert len(res_bad["unverified_numbers"]) == 2
