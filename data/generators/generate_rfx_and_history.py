"""Generate RFx specification, line items sheet, questionnaire, and last-year price file."""

from __future__ import annotations

import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from data.generators.spec import (
    LINES,
    QUESTIONS,
    RFX_META,
    VENDORS,
)

HEADER_FILL = PatternFill("solid", fgColor="010120")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
SUBTLE_FILL = PatternFill("solid", fgColor="EBEBEB")
THIN = Side(border_style="thin", color="CCCCCC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def generate_rfx_artifacts(out_dir: Path) -> None:
    """Write RFx metadata JSON, 30-line spec XLSX, questionnaire XLSX, and last-year price XLSX."""
    rfx_dir = out_dir / "rfx"
    rfx_dir.mkdir(parents=True, exist_ok=True)

    # 1. rfx_spec.json (clean RFx input — NOT ground truth)
    rfx_payload = {
        **RFX_META,
        "lines": [
            {
                "line_number": l.line_number,
                "item_code": l.item_code,
                "description": l.description,
                "ply": l.ply,
                "length_mm": str(l.length_mm),
                "width_mm": str(l.width_mm),
                "height_mm": str(l.height_mm),
                "flute_type": l.flute_type,
                "liner_gsms": list(l.liner_gsms),
                "flute_gsms": list(l.flute_gsms),
                "flute_codes": list(l.flute_codes),
                "gsm_label": l.gsm_label,
                "print_spec": l.print_spec,
                "is_printed": l.is_printed,
                "is_die_cut": l.is_die_cut,
                "annual_qty": l.annual_qty,
                "nominal_weight_kg": str(l.nominal_weight_kg) if l.nominal_weight_kg is not None else None,
                "uom": "piece",
                "notes": l.notes,
            }
            for l in LINES
        ],
        "questions": [
            {
                "q_num": q.q_num,
                "question_text": q.question_text,
                "category": q.category,
                "is_mandatory": q.is_mandatory,
                "requires_attachment": q.requires_attachment,
                "required_cert_type": q.required_cert_type,
                "expected_answer_type": q.expected_answer_type,
            }
            for q in QUESTIONS
        ],
        "vendors": [
            {
                "code": v.code,
                "name": v.name,
                "city": v.city,
                "state": v.state,
                "contact_name": v.contact_name,
                "email": v.email,
                "gstin": v.gstin,
            }
            for v in VENDORS.values()
        ],
    }
    (rfx_dir / "rfx_spec.json").write_text(json.dumps(rfx_payload, indent=2), encoding="utf-8")

    # 2. rfx_lines.xlsx
    wb = Workbook()
    ws = wb.active
    ws.title = "RFx Line Items"
    headers = [
        "Line #", "Item Code", "Description", "Ply", "L (mm)", "W (mm)", "H (mm)",
        "Flute", "GSM Spec", "Print Spec", "Die-Cut?", "Annual Qty (pcs)",
        "Nominal Wt (kg/pc)", "UOM", "Notes",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for l in LINES:
        ws.append([
            l.line_number, l.item_code, l.description, l.ply,
            int(l.length_mm), int(l.width_mm), int(l.height_mm),
            l.flute_type, l.gsm_label, l.print_spec, "Yes" if l.is_die_cut else "No",
            l.annual_qty, float(l.nominal_weight_kg) if l.nominal_weight_kg is not None else "",
            "piece", l.notes,
        ])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.border = BORDER
    _autosize(ws)
    wb.save(rfx_dir / "rfx_lines.xlsx")

    # 3. questionnaire.xlsx
    wb_q = Workbook()
    ws_q = wb_q.active
    ws_q.title = "Quality Questionnaire"
    q_headers = ["Q#", "Category", "Question", "Mandatory", "Attachment Required", "Certificate Type", "Expected Type"]
    ws_q.append(q_headers)
    for cell in ws_q[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    for q in QUESTIONS:
        ws_q.append([
            q.q_num, q.category, q.question_text,
            "Yes" if q.is_mandatory else "No",
            "Yes" if q.requires_attachment else "No",
            q.required_cert_type or "",
            q.expected_answer_type,
        ])
    for row in ws_q.iter_rows(min_row=2):
        for c in row:
            c.border = BORDER
    _autosize(ws_q)
    wb_q.save(rfx_dir / "questionnaire.xlsx")

    # 4. last_year_prices.xlsx (FY 2025-26 benchmark + vendor-specific Vendor E 7-ply rows)
    wb_ly = Workbook()
    ws_ly = wb_ly.active
    ws_ly.title = "FY25-26 Last Year Prices"
    ly_headers = [
        "Line #", "Item Code", "Description", "Scope", "Vendor Name",
        "FY25-26 Price (INR/pc, ex-GST)", "Original Unit", "Period", "Notes",
    ]
    ws_ly.append(ly_headers)
    for cell in ws_ly[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT

    for l in LINES:
        if l.last_year_benchmark_inr is not None:
            ws_ly.append([
                l.line_number, l.item_code, l.description, "Category Benchmark", "ALL",
                float(l.last_year_benchmark_inr), "per_piece", "FY2025-26", "Weighted average contract rate",
            ])
        if l.vendor_e_last_year_inr is not None:
            ws_ly.append([
                l.line_number, l.item_code, l.description, "Vendor-Specific", VENDORS["E"].name,
                float(l.vendor_e_last_year_inr), "per_piece", "FY2025-26", "Last PO rate — Vapi ex-works, ex-GST",
            ])
    for row in ws_ly.iter_rows(min_row=2):
        for c in row:
            c.border = BORDER
    _autosize(ws_ly)
    wb_ly.save(rfx_dir / "last_year_prices.xlsx")


def _autosize(ws) -> None:
    """Apply reasonable column widths for clean readability."""
    for col in ws.columns:
        max_len = 10
        col_letter = col[0].column_letter
        for cell in col:
            if cell.value is not None:
                max_len = max(max_len, min(52, len(str(cell.value)) + 2))
        ws.column_dimensions[col_letter].width = max_len
