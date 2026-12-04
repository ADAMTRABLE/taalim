"""Fee statement: every charge, discount and payment on a pupil's account, in date order, with a running balance."""
from __future__ import annotations

from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.branding.services import resolve
from apps.core import pdf
from apps.fees.models import Invoice, InvoiceLine
from apps.fees.services import get_outstanding_balance
from apps.payments.models import Payment
from apps.payments.services import credit_available
from apps.pupils.models import Enrollment

CHARGES = (InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC)


def statement_context(pupil) -> dict:
    events = []  # (sort date, order, description, charge, credit)
    for inv in Invoice.objects.filter(pupil=pupil).exclude(status=Invoice.Status.VOID).select_related("term__academic_year").prefetch_related("lines"):
        label = f"{inv.term.academic_year.name} {inv.term.name}"
        for line in inv.lines.all():
            d = timezone.localtime(line.created_at).date()
            if line.line_type in CHARGES:
                events.append((d, 0, f"{label}: {line.description}", line.amount_minor_units, 0))
            else:
                events.append((d, 1, f"{label}: {line.description} (discount)", 0, line.amount_minor_units))
    payments = Payment.objects.filter(pupil=pupil, status=Payment.Status.CONFIRMED).select_related("receipt")
    for p in payments:
        r = getattr(p, "receipt", None)
        d = timezone.localtime(p.paid_at).date() if p.paid_at else timezone.localdate()
        events.append((d, 2, f"Payment — {p.method.replace('_', ' ')}" + (f" (receipt {r.receipt_number})" if r else ""), 0, p.amount_minor_units))
    events.sort(key=lambda e: (e[0], e[1]))
    balance, rows = 0, []
    billed = discounts = paid = 0
    for d, kind, desc, charge, credit in events:
        balance += charge - credit
        billed += charge
        discounts += credit if kind == 1 else 0
        paid += credit if kind == 2 else 0
        rows.append([d.strftime("%d %b %Y"), desc, charge, credit, balance])
    e = Enrollment.objects.filter(pupil=pupil, status="active").select_related("class_level", "stream", "stream__class_level").order_by("-start_date").first()
    from apps.parent_portal.selectors import class_label
    return {"pupil_name": pupil.full_name, "admission_number": pupil.admission_number, "class_name": class_label(e),
            "rows": rows, "billed": billed, "discounts": discounts, "paid": paid,
            "owed": max(get_outstanding_balance(pupil), 0), "credit": credit_available(pupil)}


def build_statement(school, branding, ctx: dict, *, sample: bool = False) -> bytes:
    theme = pdf.Theme(branding.accent_color)
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph("STATEMENT OF FEES", theme.h1), Spacer(1, 6)]
    story.append(pdf.key_value_grid([("Pupil", ctx["pupil_name"]), ("Admission no.", ctx["admission_number"]),
                                     ("Class", ctx["class_name"]), ("Statement date", timezone.localdate().strftime("%d %b %Y"))]))
    story.append(Spacer(1, 8))
    rows = [[d, desc, pdf.ugx(c) if c else "", pdf.ugx(cr) if cr else "", pdf.ugx(b)] for d, desc, c, cr, b in ctx["rows"]]
    if rows:
        story.append(pdf.data_table(["Date", "Details", "Charged", "Paid / discounted", "Balance"], rows,
                                    [22 * mm, 54 * mm, 34 * mm, 34 * mm, 34 * mm], right_cols=(2, 3, 4), theme=theme))
    else:
        story.append(Paragraph("Nothing has been charged to this pupil yet.", pdf.BODY))
    story += [Spacer(1, 10), pdf.key_value_grid([
        ("Total charged", pdf.ugx(ctx["billed"])), ("Discounts and bursaries", pdf.ugx(ctx["discounts"])),
        ("Total paid", pdf.ugx(ctx["paid"])), ("Balance owed", pdf.ugx(ctx["owed"])),
    ] + ([("Credit held on account", pdf.ugx(ctx["credit"]))] if ctx["credit"] else []))]
    if branding.receipt_footer_note:
        story += [Spacer(1, 10), Paragraph(pdf.esc(branding.receipt_footer_note), pdf.SMALL)]
    return pdf.build_pdf(story, title=f"Fee statement {ctx['pupil_name']}", footer=f"{school.name} · Fee statement · {ctx['pupil_name']}", watermark="SAMPLE" if sample else "")


def render_statement(pupil) -> tuple[str, bytes]:
    ctx = statement_context(pupil)
    return f"fee-statement-{pupil.admission_number.replace('/', '-')}.pdf", build_statement(pupil.school, resolve(pupil.school_id), ctx)
