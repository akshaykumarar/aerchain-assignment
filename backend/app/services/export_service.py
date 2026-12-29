"""Real XLSX, CSV, and PDF exports strictly bound to persisted PostgreSQL query_results."""

from __future__ import annotations

import csv
import io
import json
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.app.db.connection import get_conn


def _load_query_result(query_result_id: UUID) -> dict:
    with get_conn(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT qr.*, r.rfx_number, r.title AS rfx_title
                FROM query_results qr
                JOIN analyst_sessions s ON s.id = qr.session_id AND s.deleted_at IS NULL
                JOIN rfx r ON r.id = s.rfx_id AND r.deleted_at IS NULL
                WHERE qr.id = %s AND qr.deleted_at IS NULL
                """,
                (query_result_id,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Query result {query_result_id} not found")
            return dict(row)


def export_query_result(query_result_id: UUID, fmt: str) -> tuple[bytes, str, str]:
    """Export persisted query_result rows as (bytes, media_type, filename)."""
    qr = _load_query_result(query_result_id)
    columns: list[str] = qr["columns_jsonb"] or []
    rows: list[dict] = qr["rows_jsonb"] or []
    tool_name = qr["tool_name"]
    params = qr["query_or_params_jsonb"] or {}
    created_at = qr["created_at"].isoformat()
    rfx_ref = f"RFx #{int(qr['rfx_number'])}" if qr.get("rfx_number") is not None else "RFx"
    rfx_file_tag = f"rfx_{int(qr['rfx_number'])}" if qr.get("rfx_number") is not None else "rfx"
    f = fmt.lower()

    if f == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(columns)
        for r in rows:
            writer.writerow([r.get(c, "") for c in columns])
        return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", f"{rfx_file_tag}_analysis_{str(query_result_id)[:8]}.csv"

    if f == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Analysis Data"
        ws.append(columns)
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="010120")
            cell.font = Font(color="FFFFFF", bold=True)
        for r in rows:
            ws.append([_excel_safe(r.get(c)) for c in columns])
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(48, max(12, max_len + 2))

        ws_p = wb.create_sheet("Provenance")
        ws_p.append(["Field", "Value"])
        ws_p.append(["RFx Reference", rfx_ref])
        ws_p.append(["Query Result ID", str(query_result_id)])
        ws_p.append(["Tool Name", tool_name])
        ws_p.append(["Generated At", created_at])
        ws_p.append(["Row Count", len(rows)])
        ws_p.append(["SQL / Parameters", json.dumps(params, indent=2)])
        ws_p.append(["Integrity Note", "Generated strictly from deterministic PostgreSQL tool output — never LLM-typed numbers."])
        ws_p.column_dimensions["A"].width = 24
        ws_p.column_dimensions["B"].width = 80

        out = io.BytesIO()
        wb.save(out)
        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{rfx_file_tag}_analysis_{str(query_result_id)[:8]}.xlsx",
        )

    if f == "pdf":
        out = io.BytesIO()
        doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
        styles = getSampleStyleSheet()
        story = [
            Paragraph(f"<b>{rfx_ref} — Procurement Analysis Export</b>", styles["Heading2"]),
            Paragraph(f"RFx: {rfx_ref}  |  Tool: {tool_name}  |  Generated: {created_at[:19]} UTC", ParagraphStyle("m", fontSize=8, textColor=colors.HexColor("#555555"))),
            Spacer(1, 4 * mm),
        ]
        # Cap columns to keep PDF legible
        vis_cols = columns[:10]
        table_data = [vis_cols]
        for r in rows[:60]:
            table_data.append([str(r.get(c, "")).replace("₹", "Rs.")[:42] for c in vis_cols])
        t = Table(table_data, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#010120")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTSIZE", (0, 1), (-1, -1), 6.8),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CCCCCC")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("PADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.append(t)
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("<i>Source: deterministic PostgreSQL tool output (no LLM-typed figures). Note: showing up to 60 rows / 10 cols in PDF; download XLSX for full dataset.</i>", ParagraphStyle("ft", fontSize=7, textColor=colors.HexColor("#666666"))))
        doc.build(story)
        return out.getvalue(), "application/pdf", f"analysis_{str(query_result_id)[:8]}.pdf"

    raise ValueError(f"Unsupported export format {fmt!r}. Allowed: xlsx, csv, pdf")


def _excel_safe(val):
    if isinstance(val, (dict, list)):
        return json.dumps(val)
    return val
