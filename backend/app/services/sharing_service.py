"""RFx data-sharing & multi-format export service (DOCX, PDF, XLSX, PNG, JPEG, ZIP, stubbed Email).

Every export:
- Targets a single active (non-deleted, non-archived) RFx.
- Uses persisted accepted commercial data (excluding soft-deleted records and pending/rejected revisions
  unless `include_revision_history` is explicitly enabled).
- Includes RFx display reference (e.g. RFx #1343), generation UTC timestamp, and PROVISIONAL status.
- Preserves original vendor attachments inside ZIP packages from PostgreSQL `document_blobs`.
- Logs an immutable `export_created` / `email_share_saved` event in `audit_events`.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from docx import Document as DocxDocument
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.app.db.connection import get_conn
from backend.app.services.award_service import build_award_memo
from backend.app.services.rfx_lifecycle_service import format_display_ref

SHARE_SECTIONS: tuple[dict[str, str], ...] = (
    {"key": "brief", "label": "RFx Brief & Requirements"},
    {"key": "line_items", "label": "Line Items (30 SKUs)"},
    {"key": "vendors", "label": "Vendor Details & Qualification"},
    {"key": "comparison", "label": "Normalized Comparison Grid (Accepted)"},
    {"key": "questionnaire", "label": "Questionnaire Responses"},
    {"key": "issues", "label": "Open Issues & Resolutions"},
    {"key": "currency", "label": "Currency Conversion Settings & History"},
    {"key": "award", "label": "Award Scenarios & Recommendation Memo"},
    {"key": "audit", "label": "Immutable Decision & Audit History"},
    {"key": "emails", "label": "Email Correspondence (Stubbed)"},
    {"key": "attachments", "label": "Original Vendor Quotations & Attachments (ZIP)"},
    {"key": "revisions", "label": "Quotation Revision History (Optional)"},
)

ALLOWED_FORMATS = {"docx", "pdf", "xlsx", "png", "jpeg", "jpg", "zip"}


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return str(v.quantize(Decimal("0.01")))
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)


def _log_audit(rfx_id: UUID, rfx_num: int, event_type: str, reason: str, metadata: dict[str, Any], actor: str = "buyer") -> UUID:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_events (rfx_id, rfx_number, entity_type, entity_id, event_type, actor, reason, metadata_jsonb)
                VALUES (%s, %s, 'rfx', %s, %s, %s, %s, %s::jsonb)
                RETURNING id
                """,
                (rfx_id, rfx_num, rfx_id, event_type, actor, reason, json.dumps(metadata)),
            )
            return cur.fetchone()["id"]


def list_shareable_rfx() -> list[dict[str, Any]]:
    """List active, non-deleted, non-archived RFx records eligible for data sharing."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.rfx_number, r.title, r.category, r.buyer_company, r.status,
                       r.created_at, r.updated_at,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL) AS vendor_count,
                       (SELECT COUNT(*) FROM rfx_vendors rv WHERE rv.rfx_id = r.id AND rv.deleted_at IS NULL AND rv.response_status IN ('received', 'partial', 'clarified')) AS responses_received
                FROM rfx r
                WHERE r.deleted_at IS NULL AND r.status <> 'closed'
                ORDER BY r.rfx_number DESC
                """
            )
            return [
                {
                    "id": str(r["id"]),
                    "rfx_number": int(r["rfx_number"]),
                    "display_ref": format_display_ref(int(r["rfx_number"])),
                    "title": r["title"],
                    "category": r["category"],
                    "buyer_company": r["buyer_company"],
                    "status": r["status"],
                    "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                    "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
                    "vendor_count": int(r["vendor_count"]),
                    "responses_received": int(r["responses_received"]),
                }
                for r in cur.fetchall()
            ]


