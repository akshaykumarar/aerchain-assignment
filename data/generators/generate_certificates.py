"""Generate realistic certificates (ISO 9001, NABL ECT, FSC) and questionnaire response files."""

from __future__ import annotations

from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from data.generators.spec import QUESTIONS, VENDORS


def _make_certificate_pdf(
    path: Path,
    cert_title: str,
    cert_number: str,
    vendor_name: str,
    vendor_city: str,
    issuer: str,
    issued_on: str,
    valid_until: str,
    scope: str,
    expired_note: str | None = None,
) -> None:
    """Render a realistic clean PDF certificate with clear validity dates."""
    doc = SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=22 * mm, rightMargin=22 * mm, topMargin=22 * mm, bottomMargin=22 * mm,
    )
    styles = getSampleStyleSheet()
    border_col = colors.HexColor("#8C1D18") if expired_note else colors.HexColor("#010120")

    title_style = ParagraphStyle("CertTitle", parent=styles["Title"], fontSize=20, textColor=border_col, spaceAfter=6)
    sub_style = ParagraphStyle("CertSub", parent=styles["Normal"], fontSize=10, textColor=colors.HexColor("#555555"), alignment=1)
    body_style = ParagraphStyle("CertBody", parent=styles["Normal"], fontSize=11, leading=16, spaceAfter=8)
    big_name = ParagraphStyle("BigName", parent=styles["Heading1"], fontSize=16, textColor=colors.black, alignment=1, spaceBefore=10, spaceAfter=10)

    story = [
        Paragraph(issuer.upper(), sub_style),
        Spacer(1, 8 * mm),
        Paragraph(cert_title, title_style),
        Paragraph(f"Certificate / Report No.: <b>{cert_number}</b>", sub_style),
        Spacer(1, 10 * mm),
        Paragraph("This is to certify that the management system / sample lot of:", body_style),
        Paragraph(vendor_name, big_name),
        Paragraph(f"Facility Location: {vendor_city}", sub_style),
        Spacer(1, 8 * mm),
        Paragraph(f"<b>Scope / Test Coverage:</b> {scope}", body_style),
        Spacer(1, 6 * mm),
    ]

    meta = Table(
        [
            ["Issued / Tested On", issued_on],
            ["Valid Until", valid_until],
            ["Issuing Body", issuer],
            ["Status Stamp", "VALID" if not expired_note else "EXPIRED — RENEWAL PENDING"],
        ],
        colWidths=[55 * mm, 100 * mm],
    )
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EBEBEB")),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#999999")),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("PADDING", (0, 0), (-1, -1), 7),
        ("TEXTCOLOR", (1, 3), (1, 3), colors.HexColor("#8C1D18") if expired_note else colors.HexColor("#136F43")),
        ("FONTNAME", (1, 3), (1, 3), "Helvetica-Bold"),
    ]))
    story.append(meta)

    if expired_note:
        story.append(Spacer(1, 8 * mm))
        story.append(Paragraph(f"<font color='#8C1D18'><b>Note:</b> {expired_note}</font>", body_style))

    story.append(Spacer(1, 18 * mm))
    story.append(Paragraph("Authorized Signatory  ·  (Simulated demo certificate for prototype evaluation)", sub_style))

    def _draw_frame(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(border_col)
        canvas.setLineWidth(2)
        canvas.rect(12 * mm, 12 * mm, A4[0] - 24 * mm, A4[1] - 24 * mm)
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_frame, onLaterPages=_draw_frame)


