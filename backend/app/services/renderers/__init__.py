"""Format renderers producing model-readable text, cell grids, images, and metadata."""

from __future__ import annotations

import email
import io
from dataclasses import dataclass, field
from email import policy
from typing import Any

import pymupdf
from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageOps


@dataclass
class RenderedDocument:
    """Model-readable representation of an uploaded vendor document."""

    file_format: str
    text_content: str
    images: list[tuple[bytes, str]] = field(default_factory=list)  # (bytes, mime_type)
    attachments: list[tuple[str, bytes, str]] = field(default_factory=list)  # (filename, bytes, mime_type)
    metadata: dict[str, Any] = field(default_factory=dict)


def render_xlsx(content: bytes) -> RenderedDocument:
    """Render every sheet of an .xlsx workbook as a cell-addressed grid.

    Notes merged-cell spans, hidden rows/columns, and both formulas and evaluated values.
    """
    wb_val = load_workbook(io.BytesIO(content), data_only=True)
    wb_frm = load_workbook(io.BytesIO(content), data_only=False)

    parts: list[str] = []
    hidden_rows_info: list[str] = []
    merged_info: list[str] = []

    for sheet_name in wb_val.sheetnames:
        ws_val = wb_val[sheet_name]
        ws_frm = wb_frm[sheet_name]
        parts.append(f"=== SHEET: {sheet_name} (rows={ws_val.max_row}, cols={ws_val.max_column}) ===")

        if ws_val.merged_cells.ranges:
            spans = [str(r) for r in ws_val.merged_cells.ranges]
            merged_info.extend(f"{sheet_name}!{s}" for s in spans)
            parts.append(f"[Merged cell spans: {', '.join(spans)}]")

        hidden_rows = sorted(r for r, dim in ws_val.row_dimensions.items() if dim.hidden)
        if hidden_rows:
            hidden_rows_info.extend(f"{sheet_name}!row{r}" for r in hidden_rows)
            parts.append(f"[HIDDEN ROWS — DO NOT TREAT AS ACTIVE QUOTES: {hidden_rows}]")

        hidden_cols = sorted(c for c, dim in ws_val.column_dimensions.items() if dim.hidden)
        if hidden_cols:
            parts.append(f"[HIDDEN COLUMNS: {hidden_cols}]")

        for r in range(1, ws_val.max_row + 1):
            row_flag = " [HIDDEN_ROW]" if r in hidden_rows else ""
            cells: list[str] = []
            for c in range(1, ws_val.max_column + 1):
                cv = ws_val.cell(row=r, column=c)
                cf = ws_frm.cell(row=r, column=c)
                val = cv.value
                frm = cf.value
                if val is None and frm is None:
                    continue
                if isinstance(frm, str) and frm.startswith("="):
                    display = f"{val} (formula:{frm})" if val is not None else f"(formula:{frm})"
                else:
                    display = str(val).replace("\n", " ")
                cells.append(f"{cv.coordinate}={display}")
            if cells:
                parts.append(f"R{r}{row_flag}: " + " | ".join(cells))

    return RenderedDocument(
        file_format="xlsx",
        text_content="\n".join(parts),
        metadata={
            "sheet_names": wb_val.sheetnames,
            "hidden_rows": hidden_rows_info,
            "merged_spans": merged_info,
        },
    )


def render_pdf(content: bytes, *, dpi: int = 180, max_pages: int = 8) -> RenderedDocument:
    """Render PDF as positioned text plus page PNG images (so footnotes & scans are visible)."""
    pdf = pymupdf.open(stream=content, filetype="pdf")
    parts: list[str] = []
    images: list[tuple[bytes, str]] = []

    for idx in range(min(len(pdf), max_pages)):
        page = pdf[idx]
        text = page.get_text("text").strip()
        parts.append(f"=== PAGE {idx + 1} OF {len(pdf)} ===")
        parts.append(text if text else "[No embedded text — image-based page]")
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        images.append((pix.tobytes("png"), "image/png"))

    return RenderedDocument(
        file_format="pdf",
        text_content="\n".join(parts),
        images=images,
        metadata={"page_count": len(pdf), "rendered_pages": len(images)},
    )


