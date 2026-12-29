"""Generate all five vendor quotation files in distinct, realistic formats."""

from __future__ import annotations

from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from data.generators.spec import LINES, RFX_META, VENDORS, compute_vendor_quotes

THIN = Side(border_style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def generate_vendor_a_xlsx(out_dir: Path, quotes: dict) -> Path:
    """Vendor A: Own-layout 2-sheet Excel, merged headers, subtotal rows, hidden row, per 100 pcs."""
    vdir = out_dir / "vendor_a"
    vdir.mkdir(parents=True, exist_ok=True)
    path = vdir / "sahyadri_packwell_quote.xlsx"

    wb = Workbook()

    # Sheet 1: Master Cartons (5 & 7 ply)
    ws1 = wb.active
    ws1.title = "Master Cartons - 5&7 Ply"
    ws1.merge_cells("A1:H1")
    ws1["A1"] = f"{VENDORS['A'].name.upper()} — COMMERCIAL QUOTATION (FY 2026-27)"
    ws1["A1"].font = Font(bold=True, size=14, color="FFFFFF")
    ws1["A1"].fill = PatternFill("solid", fgColor="1E3A5F")
    ws1["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws1.row_dimensions[1].height = 28

    ws1.merge_cells("A2:H2")
    ws1["A2"] = "Ref: SP/Q/2026-114 | Delivery: FOR Chakan MIDC Plant, Pune (Freight Included) | GST 12% Extra | Payment: Net 45 days | Validity: 90 days"
    ws1["A2"].font = Font(italic=True, size=9, color="333333")
    ws1["A2"].fill = PatternFill("solid", fgColor="E8EEF5")
    ws1["A2"].alignment = Alignment(horizontal="center")

    ws1.merge_cells("A3:F3")
    ws1["A3"] = "CARTON SPECIFICATION (OWN FORMAT)"
    ws1["A3"].font = Font(bold=True, size=9)
    ws1["A3"].fill = PatternFill("solid", fgColor="D9E2EC")
    ws1["A3"].alignment = Alignment(horizontal="center")
    ws1.merge_cells("G3:H3")
    ws1["G3"] = "RATE BASIS: INR PER 100 PCS"
    ws1["G3"].font = Font(bold=True, size=9, color="8C1D18")
    ws1["G3"].fill = PatternFill("solid", fgColor="FCE8E6")
    ws1["G3"].alignment = Alignment(horizontal="center")

    ws1.append(["Our Ref", "Carton Description", "Ply / Flute", "Dimensions (mm)", "Kraft Spec (GSM)", "Annual Qty", "Rate / 100 Pcs (INR)", "Est. Annual Value (INR)"])
    for c in ws1[4]:
        c.font = Font(bold=True, size=9)
        c.fill = PatternFill("solid", fgColor="F2F4F7")
        c.border = BORDER
        c.alignment = Alignment(horizontal="center", wrap_text=True)

    row_idx = 5
    start_5 = row_idx
    for l in LINES:
        if l.ply == 5:
            q = quotes["A"][l.line_number]
            ws1.append([
                f"SP-{l.line_number:03d}", l.description, f"{l.ply}-Ply {l.flute_type}",
                l.size_label, l.gsm_label, l.annual_qty, float(q["raw_price_str"]),
                f"=F{row_idx}*G{row_idx}/100",
            ])
            for c in ws1[row_idx]:
                c.border = BORDER
            ws1.cell(row=row_idx, column=7).number_format = "#,##0.00"
            ws1.cell(row=row_idx, column=8).number_format = "#,##0.00"
            row_idx += 1

    # Subtotal row for 5-ply
    ws1.merge_cells(f"A{row_idx}:E{row_idx}")
    ws1[f"A{row_idx}"] = "SUBTOTAL — 5-PLY MASTER CARTONS"
    ws1[f"A{row_idx}"].font = Font(bold=True)
    ws1[f"F{row_idx}"] = f"=SUM(F{start_5}:F{row_idx-1})"
    ws1[f"H{row_idx}"] = f"=SUM(H{start_5}:H{row_idx-1})"
    for col in range(1, 9):
        cell = ws1.cell(row=row_idx, column=col)
        cell.fill = PatternFill("solid", fgColor="EBEBEB")
        cell.font = Font(bold=True)
        cell.border = BORDER
    row_idx += 1

    start_7 = row_idx
    for l in LINES:
        if l.ply == 7:
            q = quotes["A"][l.line_number]
            ws1.append([
                f"SP-{l.line_number:03d}", l.description, f"{l.ply}-Ply {l.flute_type}",
                l.size_label, l.gsm_label, l.annual_qty, float(q["raw_price_str"]),
                f"=F{row_idx}*G{row_idx}/100",
            ])
            for c in ws1[row_idx]:
                c.border = BORDER
            ws1.cell(row=row_idx, column=7).number_format = "#,##0.00"
            ws1.cell(row=row_idx, column=8).number_format = "#,##0.00"
            row_idx += 1

    ws1.merge_cells(f"A{row_idx}:E{row_idx}")
    ws1[f"A{row_idx}"] = "SUBTOTAL — 7-PLY HEAVY DUTY CARTONS"
    ws1[f"F{row_idx}"] = f"=SUM(F{start_7}:F{row_idx-1})"
    ws1[f"H{row_idx}"] = f"=SUM(H{start_7}:H{row_idx-1})"
    for col in range(1, 9):
        cell = ws1.cell(row=row_idx, column=col)
        cell.fill = PatternFill("solid", fgColor="EBEBEB")
        cell.font = Font(bold=True)
        cell.border = BORDER
    row_idx += 2

    ws1.merge_cells(f"A{row_idx}:H{row_idx}")
    ws1[f"A{row_idx}"] = "Note: MOQ 500 pcs per SKU per dispatch. Lead time 6 working days from PO release. Prices exclude 12% GST (HSN 48191010)."
    ws1[f"A{row_idx}"].font = Font(italic=True, size=9, color="555555")

    for col, w in zip("ABCDEFGH", [11, 38, 13, 18, 22, 13, 19, 21]):
        ws1.column_dimensions[col].width = w

    # Sheet 2: Inner & Small (3-ply) with DIFFERENT column order & 1 hidden draft row
    ws2 = wb.create_sheet("Inner & Small - 3 Ply")
    ws2.merge_cells("A1:G1")
    ws2["A1"] = "3-PLY INNER BOXES & DISPLAY TRAYS — PRICE LIST (INR / 100 PCS)"
    ws2["A1"].font = Font(bold=True, size=12, color="FFFFFF")
    ws2["A1"].fill = PatternFill("solid", fgColor="1E3A5F")
    ws2["A1"].alignment = Alignment(horizontal="center")

    # Different column layout!
    ws2.append(["Price per 100 Nos (Ex-GST)", "Print", "Qty/Yr", "Size LxWxH (mm)", "Item Name", "Board / GSM", "Vendor Code"])
    for c in ws2[2]:
        c.font = Font(bold=True, size=9)
        c.fill = PatternFill("solid", fgColor="F2F4F7")
        c.border = BORDER

    r2 = 3
    for l in LINES:
        if l.ply == 3:
            q = quotes["A"][l.line_number]
            ws2.append([
                float(q["raw_price_str"]), l.print_spec, l.annual_qty,
                l.size_label, l.description, f"3-Ply {l.flute_type} ({l.gsm_label})",
                f"SP-{l.line_number:03d}",
            ])
            for c in ws2[r2]:
                c.border = BORDER
            ws2.cell(row=r2, column=1).number_format = "#,##0.00"
            r2 += 1

    # Hidden draft/superseded note row (extraction must note hidden rows, not double-count!)
    ws2.append([9999.00, "OLD DRAFT - IGNORE", 0, "N/A", "Superseded internal template row", "DO NOT QUOTE", "DRAFT-OLD"])
    ws2.row_dimensions[r2].hidden = True
    r2 += 1

    ws2.merge_cells(f"A{r2}:G{r2}")
    ws2[f"A{r2}"] = "SUBTOTAL CHECK — 12 items listed. FOR Chakan Plant (freight included). GST 12% extra."
    ws2[f"A{r2}"].fill = PatternFill("solid", fgColor="EBEBEB")
    ws2[f"A{r2}"].font = Font(bold=True, size=9)

    for col, w in zip("ABCDEFG", [24, 16, 12, 18, 36, 24, 13]):
        ws2.column_dimensions[col].width = w

    wb.save(path)
    return path


def generate_vendor_b_pdf(out_dir: Path, quotes: dict) -> Path:
    """Vendor B: Letterhead PDF in USD/piece, conditional 4.5% volume discount in footnote."""
    vdir = out_dir / "vendor_b"
    vdir.mkdir(parents=True, exist_ok=True)
    path = vdir / "apex_corrugators_quote.pdf"

    doc = SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=14 * mm, rightMargin=14 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{VENDORS['B'].name}</b>", ParagraphStyle("lh", fontSize=16, leading=21, textColor=colors.HexColor("#0B2545"), spaceAfter=4)),
        Paragraph("Plot 14, Phase IV, Vatva GIDC, Ahmedabad 382445, Gujarat  |  GSTIN: 24AAACA9134K1Z9  |  exports@apexcorrugators.example.com", ParagraphStyle("addr", fontSize=7.8, leading=10.5, textColor=colors.HexColor("#555555"), spaceAfter=7)),
        Paragraph("<b>COMMERCIAL QUOTATION  ·  REF: APEX/EXP/2026-089  ·  DATE: 16 Oct 2026</b>", ParagraphStyle("ref", fontSize=9.5, leading=13, textColor=colors.black, spaceAfter=4)),
        Paragraph(f"To: {RFX_META['buyer_company']}, Chakan MIDC, Pune  |  Against: {RFX_META['rfx_code']}", ParagraphStyle("to", fontSize=8.5, leading=11.5, spaceAfter=6)),
        Paragraph("All unit rates below are quoted in <b>US Dollars (USD) per single piece</b>, exclusive of GST and freight. Please refer carefully to Footnotes 1–4 at the bottom of Page 2.", ParagraphStyle("intro", fontSize=8.5, leading=11.5, spaceAfter=6)),
    ]

    data = [["#", "Item Description", "Spec (Ply/Flute/GSM)", "Size (mm)", "Annual Qty", "Unit Rate\n(USD/pc)*"]]
    for l in LINES:
        q = quotes["B"][l.line_number]
        data.append([
            str(l.line_number),
            Paragraph(l.description, ParagraphStyle("d", fontSize=7.5, leading=9.5)),
            Paragraph(f"{l.ply}P {l.flute_type} · {l.gsm_label}", ParagraphStyle("s", fontSize=7.2, leading=9)),
            f"{int(l.length_mm)}×{int(l.width_mm)}×{int(l.height_mm)}",
            f"{l.annual_qty:,}",
            q["raw_price_str"],
        ])

    t = Table(data, colWidths=[8 * mm, 58 * mm, 42 * mm, 26 * mm, 21 * mm, 27 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B2545")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, 0), 7.8),
        ("FONTSIZE", (0, 1), (-1, -1), 7.5),
        ("ALIGN", (4, 1), (5, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
        ("PADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t)
    story.append(Spacer(1, 6 * mm))

    fn_style = ParagraphStyle("fn", fontSize=7.6, leading=10.5, textColor=colors.HexColor("#333333"), spaceAfter=2.5)
    story.append(Paragraph("<b>Commercial Footnotes &amp; Conditions:</b>", ParagraphStyle("fnh", fontSize=8.5, spaceAfter=3)))
    story.append(Paragraph("<b>*1. Currency &amp; Validity:</b> Quoted strictly in USD per piece; invoice settlement in INR at prevailing bank TT selling rate on invoice date (or mutually locked rate). Quote valid for 60 days from date of issue.", fn_style))
    story.append(Paragraph("<b>2. Conditional Volume Rebate:</b> A <b>4.5% volume rebate</b> applies to all lines <u>ONLY if</u> the total annual awarded PO value to Apex Corrugators exceeds <b>USD 380,000</b> under a single rate contract. Split awards below USD 380,000 do not qualify for any rebate.", fn_style))
    story.append(Paragraph("<b>3. Freight &amp; Tax Basis:</b> Prices are <b>Ex-Works Ahmedabad (FOB Factory)</b>. Freight and transit insurance to Chakan MIDC, Pune are strictly to buyer's account (freight extra at actuals — no fixed rate quoted). <b>GST @ 12% extra</b> as applicable under HSN 48191010.", fn_style))
    story.append(Paragraph("<b>4. Payment, Lead Time &amp; Quality Docs:</b> Payment Net 30 days from dispatch. Standard lead time 10 working days. MOQ 1,000 pcs per SKU. ISO 9001:2015 certificate attached; NABL ECT report referenced in questionnaire Q3.", fn_style))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph("For <b>Apex Corrugators Export Pvt. Ltd.</b> — Meera Shah, General Manager (Export &amp; Key Accounts)", ParagraphStyle("sig", fontSize=8.5)))

    doc.build(story)
    return path


def generate_vendor_c_docx(out_dir: Path, quotes: dict) -> Path:
    """Vendor C: Word doc with commercials in prose, 27/30 lines, stated & unstated bundles, GSM downgrade."""
    vdir = out_dir / "vendor_c"
    vdir.mkdir(parents=True, exist_ok=True)
    path = vdir / "deccan_boxcraft_quote.docx"

    doc = Document()
    title = doc.add_heading(f"{VENDORS['C'].name}", level=1)
    title.runs[0].font.color.rgb = RGBColor(0x11, 0x11, 0x11)
    doc.add_paragraph("Ambad MIDC, Nashik, Maharashtra  |  GSTIN: 27AAFFD6720R1Z2  |  quotes@deccanboxcraft.example.com")
    doc.add_paragraph(f"Proposal Ref: DB/FY27/44  |  Date: 18 October 2026  |  Against: {RFX_META['rfx_code']}")

    doc.add_heading("Commercial Terms & Basis of Offer", level=2)
    doc.add_paragraph(
        "Thank you for inviting Deccan Boxcraft LLP to participate in your FY 2026–27 corrugated packaging contract. "
        "Please note the commercial terms governing our offer carefully, as all prices in the schedule below are "
        "quoted inclusive of 12% GST (HSN 48191010). Prices are quoted on an ex-factory Nashik basis — freight "
        "and unloading charges from our Ambad MIDC plant to Chakan MIDC, Pune will be extra at actual transporter "
        "bills (no fixed freight amount is committed in this proposal)."
    )
    doc.add_paragraph(
        "Payment terms are Net 30 days from date of invoice, with a quotation validity of 60 days and a standard "
        "replenishment lead time of 7 working days. Note on packaging units: select fast-moving lines are quoted "
        "per bundle where stated in the Unit column below; for Line 1 (Bath Soap Inner Caddy) and Line 2 (Biscuit "
        "Family Pack Tray) each bundle contains 25 pieces, and for Line 13 (Edible Oil Bottle Master) and Line 16 "
        "(Tomato Ketchup Bottle Shipper) each bundle contains 20 pieces. Lines 6 and 17 are quoted at our standard "
        "bundle packing rate without specifying bundle count in the table — kindly confirm pack size prior to PO."
    )
    doc.add_paragraph(
        "Exclusions & Specification Note: We are currently NOT quoting for Line 14 (Detergent Powder Master 1kg x 20), "
        "Line 22 (Shampoo Bottle Master 340ml x 24), and Line 29 (Detergent Bulk Sack Shipper 25kg) due to tooling "
        "capacity constraints in Q1–Q2. Additionally, for Line 18 (Dishwash Gel Bottle Master 500ml x 24), our price "
        "assumes 140/120/120/120/140 GSM kraft paper in place of the RFx-specified 150/120/120/120/150 GSM due to "
        "mill lead time."
    )

    doc.add_heading("Itemized Price Schedule (27 of 30 Lines Quoted — INR, GST 12% Inclusive)", level=2)
    table = doc.add_table(rows=1, cols=6)
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    for idx, text in enumerate(["Line #", "Carton Description", "Ply / Size", "Quoted Price (INR)", "Unit Basis", "Remarks"]):
        hdr[idx].text = text
        hdr[idx].paragraphs[0].runs[0].font.bold = True
        hdr[idx].paragraphs[0].runs[0].font.size = Pt(8.5)

    for l in LINES:
        q = quotes["C"][l.line_number]
        if q.get("missing"):
            continue
        row = table.add_row().cells
        row[0].text = str(l.line_number)
        row[1].text = f"{l.description} ({l.gsm_label})"
        row[2].text = f"{l.ply}P · {l.size_label}"
        row[3].text = q["raw_price_str"]
        if q["raw_unit_basis"] == "per_bundle" and q["pack_size"] is not None:
            row[4].text = f"per bundle of {q['pack_size']} pcs"
        elif q["raw_unit_basis"] == "per_bundle":
            row[4].text = "per bundle"
        else:
            row[4].text = "per piece"
        remark = ""
        if l.line_number == 18:
            remark = "Alt spec: 140/120/120/120/140 GSM"
        elif q["raw_unit_basis"] == "per_bundle" and q["pack_size"] is None:
            remark = "Standard bundle"
        row[5].text = remark
        for c in row:
            for p in c.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(8)

    doc.add_paragraph("")
    p_sig = doc.add_paragraph("Warm regards,\nSandeep Joshi — Partner, Deccan Boxcraft LLP")
    p_sig.runs[0].font.size = Pt(9.5)
    doc.save(path)
    return path


def generate_vendor_d_rate_card(out_dir: Path) -> tuple[Path, Path]:
    """Vendor D: Clean printable rate card (PDF + HTML) for real angled phone photo capture.

    We intentionally DO NOT simulate a fake phone photo.
    """
    vdir = out_dir / "vendor_d"
    vdir.mkdir(parents=True, exist_ok=True)
    pdf_path = vdir / "rate_card_printable.pdf"
    html_path = vdir / "rate_card_printable.html"
    readme_path = vdir / "README_PHOTO.md"

    # 1. Printable PDF (classic Indian printed workshop rate card)
    doc = SimpleDocTemplate(
        str(pdf_path), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("<b>SHREE GANESH KRAFT &amp; CARTONS</b>", ParagraphStyle("t", fontSize=20, leading=26, alignment=1, textColor=colors.HexColor("#1B1F3B"), spaceAfter=6)),
        Paragraph("Mfrs. of 3, 5 &amp; 7-Ply Corrugated Boxes, Die-Cut Trays &amp; Export Shippers", ParagraphStyle("s1", fontSize=10, leading=14, alignment=1, spaceAfter=2)),
        Paragraph("Plot S-48, Bhosari MIDC, Pune 411026  |  Ph: 020-2711-0000  |  GSTIN: 27ACJFS2390B1Z8", ParagraphStyle("s2", fontSize=9, leading=13, alignment=1, textColor=colors.HexColor("#444444"), spaceAfter=10)),
        Paragraph("<b>STANDARD ANNUAL CONTRACT RATE CARD — FY 2026–27 (PER KG BASIS)</b>", ParagraphStyle("rc", fontSize=11.5, leading=16, alignment=1, textColor=colors.HexColor("#8C1D18"), spaceAfter=3)),
        Paragraph("Ref: SGKC/RC/26-27/09   ·   Date: 19 Oct 2026   ·   Against: RFX-2026-CORR-01", ParagraphStyle("meta", fontSize=9, leading=13, alignment=1, spaceAfter=12)),
    ]

    rate_table = Table(
        [
            ["Corrugated Board Type", "Unprinted Rate\n(INR per kg)", "Printed Rate (Flexo)\n(INR per kg)", "Remarks"],
            ["3-Ply (E / B / C Flute)", "Rs. 39.50 / kg", "Rs. 42.00 / kg", "1- or 2-Color Flexo"],
            ["5-Ply (BC Double Wall)", "Rs. 45.00 / kg", "Rs. 48.50 / kg", "Standard Kraft Liners"],
            ["7-Ply (BCE Triple Wall)", "Rs. 51.50 / kg", "Rs. 54.50 / kg", "Export / Heavy-Duty"],
        ],
        colWidths=[54 * mm, 36 * mm, 40 * mm, 44 * mm],
    )
    rate_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B1F3B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 10),
        ("FONTSIZE", (0, 1), (-1, -1), 11.5),
        ("ALIGN", (1, 1), (2, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 1.0, colors.HexColor("#333333")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFDF7"), colors.HexColor("#F5F2E9")]),
        ("PADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(rate_table)
    story.append(Spacer(1, 10 * mm))

    terms = Table(
        [
            ["TERMS & CONDITIONS", ""],
            ["Surcharge — Die-Cut / Partitions", "Add Rs. 3.50 / kg over base ply rate above."],
            ["Taxes (GST)", "12% GST extra as applicable (HSN 48191010)."],
            ["Freight (Bhosari to Chakan MIDC)", "Rs. 0.85 per piece flat delivery charge within Pune MIDC."],
            ["Minimum Order Quantity (MOQ)", "250 boxes per SKU per call-off."],
            ["Payment Terms", "Net 45 days from GRN."],
            ["Lead Time", "5 working days from PO."],
            ["Quote Validity", "45 days from date of rate card."],
            ["Quality Compliance", "ISO 9001:2015 & NABL ECT lab reports enclosed."],
        ],
        colWidths=[65 * mm, 109 * mm],
    )
    terms.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#E6E0D0")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.7, colors.HexColor("#777777")),
        ("PADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(terms)
    story.append(Spacer(1, 14 * mm))
    story.append(Paragraph("<b>For Shree Ganesh Kraft &amp; Cartons</b>", ParagraphStyle("sig1", fontSize=10, alignment=2)))
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("Vikram Patil  ·  Proprietor (Stamp &amp; Sign)", ParagraphStyle("sig2", fontSize=9.5, alignment=2, textColor=colors.HexColor("#444444"))))
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("<font size=8 color='#666666'><i>Footnote: Rates apply to actual finished box weight or mutually agreed nominal carton weight. 7-ply 2-color printed export boxes follow the 7-ply Printed rate of Rs. 54.50/kg.</i></font>", styles["Normal"]))

    def _draw_card_border(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#FDFBF4"))
        canvas.rect(0, 0, A4[0], A4[1], fill=1, stroke=0)
        canvas.setStrokeColor(colors.HexColor("#1B1F3B"))
        canvas.setLineWidth(2.2)
        canvas.rect(11 * mm, 11 * mm, A4[0] - 22 * mm, A4[1] - 22 * mm)
        canvas.setLineWidth(0.6)
        canvas.rect(13 * mm, 13 * mm, A4[0] - 26 * mm, A4[1] - 26 * mm)
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_card_border, onLaterPages=_draw_card_border)

    # 2. Printable HTML (easy to print cleanly from browser too)
    html = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Shree Ganesh Kraft &amp; Cartons — Rate Card</title>
<style>
  body { font-family: Georgia, serif; background: #eee; padding: 24px; }
  .sheet { max-width: 720px; margin: auto; background: #fdfbf4; border: 3px double #1b1f3b; padding: 36px; }
  h1 { text-align: center; color: #1b1f3b; margin: 0 0 6px; letter-spacing: 0.5px; }
  .sub { text-align: center; font-size: 13px; color: #444; margin: 2px 0; }
  .banner { text-align: center; color: #8c1d18; font-weight: bold; margin: 20px 0 6px; font-size: 16px; }
  table { width: 100%; border-collapse: collapse; margin: 18px 0; }
  th { background: #1b1f3b; color: #fff; padding: 10px; border: 1px solid #333; }
  td { padding: 10px; border: 1px solid #555; font-size: 15px; }
  td.num { text-align: center; font-weight: bold; }
  .terms td:first-child { font-weight: bold; width: 40%; background: #f3efe4; }
  .sig { text-align: right; margin-top: 36px; font-size: 14px; }
  .fn { font-size: 11px; color: #555; margin-top: 24px; border-top: 1px solid #ccc; padding-top: 8px; }
  @media print { body { background: #fff; padding: 0; } .sheet { border: 3px double #1b1f3b; } }
</style>
</head>
<body>
<div class="sheet">
  <h1>SHREE GANESH KRAFT &amp; CARTONS</h1>
  <div class="sub">Mfrs. of 3, 5 &amp; 7-Ply Corrugated Boxes, Die-Cut Trays &amp; Export Shippers</div>
  <div class="sub">Plot S-48, Bhosari MIDC, Pune 411026 | GSTIN: 27ACJFS2390B1Z8</div>
  <div class="banner">STANDARD ANNUAL CONTRACT RATE CARD — FY 2026–27 (PER KG BASIS)</div>
  <div class="sub">Ref: SGKC/RC/26-27/09 · Date: 19 Oct 2026 · Against: RFX-2026-CORR-01</div>
  <table>
    <tr><th>Corrugated Board Type</th><th>Unprinted (INR/kg)</th><th>Printed Flexo (INR/kg)</th><th>Remarks</th></tr>
    <tr><td>3-Ply (E / B / C Flute)</td><td class="num">₹39.50 / kg</td><td class="num">₹42.00 / kg</td><td>1- or 2-Color Flexo</td></tr>
    <tr><td>5-Ply (BC Double Wall)</td><td class="num">₹45.00 / kg</td><td class="num">₹48.50 / kg</td><td>Standard Kraft Liners</td></tr>
    <tr><td>7-Ply (BCE Triple Wall)</td><td class="num">₹51.50 / kg</td><td class="num">₹54.50 / kg</td><td>Export / Heavy-Duty</td></tr>
  </table>
  <table class="terms">
    <tr><td>Surcharge — Die-Cut / Partitions</td><td>Add ₹3.50 / kg over base ply rate above.</td></tr>
    <tr><td>Taxes (GST)</td><td>12% GST extra as applicable (HSN 48191010).</td></tr>
    <tr><td>Freight (Bhosari → Chakan MIDC)</td><td>₹0.85 per piece flat delivery charge within Pune MIDC.</td></tr>
    <tr><td>Minimum Order Quantity (MOQ)</td><td>250 boxes per SKU per call-off.</td></tr>
    <tr><td>Payment Terms</td><td>Net 45 days from GRN.</td></tr>
    <tr><td>Lead Time</td><td>5 working days from PO.</td></tr>
    <tr><td>Quote Validity</td><td>45 days from date of rate card.</td></tr>
    <tr><td>Quality Compliance</td><td>ISO 9001:2015 &amp; NABL ECT lab reports enclosed.</td></tr>
  </table>
  <div class="sig"><b>For Shree Ganesh Kraft &amp; Cartons</b><br/><br/>Vikram Patil · Proprietor</div>
  <div class="fn">Footnote: Rates apply to actual finished box weight or mutually agreed nominal carton weight. 7-ply 2-color printed export boxes follow the 7-ply Printed rate of ₹54.50/kg.</div>
</div>
</body>
</html>
"""
    html_path.write_text(html, encoding="utf-8")

    # 3. Clear human photo capture instructions
    readme_path.write_text(
        "# Vendor D — Real Phone Photo Capture Instructions\n\n"
        "Per `.agents/skills/demo-dataset/SKILL.md`, we do **not** simulate an angled phone photo.\n\n"
        "1. Open `rate_card_printable.pdf` (or `rate_card_printable.html`) and print 1 copy on A4 paper.\n"
        "2. Place it on a desk under normal indoor lighting and take a **phone photo at a slight angle** (10°–25° tilt).\n"
        "3. Save the photo right here as `vendor_d_rate_card_photo.jpg` (or `.png`).\n\n"
        "`rate_card_printable.pdf` is retained strictly as the clean ground-truth reference document.\n",
        encoding="utf-8",
    )
    return pdf_path, html_path


def generate_vendor_e_eml(out_dir: Path) -> Path:
    """Vendor E: Short plain-text email with MIME attachments (partial questionnaire + valid ISO; ECT promised)."""
    vdir = out_dir / "vendor_e"
    vdir.mkdir(parents=True, exist_ok=True)
    path = vdir / "western_paper_reply.eml"

    # Partial questionnaire text (missing Q6, Q9, Q10; ECT promised "next week")
    q_txt = (
        "Western Paper Packaging Co. — Questionnaire Reply (Partial)\n"
        "Ref: RFX-2026-CORR-01\n\n"
        "Q1 (ISO 9001:2015): Yes, valid till 31 Jan 2028. Certificate attached.\n"
        "Q2 (Bursting Strength IS 2771): Yes.\n"
        "Q3 (NABL ECT Report): Lab test done, will share the PDF next week.\n"
        "Q4 (Food-grade RoHS inks): Yes.\n"
        "Q5 (Urgent lead time): 9 working days.\n"
        "Q6 (Monthly spare capacity): [left blank]\n"
        "Q7 (FSC certification): No.\n"
        "Q8 (Factory License & Fire NOC): Yes.\n"
        "Q9 (12-month rejection rate): [left blank]\n"
        "Q10 (30-day Pune buffer stock): [left blank]\n"
    )
    q_path = vdir / "western_questionnaire_partial.txt"
    q_path.write_text(q_txt, encoding="utf-8")

    msg = EmailMessage()
    msg["From"] = f"{VENDORS['E'].contact_name} <{VENDORS['E'].email}>"
    msg["To"] = f"{RFX_META['buyer_contact']} <{RFX_META['buyer_email']}>"
    msg["Subject"] = f"Re: {RFX_META['rfx_code']} — Corrugated Packaging Annual Quote"
    msg["Date"] = "Mon, 20 Oct 2026 11:42:00 +0530"
    msg.set_content(
        "Dear Priya,\n\n"
        "Please find our best rates below for the FY 2026-27 corrugated packaging requirement:\n\n"
        "₹42/kg for the 5-ply, 38 for the 3-ply, rest same as last year, freight extra.\n\n"
        "Terms: Ex-works Vapi, GST 12% extra, payment 30 days from invoice, validity 30 days, lead time 9 working days.\n"
        "I have attached our ISO 9001 certificate and partial questionnaire response. We will share the NABL ECT lab report next week.\n\n"
        "Regards,\n"
        "Rajesh Mehta\n"
        "Western Paper Packaging Co.\n"
        "GIDC Phase III, Vapi, Gujarat\n"
    )

    iso_path = vdir / "western_iso_9001_cert.pdf"
    if iso_path.exists():
        msg.add_attachment(iso_path.read_bytes(), maintype="application", subtype="pdf", filename=iso_path.name)
    msg.add_attachment(q_txt.encode("utf-8"), maintype="text", subtype="plain", filename="western_questionnaire_partial.txt")

    path.write_bytes(msg.as_bytes())
    return path
