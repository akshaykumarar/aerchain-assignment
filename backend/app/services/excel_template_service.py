"""Org-standard vendor quotation Excel (.xlsx) template generator.

Generates a clean, professional 4-tab workbook synced to the live RFx:
1. Instructions       — submission rules, RFx ref, currency/tax/shipping guidance
2. Vendor Info & Terms — vendor origin location, shipping responsibility, lead time, credit, tolls/duties
3. Line Items Quote   — locked RFx specs + yellow editable vendor price/unit/freight/relative-rule cells
4. Questionnaire      — live RFx questionnaire with Yes/No/N/A data validation & proof ref column

All string values starting with Excel formula prefixes (=, +, -, @) are safely prefixed to prevent formula injection.
"""

from __future__ import annotations

import io
import json
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from backend.app.db.connection import get_conn

_SAFE_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in _SAFE_PREFIXES:
        return "'" + val
    return val


def build_standard_rfx_excel_template(rfx_id: UUID, actor: str = "buyer") -> tuple[bytes, str]:
    """Build org-standard vendor quotation .xlsx bytes and filename for an active RFx."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found.")
            cur.execute(
                """
                SELECT line_number, item_code, description, ply, length_mm, width_mm, height_mm,
                       flute_type, gsm_label, print_spec, nominal_weight_kg, annual_qty, uom, notes,
                       thickness_mm, dimension_spec
                FROM rfx_line_items
                WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL
                ORDER BY line_number ASC
                """,
                (rfx_id,),
            )
            lines = list(cur.fetchall())
            cur.execute(
                """
                SELECT q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type
                FROM questionnaire_questions
                WHERE rfx_id = %s AND deleted_at IS NULL
                ORDER BY q_num ASC
                """,
                (rfx_id,),
            )
            questions = list(cur.fetchall())

    rfx_num = int(rfx["rfx_number"])
    wb = Workbook()

    # Palette aligned with DESIGN.md
    dark_fill = PatternFill("solid", fgColor="010120")
    sub_fill = PatternFill("solid", fgColor="EBEBEB")
    input_fill = PatternFill("solid", fgColor="FFF9DB")
    mint_fill = PatternFill("solid", fgColor="C8F6F9")
    thin_side = Side(style="thin", color="D4D4D4")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    section_font = Font(name="Calibri", size=13, bold=True, color="010120")
    label_font = Font(name="Calibri", size=10, bold=True, color="111111")
    body_font = Font(name="Calibri", size=10, color="111111")
    muted_font = Font(name="Calibri", size=9, italic=True, color="555555")

    # ── Tab 1: Instructions ──────────────────────────────────────────────────
    ws_inst = wb.active
    ws_inst.title = "Instructions"
    ws_inst.sheet_view.showGridLines = False
    ws_inst.column_dimensions["A"].width = 28
    ws_inst.column_dimensions["B"].width = 76

    ws_inst["A1"] = f"RFx #{rfx_num} — Standard Vendor Quotation Template"
    ws_inst["A1"].font = Font(name="Calibri", size=16, bold=True, color="010120")
    ws_inst.merge_cells("A1:B1")
    ws_inst["A2"] = _safe(f"{rfx['title']} · {rfx['buyer_company']}")
    ws_inst["A2"].font = Font(name="Calibri", size=11, color="444444")
    ws_inst.merge_cells("A2:B2")

    inst_rows = [
        ("How to fill this workbook", "Complete ALL yellow-shaded input cells across 'Vendor Info & Terms', 'Line Items Quote', and 'Questionnaire'. Do not rename sheet tabs or delete columns."),
        ("Partial / Unquoted items", "Leave Unit Price BLANK for any SKU you are not quoting and write 'Not quoted' in Vendor Notes. Never enter 0 unless the item is genuinely free."),
        ("Relative pricing allowed", "If referencing prior pricing (e.g., '+10% vs last year', '-15% on plastics', '+5% on paper'), put the exact rule in the 'Relative Rule / Basis' column."),
        ("Currency & Unit Basis", "Specify exact currency (INR / USD / EUR) and unit basis (per_piece, per_100_pieces, per_1000_pieces, per_kg, per_bundle, per_box). Provide Pack Size if quoting per bundle/box."),
        ("Shipping, Location & Tolls", "State dispatch city/state/country, incoterm/shipping responsibility, freight rate, transit risk owner, and any interstate entry taxes, highway tolls, or customs duties."),
        ("Credit & Lead Time", "State standard production + shipping lead time (calendar days) and offered credit period (days from GRN/invoice)."),
        ("Buyer Delivery Location", f"{rfx.get('delivery_location') or 'See RFx terms'} ({rfx.get('buyer_state') or ''} {rfx.get('buyer_country') or 'IN'})".strip()),
        ("Expected Tax Treatment", rfx.get("tax_treatment") or "State clearly (e.g., GST 12% extra / inclusive)"),
        ("Expected Payment Terms", rfx.get("payment_terms") or "Net 30 days"),
        ("Attachments", "Attach valid copies of any required certificates/test reports referenced on the 'Questionnaire' tab."),
    ]
    row_idx = 4
    for label, text in inst_rows:
        ca = ws_inst.cell(row=row_idx, column=1, value=_safe(label))
        cb = ws_inst.cell(row=row_idx, column=2, value=_safe(text))
        ca.font = label_font
        ca.fill = sub_fill
        ca.border = border
        ca.alignment = Alignment(vertical="top", wrap_text=True)
        cb.font = body_font
        cb.border = border
        cb.alignment = Alignment(vertical="top", wrap_text=True)
        ws_inst.row_dimensions[row_idx].height = 30
        row_idx += 1

    # ── Tab 2: Vendor Info & Terms ───────────────────────────────────────────
    ws_terms = wb.create_sheet("Vendor Info & Terms")
    ws_terms.column_dimensions["A"].width = 34
    ws_terms.column_dimensions["B"].width = 36
    ws_terms.column_dimensions["C"].width = 48

    ws_terms.append(["Commercial / Logistics Field", "Vendor Entry (Fill Yellow)", "Guidance / Example"])
    for col in range(1, 4):
        cell = ws_terms.cell(row=1, column=col)
        cell.fill = dark_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")
        cell.border = border
    ws_terms.row_dimensions[1].height = 24

    term_fields = [
        ("Vendor Legal Name", "", "Registered company name"),
        ("Contact Name & Email", "", "Authorized signatory / sales contact"),
        ("GSTIN / Tax Registration", "", "Mandatory for Indian suppliers"),
        ("Dispatch Origin City", "", "e.g., Pune / Ahmedabad / Shenzhen"),
        ("Dispatch Origin State", "", "e.g., Maharashtra / Gujarat / Guangdong"),
        ("Dispatch Origin Country (ISO 2-letter)", "IN", "e.g., IN, CN, DE, US"),
        ("Quote Currency", "INR", "INR | USD | EUR"),
        ("Tax / GST Basis", "ex_tax", "ex_tax | inclusive"),
        ("Applicable Tax / GST Rate (%)", "", "e.g., 12 or 18"),
        ("Shipping Responsibility / Incoterm", "", "vendor_delivered | buyer_ex_works | fob_port | cif_port | shared"),
        ("Freight Basis & Rate", "", "e.g., Included FOR buyer plant, OR Extra Rs. 2.10/pc"),
        ("Transit Risk & Insurance Owner", "", "Vendor or Buyer"),
        ("Interstate / Customs / Tolls Applicable?", "", "Yes / No — list highway tolls, entry taxes, import duty %"),
        ("Estimated Toll / Duty % or Fixed INR", "", "e.g., 5% or Rs. 15,000 per shipment"),
        ("Standard Lead Time (calendar days)", "", "PO to delivery at buyer dock, e.g., 10"),
        ("Credit / Payment Terms (days)", "", "e.g., 30 (Net 30), 0 (Advance), 60 (Net 60)"),
        ("Quote Validity (days)", "", "e.g., 90"),
        ("Volume / Conditional Rebate Terms", "", "e.g., 4.5% rebate above USD 380,000 annual spend"),
        ("Category-Level Price Adjustments", "", "e.g., +5% paper products, -15% plastics, +10% packing tape"),
        ("General Notes / Exclusions", "", "Any assumptions, MOQ rules, die/tooling fees, or exclusions"),
    ]
    for r_i, (fld, default, guide) in enumerate(term_fields, start=2):
        c1 = ws_terms.cell(row=r_i, column=1, value=_safe(fld))
        c2 = ws_terms.cell(row=r_i, column=2, value=_safe(default))
        c3 = ws_terms.cell(row=r_i, column=3, value=_safe(guide))
        c1.font, c1.fill, c1.border = label_font, sub_fill, border
        c2.font, c2.fill, c2.border = body_font, input_fill, border
        c3.font, c3.border = muted_font, border
        ws_terms.row_dimensions[r_i].height = 22

    # ── Tab 3: Line Items Quote ──────────────────────────────────────────────
    ws_lines = wb.create_sheet("Line Items Quote")
    headers = [
        "Line #", "Item Code", "Description", "Ply", "L×W×H (mm)", "Flute", "GSM Spec",
        "Print Spec", "Nominal Wt (kg)", "Annual Qty", "UOM",
        "Unit Price (Enter)", "Currency", "Unit Basis", "Pack Size (if box/bundle)",
        "Freight / Unit (INR)", "Tax Basis", "Lead Time (days)", "Relative Rule / Basis", "Vendor Notes / Deviations",
    ]
    ws_lines.append(headers)
    for col_i in range(1, len(headers) + 1):
        c = ws_lines.cell(row=1, column=col_i)
        c.fill = dark_fill if col_i <= 11 else PatternFill("solid", fgColor="1E3A5F")
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws_lines.row_dimensions[1].height = 30
    ws_lines.freeze_panes = "D2"

    for r_i, ln in enumerate(lines, start=2):
        if ln.get("length_mm") is not None and ln.get("width_mm") is not None and ln.get("height_mm") is not None:
            dims = f"{ln['length_mm']}×{ln['width_mm']}×{ln['height_mm']} mm"
        elif ln.get("dimension_spec"):
            dims = str(ln["dimension_spec"])
        elif ln.get("thickness_mm") is not None:
            dims = f"{ln['thickness_mm']} mm thickness"
        else:
            dims = ""
        uom_val = str(ln.get("uom") or "piece")
        default_basis = f"per_{uom_val}" if uom_val in ("piece", "kg", "bundle", "roll", "box", "pack") else "per_piece"
        fixed_vals = [
            ln["line_number"], _safe(ln["item_code"]), _safe(ln["description"]), ln["ply"] if ln.get("ply") is not None else "",
            _safe(dims), _safe(ln.get("flute_type") or ""), _safe(ln.get("gsm_label") or ""),
            _safe(ln.get("print_spec") or ""),
            float(ln["nominal_weight_kg"]) if ln.get("nominal_weight_kg") is not None else "",
            float(ln["annual_qty"]) if ln.get("annual_qty") is not None else "",
            _safe(uom_val),
        ]
        input_vals = ["", "INR", default_basis, "", "", "ex_tax", "", "", ""]
        for c_i, val in enumerate(fixed_vals + input_vals, start=1):
            cell = ws_lines.cell(row=r_i, column=c_i, value=val)
            cell.font = body_font
            cell.border = border
            cell.fill = sub_fill if c_i <= 11 else input_fill
            cell.alignment = Alignment(vertical="center", wrap_text=(c_i in (3, 20)))
        ws_lines.row_dimensions[r_i].height = 20

    # Dropdown validations for Unit Basis & Currency & Tax Basis
    if lines:
        last_r = len(lines) + 1
        dv_cur = DataValidation(type="list", formula1='"INR,USD,EUR"', allow_blank=True)
        dv_unit = DataValidation(type="list", formula1='"per_piece,per_100_pieces,per_1000_pieces,per_kg,per_bundle,per_box,per_pack"', allow_blank=True)
        dv_tax = DataValidation(type="list", formula1='"ex_tax,inclusive"', allow_blank=True)
        ws_lines.add_data_validation(dv_cur)
        ws_lines.add_data_validation(dv_unit)
        ws_lines.add_data_validation(dv_tax)
        dv_cur.add(f"M2:M{last_r}")
        dv_unit.add(f"N2:N{last_r}")
        dv_tax.add(f"Q2:Q{last_r}")

    widths = [7, 14, 34, 6, 16, 8, 16, 14, 14, 12, 8, 15, 10, 16, 14, 15, 11, 13, 22, 26]
    for idx, w in enumerate(widths, start=1):
        ws_lines.column_dimensions[get_column_letter(idx)].width = w

    # ── Tab 4: Questionnaire ─────────────────────────────────────────────────
    ws_q = wb.create_sheet("Questionnaire")
    q_headers = ["Q#", "Category", "Question", "Mandatory?", "Proof Required?", "Your Answer (Fill Yellow)", "Attachment Filename / Ref", "Comments"]
    ws_q.append(q_headers)
    for col_i in range(1, len(q_headers) + 1):
        c = ws_q.cell(row=1, column=col_i)
        c.fill = dark_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws_q.row_dimensions[1].height = 26

    if not questions:
        ws_q.append(["-", "Info", "No questionnaire items configured for this RFx.", "No", "No", "", "", ""])
    else:
        for r_i, q in enumerate(questions, start=2):
            vals = [
                f"Q{q['q_num']}",
                _safe(q["category"]),
                _safe(q["question_text"]),
                "YES (Mandatory)" if q["is_mandatory"] else "Optional",
                f"YES ({q['required_cert_type'] or 'Attachment'})" if q["requires_attachment"] else "No",
                "", "", "",
            ]
            for c_i, val in enumerate(vals, start=1):
                cell = ws_q.cell(row=r_i, column=c_i, value=val)
                cell.font = label_font if c_i == 4 and q["is_mandatory"] else body_font
                cell.border = border
                if c_i == 4 and q["is_mandatory"]:
                    cell.fill = mint_fill
                elif c_i >= 6:
                    cell.fill = input_fill
                else:
                    cell.fill = sub_fill
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            ws_q.row_dimensions[r_i].height = 36

    q_widths = [6, 24, 54, 17, 20, 24, 24, 26]
    for idx, w in enumerate(q_widths, start=1):
        ws_q.column_dimensions[get_column_letter(idx)].width = w

    # Persist download audit event
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, 'template_downloaded', %s, 'Downloaded standard org vendor Excel template', %s::jsonb)
                """,
                (rfx_id, rfx_num, rfx_id, actor, json.dumps({"line_count": len(lines), "question_count": len(questions)})),
            )

    buf = io.BytesIO()
    wb.save(buf)
    filename = f"RFx-{rfx_num}-Vendor-Quote-Template.xlsx"
    return buf.getvalue(), filename
