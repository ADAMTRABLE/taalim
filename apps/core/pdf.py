"""
Shared PDF building blocks (reportlab). PDFs are rendered on demand from
live records and never stored, so they cannot drift from the data and
there is no file storage to secure. Every piece of user-supplied text goes
through `esc()` because reportlab parses paragraph text as markup.
"""
from __future__ import annotations

import io
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

INK = colors.HexColor("#1b2a3a")
GREEN = colors.HexColor("#1f3d2f")
MUTED = colors.HexColor("#5a6673")
RULE = colors.HexColor("#c9ced4")
TINT = colors.HexColor("#f1f3f1")

_FONT, _BOLD = "Helvetica", "Helvetica-Bold"
for _regular, _bold in [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]:
    if os.path.exists(_regular) and os.path.exists(_bold):
        pdfmetrics.registerFont(TTFont("SMS-Sans", _regular))
        pdfmetrics.registerFont(TTFont("SMS-Sans-Bold", _bold))
        _FONT, _BOLD = "SMS-Sans", "SMS-Sans-Bold"  # covers accented names; Helvetica is the safe fallback


def esc(text) -> str:
    return escape(str(text if text is not None else ""))


def ugx(n: int | None) -> str:
    return f"UGX {int(n or 0):,}"


def style(name="body", **kw) -> ParagraphStyle:
    base = dict(fontName=_FONT, fontSize=10, leading=13, textColor=INK)
    base.update(kw)
    return ParagraphStyle(name, **base)


BODY = style()
SMALL = style("small", fontSize=8.5, leading=11, textColor=MUTED)
LABEL = style("label", fontSize=8, leading=10, textColor=MUTED, fontName=_BOLD)
H1 = style("h1", fontName=_BOLD, fontSize=17, leading=21, textColor=GREEN)
H2 = style("h2", fontName=_BOLD, fontSize=11, leading=14, textColor=GREEN)
CELL_R = style("cellr", alignment=2)
BOLD = _BOLD
FONT = _FONT


class Theme:
    """The school's accent colour applied to headings, rules and table headers."""

    def __init__(self, accent_hex: str | None = None):
        self.accent = colors.HexColor(accent_hex) if accent_hex else GREEN
        self.h1 = style("h1t", fontName=_BOLD, fontSize=17, leading=21, textColor=self.accent)
        self.h2 = style("h2t", fontName=_BOLD, fontSize=11, leading=14, textColor=self.accent)


def _image(data: bytes, max_w: float, max_h: float) -> Image:
    from reportlab.lib.utils import ImageReader

    iw, ih = ImageReader(io.BytesIO(data)).getSize()
    scale = min(max_w / iw, max_h / ih)
    return Image(io.BytesIO(data), width=iw * scale, height=ih * scale)


def letterhead(school, branding=None, theme: Theme | None = None) -> list:
    """
    The top of every document. A school's uploaded letterhead banner replaces the printed name and
    contact lines; otherwise an uploaded logo sits beside them; otherwise text only.
    """
    theme = theme or Theme(getattr(branding, "accent_color", None))
    banner = getattr(branding, "letterhead_data", None)
    logo = getattr(branding, "logo_data", None)
    rule = Table([[""]], colWidths=[174 * mm], rowHeights=[2])
    rule.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.2, theme.accent)]))
    if banner:
        img = _image(banner, 174 * mm, 38 * mm)
        img.hAlign = "CENTER"
        return [img, Spacer(1, 4), rule, Spacer(1, 10)]
    lines = [Paragraph(esc(school.name), style("sname", fontName=_BOLD, fontSize=15, leading=18, textColor=theme.accent))]
    if school.motto:
        lines.append(Paragraph(f"<i>{esc(school.motto)}</i>", SMALL))
    contact = " · ".join(x for x in [school.address.replace("\n", ", ") if school.address else "", school.phone, school.email] if x)
    if contact:
        lines.append(Paragraph(esc(contact), SMALL))
    if school.registration_number:
        lines.append(Paragraph(f"Registration no. {esc(school.registration_number)}", SMALL))
    if logo:
        head = Table([[_image(logo, 24 * mm, 24 * mm), lines]], colWidths=[30 * mm, 144 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        return [head, Spacer(1, 4), rule, Spacer(1, 10)]
    return lines + [Spacer(1, 4), rule, Spacer(1, 10)]


def key_value_grid(pairs: list[tuple[str, str]], cols: int = 2) -> Table:
    """Small label-over-value blocks laid out in `cols` columns."""
    cells, row = [], []
    for label, value in pairs:
        row.append([Paragraph(esc(label).upper(), LABEL), Paragraph(esc(value) or "—", BODY)])
        if len(row) == cols:
            cells.append(row); row = []
    if row:
        row += [""] * (cols - len(row)); cells.append(row)
    t = Table(cells, colWidths=[174 * mm / cols] * cols)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def data_table(header: list[str], rows: list[list], widths: list[float], right_cols: tuple[int, ...] = (), theme: Theme | None = None) -> Table:
    accent = (theme or Theme()).accent
    head = [Paragraph(esc(h), style("th", fontName=_BOLD, fontSize=8.5, textColor=colors.white, alignment=2 if i in right_cols else 0)) for i, h in enumerate(header)]
    body = [[Paragraph(esc(c), style("td", alignment=2 if i in right_cols else 0)) for i, c in enumerate(r)] for r in rows]
    t = Table([head] + body, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), accent), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TINT]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def build_pdf(story: list, *, title: str, footer: str = "", watermark: str = "") -> bytes:
    buffer = io.BytesIO()

    def decorate(canvas, doc):
        canvas.saveState()
        if watermark:
            canvas.setFont(_BOLD, 70); canvas.setFillColor(colors.Color(0.75, 0.15, 0.15, alpha=0.16))
            canvas.translate(A4[0] / 2, A4[1] / 2); canvas.rotate(35); canvas.drawCentredString(0, 0, watermark)
            canvas.rotate(-35); canvas.translate(-A4[0] / 2, -A4[1] / 2)
        canvas.setFont(_FONT, 7.5); canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, footer)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title=title, author="School Management System")
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()