def render_docx(content: bytes) -> RenderedDocument:
    """Render Word .docx preserving paragraphs (with indices) and tables (with cell coords)."""
    doc = Document(io.BytesIO(content))
    parts: list[str] = []

    para_idx = 0
    for p in doc.paragraphs:
        para_idx += 1
        txt = p.text.strip()
        if txt:
            style = p.style.name if p.style else ""
            parts.append(f"P{para_idx} [{style}]: {txt}")

    for t_idx, table in enumerate(doc.tables, start=1):
        parts.append(f"=== TABLE {t_idx} ({len(table.rows)} rows x {len(table.columns)} cols) ===")
        for r_idx, row in enumerate(table.rows, start=1):
            cells = [f"C{c_idx}={cell.text.strip().replace(chr(10), ' ')}" for c_idx, cell in enumerate(row.cells, start=1)]
            parts.append(f"T{t_idx}:R{r_idx}: " + " | ".join(cells))

    return RenderedDocument(
        file_format="docx",
        text_content="\n".join(parts),
        metadata={"paragraph_count": para_idx, "table_count": len(doc.tables)},
    )


def render_image(content: bytes, file_format: str) -> RenderedDocument:
    """Preserve original photograph with EXIF-only auto-rotation (no destructive cropping/filtering)."""
    img = Image.open(io.BytesIO(content))
    orig_size = img.size
    exif_orientation = img.getexif().get(274)
    rotated = ImageOps.exif_transpose(img)
    out = io.BytesIO()
    fmt = "PNG" if file_format.lower() == "png" else "JPEG"
    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    if fmt == "JPEG" and rotated.mode not in ("RGB", "L"):
        rotated = rotated.convert("RGB")
    rotated.save(out, format=fmt, quality=95)
    return RenderedDocument(
        file_format=file_format.lower(),
        text_content=(
            f"[Image upload: format={fmt}, size={rotated.size[0]}x{rotated.size[1]}, "
            f"exif_orientation={exif_orientation}. Read all visible text, tables, headers, footnotes, and prices directly from the image.]"
        ),
        images=[(out.getvalue(), mime)],
        metadata={"orig_size": list(orig_size), "exif_orientation": exif_orientation},
    )


def render_eml(content: bytes) -> RenderedDocument:
    """Parse RFC822 .eml into headers, plain-text body, and MIME attachments."""
    msg = email.message_from_bytes(content, policy=policy.default)
    headers = [
        f"From: {msg.get('From', '')}",
        f"To: {msg.get('To', '')}",
        f"Subject: {msg.get('Subject', '')}",
        f"Date: {msg.get('Date', '')}",
    ]
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body_text = body_part.get_content() if body_part else ""

    attachments: list[tuple[str, bytes, str]] = []
    for part in msg.iter_attachments():
        fname = part.get_filename() or "attachment.bin"
        payload = part.get_payload(decode=True) or b""
        mime = part.get_content_type() or "application/octet-stream"
        attachments.append((fname, payload, mime))

    att_summary = f"[Attachments ({len(attachments)}): {', '.join(a[0] for a in attachments)}]" if attachments else "[No attachments]"
    return RenderedDocument(
        file_format="eml",
        text_content="\n".join(headers) + "\n\n" + body_text.strip() + "\n\n" + att_summary,
        attachments=attachments,
        metadata={"attachment_names": [a[0] for a in attachments], "subject": str(msg.get("Subject", ""))},
    )


def render_txt(content: bytes) -> RenderedDocument:
    """Decode plain-text email/reply safely."""
    text = content.decode("utf-8", errors="replace")
    return RenderedDocument(file_format="txt", text_content=text, metadata={"char_count": len(text)})


def render_document(content: bytes, file_format: str) -> RenderedDocument:
    """Dispatch document rendering strictly by validated format."""
    fmt = file_format.lower().lstrip(".")
    if fmt == "xlsx":
        return render_xlsx(content)
    if fmt == "pdf":
        return render_pdf(content)
    if fmt == "docx":
        return render_docx(content)
    if fmt in ("jpg", "jpeg", "png"):
        return render_image(content, fmt)
    if fmt == "eml":
        return render_eml(content)
    if fmt in ("txt", "csv"):
        return render_txt(content)
    raise ValueError(f"Unsupported document format: {file_format!r}")
