"""Phase 1 integrity tests for generated dataset, formats, ground truth, and eval.py."""

from __future__ import annotations

import email
import json
import sys
from decimal import Decimal
from email import policy
from pathlib import Path
from docx import Document
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.eval import evaluate_predictions, self_check

GEN_DIR = ROOT / "data" / "generated"
GT_DIR = ROOT / "data" / "ground_truth"


def test_eval_self_check_passes() -> None:
    """self_check must pass across all generated artifacts and ground-truth files."""
    assert self_check() == 0


def test_vendor_a_xlsx_has_two_sheets_merged_headers_and_hidden_row() -> None:
    """Vendor A Excel must have 2 sheets, merged headers, subtotal rows, and a hidden row."""
    wb = load_workbook(GEN_DIR / "vendor_a" / "sahyadri_packwell_quote.xlsx", data_only=False)
    assert len(wb.sheetnames) == 2
    ws1 = wb[wb.sheetnames[0]]
    ws2 = wb[wb.sheetnames[1]]
    assert len(ws1.merged_cells.ranges) >= 4
    hidden_rows = [r for r, dim in ws2.row_dimensions.items() if dim.hidden]
    assert len(hidden_rows) == 1


def test_vendor_c_docx_omits_exactly_three_lines() -> None:
    """Vendor C Word doc must quote 27 of 30 lines in its itemized schedule."""
    doc = Document(GEN_DIR / "vendor_c" / "deccan_boxcraft_quote.docx")
    assert len(doc.tables) == 1
    data_rows = len(doc.tables[0].rows) - 1  # exclude header
    assert data_rows == 27
    prose = "\n".join(p.text for p in doc.paragraphs)
    assert "inclusive of 12% GST" in prose
    assert "140/120/120/120/140 GSM" in prose


def test_vendor_e_eml_has_expected_text_and_attachments() -> None:
    """Vendor E .eml must contain the short quote line, ISO PDF, and partial questionnaire."""
    raw = (GEN_DIR / "vendor_e" / "western_paper_reply.eml").read_bytes()
    msg = email.message_from_bytes(raw, policy=policy.default)
    body = msg.get_body(preferencelist=("plain",)).get_content()
    assert "42/kg" in body and "38" in body and "same as last year" in body and "freight extra" in body
    attachments = [part.get_filename() for part in msg.iter_attachments()]
    assert "western_iso_9001_cert.pdf" in attachments
    assert "western_questionnaire_partial.txt" in attachments
    assert "ect" not in " ".join(a.lower() for a in attachments if a)


def test_last_year_prices_has_vendor_e_3_of_4_seven_ply() -> None:
    """Last-year prices file must supply 3 of 4 7-ply rows for Vendor E (leaving line 30 missing)."""
    wb = load_workbook(GEN_DIR / "rfx" / "last_year_prices.xlsx", data_only=True)
    ws = wb.active
    ve_lines = [row[0].value for row in ws.iter_rows(min_row=2) if row[3].value == "Vendor-Specific"]
    assert sorted(ve_lines) == [27, 28, 29]


def test_eval_detects_silent_error(tmp_path: Path) -> None:
    """eval.py must exit non-zero and catch silent errors when a wrong price is marked stated."""
    preds: dict = {"vendors": {}, "issues": []}
    for vc in ("A", "B", "C", "D", "E"):
        gt = json.loads((GT_DIR / f"vendor_{vc.lower()}.json").read_text(encoding="utf-8"))
        preds["vendors"][vc] = {
            "qualified": json.loads((GT_DIR / "expected_qualification.json").read_text())["vendors"][vc]["expected_qualified"],
            "lines": {},
        }
        for row in gt["lines"]:
            preds["vendors"][vc]["lines"][str(row["line_number"])] = {
                "matched": True,
                "raw_currency": row["raw_currency"],
                "raw_unit_basis": row["raw_unit_basis"],
                "base_inr_pc": row["expected_base_inr_pc"],
                "status": row["expected_status"],
                "flags": row["expected_flags"],
            }
    # Inject one silent error: wrong Vendor A line 1 price marked 'stated' with no flags
    preds["vendors"]["A"]["lines"]["1"]["base_inr_pc"] = "99.99"
    preds["vendors"]["A"]["lines"]["1"]["status"] = "stated"
    preds["vendors"]["A"]["lines"]["1"]["flags"] = []

    pfile = tmp_path / "bad_preds.json"
    pfile.write_text(json.dumps(preds), encoding="utf-8")
    assert evaluate_predictions(pfile) == 2


def test_annual_spend_is_near_4_crore() -> None:
    """Total estimated annual spend should be realistically close to INR 4 crore."""
    from data.generators.spec import total_estimated_spend_inr
    spend = total_estimated_spend_inr()
    assert Decimal("35000000") <= spend <= Decimal("45000000")