def get_share_options(rfx_id: UUID) -> dict[str, Any]:
    """Return selectable export sections and counts for one active RFx."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, rfx_number, title, category, status FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            r = cur.fetchone()
            if not r:
                raise KeyError("Active RFx not found")
            counts: dict[str, int] = {}
            cur.execute("SELECT COUNT(*) AS c FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL", (rfx_id,))
            counts["line_items"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM rfx_vendors WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            counts["vendors"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM issues WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            counts["issues"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM documents WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            counts["attachments"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM emails WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            counts["emails"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM quotation_revisions WHERE rfx_id = %s AND deleted_at IS NULL", (rfx_id,))
            counts["revisions"] = int(cur.fetchone()["c"])
            cur.execute("SELECT COUNT(*) AS c FROM decisions WHERE rfx_id = %s", (rfx_id,))
            counts["audit"] = int(cur.fetchone()["c"])

    return {
        "rfx_id": str(r["id"]),
        "rfx_number": int(r["rfx_number"]),
        "display_ref": format_display_ref(int(r["rfx_number"])),
        "title": r["title"],
        "sections": [{**s, "count": counts.get(s["key"])} for s in SHARE_SECTIONS],
        "formats": ["docx", "pdf", "xlsx", "png", "jpeg", "zip"],
    }


def _collect_bundle(rfx_id: UUID, sections: set[str], include_revisions: bool) -> dict[str, Any]:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found")

            bundle: dict[str, Any] = {
                "rfx": dict(rfx),
                "display_ref": format_display_ref(int(rfx["rfx_number"])),
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
            if "line_items" in sections:
                cur.execute(
                    "SELECT line_number, item_code, description, ply, length_mm, width_mm, height_mm, flute_type, gsm_label, print_spec, nominal_weight_kg, annual_qty FROM rfx_line_items WHERE rfx_id = %s AND active = TRUE AND deleted_at IS NULL ORDER BY line_number",
                    (rfx_id,),
                )
                bundle["line_items"] = [dict(r) for r in cur.fetchall()]
            if "vendors" in sections:
                cur.execute(
                    "SELECT v.vendor_code, v.name, v.city, v.state, v.email, rv.response_status, rv.qualification_status, rv.qualification_reasons_jsonb FROM rfx_vendors rv JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL WHERE rv.rfx_id = %s AND rv.deleted_at IS NULL ORDER BY v.vendor_code",
                    (rfx_id,),
                )
                bundle["vendors"] = [dict(r) for r in cur.fetchall()]
            if "comparison" in sections:
                cur.execute(
                    "SELECT line_number, item_code, description, vendor_code, vendor_name, qualification_status, raw_price_str, raw_currency, raw_unit_basis, base_unit_inr, freight_per_piece_inr, landed_ex_tax_inr, annual_line_spend_inr, status, conversion_formula FROM v_comparison_grid WHERE rfx_id = %s ORDER BY line_number, vendor_code",
                    (rfx_id,),
                )
                bundle["comparison"] = [dict(r) for r in cur.fetchall()]
            if "questionnaire" in sections:
                cur.execute(
                    "SELECT vendor_code, vendor_name, q_num, category, question_text, is_mandatory, raw_answer, proof_status, status FROM v_questionnaire_status WHERE rfx_id = %s ORDER BY vendor_code, q_num",
                    (rfx_id,),
                )
                bundle["questionnaire"] = [dict(r) for r in cur.fetchall()]
            if "issues" in sections:
                cur.execute(
                    "SELECT issue_type, severity, title, description, inr_impact, status FROM issues WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY COALESCE(inr_impact, 0) DESC",
                    (rfx_id,),
                )
                bundle["issues"] = [dict(r) for r in cur.fetchall()]
            if "currency" in sections:
                cur.execute(
                    "SELECT currency_code, previous_rate_inr, new_rate_inr, default_amount, rate_source, effective_date, rationale, created_at FROM currency_rate_history WHERE rfx_id = %s ORDER BY created_at DESC",
                    (rfx_id,),
                )
                bundle["currency_history"] = [dict(r) for r in cur.fetchall()]
            if "audit" in sections:
                cur.execute(
                    "SELECT action_type, target_table, rationale, actor, created_at FROM decisions WHERE rfx_id = %s ORDER BY created_at DESC",
                    (rfx_id,),
                )
                bundle["decisions"] = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT event_type, actor, reason, created_at FROM audit_events WHERE rfx_id = %s ORDER BY created_at DESC LIMIT 200",
                    (rfx_id,),
                )
                bundle["audit_events"] = [dict(r) for r in cur.fetchall()]
            if "emails" in sections:
                cur.execute(
                    "SELECT direction, email_type, subject, from_addr, to_addr, status, body_text, created_at FROM emails WHERE rfx_id = %s AND deleted_at IS NULL ORDER BY created_at DESC",
                    (rfx_id,),
                )
                bundle["emails"] = [dict(r) for r in cur.fetchall()]
            if include_revisions or "revisions" in sections:
                cur.execute(
                    """
                    SELECT qr.revision_kind, qr.status, qr.total_comparable_impact_inr, qr.review_note,
                           qr.created_at, v.vendor_code, v.name AS vendor_name
                    FROM quotation_revisions qr
                    JOIN vendors v ON v.id = qr.vendor_id
                    WHERE qr.rfx_id = %s AND qr.deleted_at IS NULL
                    ORDER BY qr.created_at DESC
                    """,
                    (rfx_id,),
                )
                bundle["revisions"] = [dict(r) for r in cur.fetchall()]
            if "attachments" in sections:
                cur.execute(
                    """
                    SELECT dv.id, dv.original_filename, dv.version_num, dv.file_format, dv.sha256,
                           dv.revision_status, d.doc_kind, v.vendor_code, b.content
                    FROM documents d
                    JOIN document_versions dv ON dv.document_id = d.id AND dv.deleted_at IS NULL
                    JOIN document_blobs b ON b.document_version_id = dv.id
                    LEFT JOIN vendors v ON v.id = d.vendor_id
                    WHERE d.rfx_id = %s AND d.deleted_at IS NULL
                      AND (%s OR dv.revision_status IN ('accepted', 'superseded'))
                    ORDER BY COALESCE(v.vendor_code, 'ZZ'), d.doc_kind, dv.version_num
                    """,
                    (rfx_id, include_revisions or "revisions" in sections),
                )
                bundle["attachments"] = [dict(r) for r in cur.fetchall()]

    if "award" in sections:
        bundle["award_memo"] = build_award_memo(rfx_id)

    return bundle


def _build_xlsx(bundle: dict[str, Any]) -> bytes:
    wb = Workbook()
    meta = wb.active
    meta.title = "Summary"
    rfx = bundle["rfx"]
    meta.append(["Field", "Value"])
    for c in meta[1]:
        c.fill = PatternFill("solid", fgColor="010120")
        c.font = Font(color="FFFFFF", bold=True)
    meta.append(["RFx Reference", bundle["display_ref"]])
    meta.append(["Title", rfx["title"]])
    meta.append(["Buyer Company", rfx["buyer_company"]])
    meta.append(["Status", rfx["status"]])
    meta.append(["Generated At (UTC)", bundle["generated_at"]])
    meta.append(["USD → INR Rate", _fmt(rfx["fx_rate_usd_inr"])])
    meta.append(["EUR → INR Rate", _fmt(rfx.get("fx_rate_eur_inr"))])
    if bundle.get("award_memo"):
        meta.append(["Award Recommendation Gate", "PROVISIONAL" if bundle["award_memo"]["is_provisional"] else "READY"])
    meta.column_dimensions["A"].width = 28
    meta.column_dimensions["B"].width = 64

    def add_sheet(name: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        ws = wb.create_sheet(name[:31])
        cols = list(rows[0].keys())
        ws.append(cols)
        for c in ws[1]:
            c.fill = PatternFill("solid", fgColor="010120")
            c.font = Font(color="FFFFFF", bold=True)
        for row in rows:
            ws.append([_fmt(row.get(k)) for k in cols])

    add_sheet("Line Items", bundle.get("line_items", []))
    add_sheet("Vendors", bundle.get("vendors", []))
    add_sheet("Comparison (Accepted)", bundle.get("comparison", []))
    add_sheet("Questionnaire", bundle.get("questionnaire", []))
    add_sheet("Issues", bundle.get("issues", []))
    add_sheet("Currency History", bundle.get("currency_history", []))
    add_sheet("Decisions", bundle.get("decisions", []))
    add_sheet("Emails", bundle.get("emails", []))
    add_sheet("Revisions", bundle.get("revisions", []))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _build_pdf(bundle: dict[str, Any]) -> bytes:
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    rfx = bundle["rfx"]
    story = [
        Paragraph(f"<b>{bundle['display_ref']} — {rfx['title']}</b>", styles["Title"]),
        Paragraph(
            f"Buyer: {rfx['buyer_company']}  |  Status: {rfx['status'].upper()}  |  Generated: {bundle['generated_at'][:19]} UTC  |  USD: Rs.{_fmt(rfx['fx_rate_usd_inr'])}  |  EUR: Rs.{_fmt(rfx.get('fx_rate_eur_inr'))}",
            ParagraphStyle("meta", fontSize=8, textColor=colors.HexColor("#444444")),
        ),
        Spacer(1, 4 * mm),
    ]
    award = bundle.get("award_memo")
    if award:
        gate = "PROVISIONAL RECOMMENDATION (Open material issues remain)" if award["is_provisional"] else "READY FOR FINAL APPROVAL"
        rec = award["recommended_scenario"]
        story.append(Paragraph(f"<b>Award Gate:</b> {gate}", ParagraphStyle("g", fontSize=9.5, textColor=colors.HexColor("#9a3412" if award["is_provisional"] else "#065f46"))))
        story.append(Paragraph(f"Recommended: {rec['name']} — Total Rs.{_fmt(rec['total_cost_inr'])} ({rec['covered_lines']}/{rec['total_lines']} lines)", styles["Normal"]))
        story.append(Spacer(1, 3 * mm))

    def add_table(title: str, rows: list[dict[str, Any]], cols: list[str], limit: int = 35) -> None:
        if not rows:
            return
        story.append(Paragraph(f"<b>{title}</b>", styles["Heading3"]))
        data = [cols]
        for r in rows[:limit]:
            data.append([_fmt(r.get(c)).replace("₹", "Rs.")[:38] for c in cols])
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#010120")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTSIZE", (0, 1), (-1, -1), 6.5),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("PADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
        story.append(Spacer(1, 4 * mm))

    add_table("Vendors & Qualification", bundle.get("vendors", []), ["vendor_code", "name", "city", "response_status", "qualification_status"])
    add_table("Comparison Grid (Accepted INR/pc)", bundle.get("comparison", []), ["line_number", "item_code", "vendor_code", "raw_price_str", "base_unit_inr", "status"], limit=60)
    add_table("Issues", bundle.get("issues", []), ["severity", "issue_type", "title", "inr_impact", "status"], limit=30)
    add_table("Quotation Revision History", bundle.get("revisions", []), ["vendor_code", "revision_kind", "status", "total_comparable_impact_inr", "review_note"], limit=25)

    doc.build(story)
    return out.getvalue()


def _build_docx(bundle: dict[str, Any]) -> bytes:
    rfx = bundle["rfx"]
    d = DocxDocument()
    d.add_heading(f"{bundle['display_ref']} — {rfx['title']}", level=0)
    d.add_paragraph(f"Buyer: {rfx['buyer_company']} | Category: {rfx['category']} | Status: {rfx['status'].upper()}")
    d.add_paragraph(f"Generated: {bundle['generated_at'][:19]} UTC | USD → INR: ₹{_fmt(rfx['fx_rate_usd_inr'])} | EUR → INR: ₹{_fmt(rfx.get('fx_rate_eur_inr'))}")

    award = bundle.get("award_memo")
    if award:
        d.add_heading("Award Recommendation", level=1)
        gate = "PROVISIONAL" if award["is_provisional"] else "READY"
        rec = award["recommended_scenario"]
        d.add_paragraph(f"Gate: {gate} | Scenario: {rec['name']} | Total Cost: ₹{_fmt(rec['total_cost_inr'])}")
        for reason in award.get("provisional_reasons", []):
            d.add_paragraph(f"• {reason}")

    for title, key, cols in (
        ("Vendors & Qualification", "vendors", ["vendor_code", "name", "qualification_status", "response_status"]),
        ("Issues & Impact", "issues", ["severity", "title", "inr_impact", "status"]),
        ("Decision History", "decisions", ["action_type", "rationale", "actor", "created_at"]),
    ):
        rows = bundle.get(key) or []
        if not rows:
            continue
        d.add_heading(title, level=1)
        table = d.add_table(rows=1, cols=len(cols))
        table.style = "Light List Accent 1"
        for i, c in enumerate(cols):
            table.rows[0].cells[i].text = c
        for r in rows[:40]:
            cells = table.add_row().cells
            for i, c in enumerate(cols):
                cells[i].text = _fmt(r.get(c))[:120]

    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _build_image(bundle: dict[str, Any], fmt: str) -> bytes:
    """Render a crisp evidence/summary card image in PNG or JPEG."""
    rfx = bundle["rfx"]
    img = Image.new("RGB", (1280, 720), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    # Header band matching DESIGN.md dark navy
    draw.rectangle([(0, 0), (1280, 125)], fill=(1, 1, 32))
    draw.text((40, 28), f"{bundle['display_ref']}  |  {rfx['buyer_company']}", fill=(200, 246, 249), font=font)
    draw.text((40, 58), str(rfx["title"])[:90], fill=(255, 255, 255), font=font)
    draw.text((40, 92), f"Generated: {bundle['generated_at'][:19]} UTC  |  USD: INR {_fmt(rfx['fx_rate_usd_inr'])}  |  EUR: INR {_fmt(rfx.get('fx_rate_eur_inr'))}", fill=(189, 187, 255), font=font)

    y = 155
    award = bundle.get("award_memo")
    if award:
        gate = "PROVISIONAL RECOMMENDATION" if award["is_provisional"] else "READY FOR FINAL APPROVAL"
        rec = award["recommended_scenario"]
        draw.rectangle([(40, y), (1240, y + 72)], fill=(255, 246, 224) if award["is_provisional"] else (228, 251, 247), outline=(245, 158, 11) if award["is_provisional"] else (16, 185, 129))
        draw.text((60, y + 16), gate, fill=(154, 52, 18) if award["is_provisional"] else (6, 95, 70), font=font)
        draw.text((60, y + 40), f"{rec['name']}  |  Total: INR {_fmt(rec['total_cost_inr'])}  |  Covered: {rec['covered_lines']}/{rec['total_lines']} lines", fill=(1, 1, 32), font=font)
        y += 96

    draw.text((40, y), "VENDOR SUMMARY (ACCEPTED DATA ONLY)", fill=(46, 38, 137), font=font)
    y += 28
    for v in (bundle.get("vendors") or [])[:8]:
        draw.rectangle([(40, y), (1240, y + 42)], outline=(226, 232, 240))
        line = f"Vendor {v['vendor_code']}  |  {v['name'][:42]}  |  Status: {v['response_status']}  |  Qualification: {v['qualification_status'].upper()}"
        draw.text((58, y + 14), line, fill=(17, 24, 39), font=font)
        y += 50

    y += 12
    draw.text((40, min(680, y)), f"Source: PostgreSQL persisted data (soft-deleted records excluded). Issues included: {len(bundle.get('issues') or [])}.", fill=(100, 116, 139), font=font)

    out = io.BytesIO()
    if fmt in ("jpg", "jpeg"):
        img.save(out, format="JPEG", quality=92)
    else:
        img.save(out, format="PNG")
    return out.getvalue()


def generate_share_export(
    rfx_id: UUID,
    *,
    fmt: str,
    sections: list[str] | None = None,
    include_revision_history: bool = False,
    actor: str = "buyer",
) -> tuple[bytes, str, str]:
    """Generate requested share export and log immutable audit event."""
    f = fmt.lower().strip()
    if f not in ALLOWED_FORMATS:
        raise ValueError(f"Unsupported format {fmt!r}. Allowed: {sorted(ALLOWED_FORMATS)}")
    chosen = set(sections) if sections else {s["key"] for s in SHARE_SECTIONS if s["key"] != "revisions"}
    if include_revision_history:
        chosen.add("revisions")

    bundle = _collect_bundle(rfx_id, chosen, include_revision_history)
    rfx_num = int(bundle["rfx"]["rfx_number"])
    slug = f"rfx_{rfx_num}_share"

    if f == "xlsx":
        data, media, filename = _build_xlsx(bundle), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{slug}.xlsx"
    elif f == "pdf":
        data, media, filename = _build_pdf(bundle), "application/pdf", f"{slug}.pdf"
    elif f == "docx":
        data, media, filename = _build_docx(bundle), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"{slug}.docx"
    elif f in ("png", "jpeg", "jpg"):
        media = "image/jpeg" if f in ("jpeg", "jpg") else "image/png"
        ext = "jpg" if f in ("jpeg", "jpg") else "png"
        data, filename = _build_image(bundle, f), f"{slug}.{ext}"
    else:
        # Combined ZIP preserving original vendor attachments
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{slug}_summary.pdf", _build_pdf(bundle))
            zf.writestr(f"{slug}_comparison.xlsx", _build_xlsx(bundle))
            zf.writestr(f"{slug}_report.docx", _build_docx(bundle))
            zf.writestr(f"{slug}_overview.png", _build_image(bundle, "png"))
            manifest = {
                "rfx_reference": bundle["display_ref"],
                "generated_at": bundle["generated_at"],
                "sections": sorted(chosen),
                "include_revision_history": include_revision_history,
                "original_attachments_count": len(bundle.get("attachments") or []),
            }
            zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2))
            for att in bundle.get("attachments") or []:
                folder = f"original_attachments/{att.get('vendor_code') or 'shared'}/{att['doc_kind']}"
                fname = f"v{att['version_num']}_{att['original_filename']}"
                zf.writestr(f"{folder}/{fname}", bytes(att["content"]))
        data, media, filename = out.getvalue(), "application/zip", f"{slug}_package.zip"

    _log_audit(
        rfx_id, rfx_num, "export_created",
        f"Generated {f.upper()} share package for {bundle['display_ref']}",
        {"format": f, "sections": sorted(chosen), "include_revision_history": include_revision_history, "bytes": len(data)},
        actor=actor,
    )
    return data, media, filename


def save_share_email_stub(
    rfx_id: UUID,
    *,
    recipients: list[str],
    subject: str,
    body_text: str,
    selected_sections: list[str],
    actor: str = "buyer",
) -> dict[str, Any]:
    """Save a simulated outbound share email in PostgreSQL (no real SMTP)."""
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, rfx_number, buyer_email FROM rfx WHERE id = %s AND deleted_at IS NULL", (rfx_id,))
            rfx = cur.fetchone()
            if not rfx:
                raise KeyError("Active RFx not found")
            cur.execute(
                "SELECT vendor_id FROM rfx_vendors WHERE rfx_id = %s AND deleted_at IS NULL LIMIT 1",
                (rfx_id,),
            )
            rv = cur.fetchone()
            if not rv:
                raise ValueError("Cannot save share email: RFx has no associated vendor record.")
            vid = rv["vendor_id"]

    clean_to = ", ".join(r.strip() for r in recipients if r.strip())
    if not clean_to:
        raise ValueError("Provide at least one recipient email address.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO emails (rfx_id, vendor_id, direction, email_type, subject, body_text, from_addr, to_addr, status, is_stubbed, sent_at)
                VALUES (%s, %s, 'outbound', 'rfx_invite', %s, %s, %s, %s, 'sent_stub', TRUE, NOW())
                RETURNING id, created_at
                """,
                (rfx_id, vid, subject.strip(), body_text.strip(), rfx["buyer_email"], clean_to),
            )
            row = cur.fetchone()
            email_id = row["id"]

    _log_audit(
        rfx_id, int(rfx["rfx_number"]), "email_share_saved",
        f"Saved stubbed share email for {format_display_ref(int(rfx['rfx_number']))}",
        {"email_id": str(email_id), "recipients": clean_to, "sections": selected_sections, "is_stubbed": True},
        actor=actor,
    )
    return {
        "id": str(email_id),
        "display_ref": format_display_ref(int(rfx["rfx_number"])),
        "recipients": clean_to,
        "subject": subject.strip(),
        "status": "sent_stub",
        "is_stubbed": True,
        "created_at": row["created_at"].isoformat(),
    }