def _make_questionnaire_pdf(path: Path, vendor_code: str, answers: dict[int, str], note: str) -> None:
    """Render a vendor's completed quality questionnaire PDF."""
    v = VENDORS[vendor_code]
    doc = SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{v.name}</b> — Quality &amp; Compliance Questionnaire Response", styles["Heading2"]),
        Paragraph(f"Ref: RFX-2026-CORR-01  |  Contact: {v.contact_name} ({v.email})", styles["Normal"]),
        Spacer(1, 4 * mm),
    ]
    rows = [["Q#", "Question", "Mandatory", "Vendor Response"]]
    for q in QUESTIONS:
        rows.append([
            f"Q{q.q_num}",
            Paragraph(q.question_text, ParagraphStyle("q", fontSize=8.5, leading=11)),
            "Yes" if q.is_mandatory else "No",
            Paragraph(answers.get(q.q_num, "—"), ParagraphStyle("a", fontSize=8.5, leading=11)),
        ])
    t = Table(rows, colWidths=[12 * mm, 88 * mm, 20 * mm, 56 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#010120")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(f"<i>{note}</i>", styles["Normal"]))
    doc.build(story)


def generate_all_certificates_and_questionnaires(out_dir: Path) -> None:
    """Create certificate PDFs and questionnaire response files across vendors A–E."""
    # Vendor A: Qualified (Valid ISO + Valid ECT + Valid Questionnaire)
    va_dir = out_dir / "vendor_a"
    va_dir.mkdir(parents=True, exist_ok=True)
    _make_certificate_pdf(
        va_dir / "sahyadri_iso_9001_cert.pdf",
        "ISO 9001:2015 Certificate", "IND-QMS-2025-8841",
        VENDORS["A"].name, "Chakan MIDC, Pune, Maharashtra",
        "TUV India Certification Body", "2025-04-01", "2028-03-31",
        "Manufacture and supply of 3, 5, and 7-ply corrugated fibreboard boxes and inner cartons.",
    )
    _make_certificate_pdf(
        va_dir / "sahyadri_ect_nabl_report.pdf",
        "NABL Edge Crush Test (ECT) Report", "NABL/TC-5519/2026-412",
        VENDORS["A"].name, "Chakan MIDC, Pune, Maharashtra",
        "Pune Paper & Packaging Testing Lab (NABL Accredited)", "2026-08-14", "2027-08-13",
        "3-ply (E/B/C), 5-ply (BC), and 7-ply (BCE) samples tested per TAPPI T811 / IS 7063. All samples passed specified BF & ECT thresholds.",
    )
    _make_questionnaire_pdf(
        va_dir / "sahyadri_questionnaire_response.pdf", "A",
        {
            1: "Yes — valid till 31 Mar 2028 (attached: sahyadri_iso_9001_cert.pdf)",
            2: "Yes — guaranteed BF per IS 2771 Part 1",
            3: "Yes — NABL ECT report dated 14 Aug 2026 attached (sahyadri_ect_nabl_report.pdf)",
            4: "Yes — food-grade water-based flexo inks, RoHS compliant",
            5: "6 working days",
            6: "320 MT/month",
            7: "No — recycled Indian kraft mill sourcing; FSC planned FY27",
            8: "Yes — Maharashtra Factory License & Fire NOC active",
            9: "0.28% (last 12 months)",
            10: "Yes — warehouse 8 km from Chakan plant",
        },
        "Signed: Nitin Deshmukh, Head of Commercials",
    )

    # Vendor B: DISQUALIFIED (EXPIRED ISO 9001 + PROMISED-BUT-ABSENT ECT!)
    vb_dir = out_dir / "vendor_b"
    vb_dir.mkdir(parents=True, exist_ok=True)
    _make_certificate_pdf(
        vb_dir / "apex_iso_9001_cert.pdf",
        "ISO 9001:2015 Certificate", "GUJ-QMS-2022-3310",
        VENDORS["B"].name, "Vatva GIDC, Ahmedabad, Gujarat",
        "Bureau Veritas Certification (India)", "2022-12-01", "2025-11-30",
        "Manufacture of export-grade corrugated shipping cartons and die-cut boxes.",
        expired_note="Certificate expired on 30 Nov 2025. Surveillance audit awaiting scheduling.",
    )
    _make_questionnaire_pdf(
        vb_dir / "apex_questionnaire_response.pdf", "B",
        {
            1: "Yes — ISO 9001:2015 certificate attached (apex_iso_9001_cert.pdf)",
            2: "Yes — meets IS 2771 Part 1 bursting factor",
            3: "Yes — NABL ECT lab report available and attached herewith",  # PROMISED BUT ABSENT!
            4: "Yes — soy-based food-safe inks used",
            5: "10 working days (ex-Ahmedabad dispatch)",
            6: "480 MT/month",
            7: "No",
            8: "Yes — Gujarat Factory License active",
            9: "0.42%",
            10: "No — buffer stock available only at Ahmedabad factory",
        },
        "Note: ECT lab report referenced in Q3 is NOT included in the submitted packet.",
    )

    # Vendor C: QUALIFIED on mandatory Q1–Q4 (valid ISO + valid ECT), EXPIRED *optional* FSC!
    vc_dir = out_dir / "vendor_c"
    vc_dir.mkdir(parents=True, exist_ok=True)
    _make_certificate_pdf(
        vc_dir / "deccan_iso_9001_cert.pdf",
        "ISO 9001:2015 Certificate", "MH-QMS-2024-7102",
        VENDORS["C"].name, "Ambad MIDC, Nashik, Maharashtra",
        "SGS India Pvt. Ltd.", "2024-09-15", "2027-09-14",
        "Design and production of corrugated master cartons and shelf-ready trays.",
    )
    _make_certificate_pdf(
        vc_dir / "deccan_ect_nabl_report.pdf",
        "NABL Edge Crush Test (ECT) Report", "NABL/TC-4890/2026-188",
        VENDORS["C"].name, "Ambad MIDC, Nashik, Maharashtra",
        "Western India Packaging Lab (NABL Accredited)", "2026-06-20", "2027-06-19",
        "ECT and Cobb moisture absorption testing on 3/5/7-ply kraft board grades.",
    )
    _make_certificate_pdf(
        vc_dir / "deccan_fsc_cert_expired.pdf",
        "FSC Chain-of-Custody Certificate", "FSC-C192844",
        VENDORS["C"].name, "Ambad MIDC, Nashik, Maharashtra",
        "DNV Business Assurance", "2023-01-16", "2026-01-15",
        "FSC Mix recycled corrugated board sourcing (optional sustainability question Q7).",
        expired_note="Expired on 15 Jan 2026. Renewal application submitted; pending audit.",
    )
    _make_questionnaire_pdf(
        vc_dir / "deccan_questionnaire_response.pdf", "C",
        {
            1: "Yes — valid till 14 Sep 2027 (attached: deccan_iso_9001_cert.pdf)",
            2: "Yes — compliant (except Line 18 alternate GSM noted in quote)",
            3: "Yes — NABL ECT report dated 20 Jun 2026 attached (deccan_ect_nabl_report.pdf)",
            4: "Yes — RoHS-compliant water-based inks",
            5: "7 working days",
            6: "240 MT/month",
            7: "Yes — FSC CoC certificate attached (deccan_fsc_cert_expired.pdf)",
            8: "Yes — active",
            9: "0.35%",
            10: "Yes — Nashik buffer + weekly milk-run to Pune",
        },
        "Signed: Sandeep Joshi, Partner — Deccan Boxcraft LLP",
    )

    # Vendor D: QUALIFIED (valid ISO + valid ECT + completed questionnaire PDF)
    vd_dir = out_dir / "vendor_d"
    vd_dir.mkdir(parents=True, exist_ok=True)
    _make_certificate_pdf(
        vd_dir / "ganesh_iso_9001_cert.pdf",
        "ISO 9001:2015 Certificate", "PNQ-QMS-2025-1109",
        VENDORS["D"].name, "Bhosari MIDC, Pune, Maharashtra",
        "BSI Assurance India", "2025-07-01", "2028-06-30",
        "Corrugated box conversion and flexographic printing.",
    )
    _make_certificate_pdf(
        vd_dir / "ganesh_ect_nabl_report.pdf",
        "NABL Edge Crush Test (ECT) Report", "NABL/TC-5519/2026-604",
        VENDORS["D"].name, "Bhosari MIDC, Pune, Maharashtra",
        "Pune Paper & Packaging Testing Lab (NABL Accredited)", "2026-09-05", "2027-09-04",
        "ECT, BCT, and Bursting Strength verification across 3, 5, and 7-ply cartons.",
    )
    _make_questionnaire_pdf(
        vd_dir / "ganesh_questionnaire_response.pdf", "D",
        {
            1: "Yes — valid till 30 Jun 2028 (attached: ganesh_iso_9001_cert.pdf)",
            2: "Yes — IS 2771 Part 1 verified per batch",
            3: "Yes — NABL ECT report dated 05 Sep 2026 attached (ganesh_ect_nabl_report.pdf)",
            4: "Yes — low-odor food-grade flexo inks",
            5: "5 working days (local Bhosari plant)",
            6: "210 MT/month",
            7: "No — standard kraft paper sourced locally",
            8: "Yes — renewed Mar 2026",
            9: "0.31%",
            10: "Yes — 30-day stock at Bhosari godown (18 km from Chakan)",
        },
        "Signed: Vikram Patil, Proprietor — Shree Ganesh Kraft & Cartons",
    )

    # Vendor E: DISQUALIFIED / PENDING (valid ISO attached, ECT PROMISED "next week", Q6/Q9/Q10 blank!)
    ve_dir = out_dir / "vendor_e"
    ve_dir.mkdir(parents=True, exist_ok=True)
    _make_certificate_pdf(
        ve_dir / "western_iso_9001_cert.pdf",
        "ISO 9001:2015 Certificate", "VPI-QMS-2025-5490",
        VENDORS["E"].name, "GIDC Phase III, Vapi, Gujarat",
        "Intertek India Pvt. Ltd.", "2025-02-01", "2028-01-31",
        "Manufacture of kraft corrugated shipping cartons.",
    )
    # Note: intentionally NO ECT report PDF generated for Vendor E!
