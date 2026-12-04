"""Admission letter PDF for a child who has been offered (or has taken) a place."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.academics_structure.models import Term
from apps.branding.services import resolve
from apps.core import pdf
from apps.fees.models import FeeStructure
from apps.pupils.models import AdmissionApplication as App

REQUIREMENTS = [
    "A copy of the child’s birth certificate or baptism card",
    "The latest report card or transfer letter from the previous school (if any)",
    "Two recent passport-size photographs",
    "The child’s immunisation card",
    "Contact details of two adults who may collect the child",
]


def letter_context(a: App) -> dict:
    if a.status not in (App.Status.OFFERED, App.Status.ACCEPTED):
        raise ValidationError("A letter can only be printed once a place has been offered.")
    term = Term.objects.filter(academic_year=a.desired_academic_year).order_by("sequence").first() if a.desired_academic_year_id else None
    fees, total = [], 0
    if term and a.desired_class_level_id:
        fs = FeeStructure.objects.filter(term=term, status=FeeStructure.Status.PUBLISHED).filter(class_level__in=[a.desired_class_level, None]).first()
        if fs:
            fees = [(i.name, i.amount_minor_units) for i in fs.items.all()]
            total = sum(x[1] for x in fees)
    return {
        "reference": a.reference, "child": a.prospective_pupil_name, "guardian": a.guardian_name or "Parent / Guardian",
        "class_name": a.desired_class_level.name if a.desired_class_level_id else "", "year": a.desired_academic_year.name if a.desired_academic_year_id else "",
        "term_name": term.name if term else "", "term_start": term.start_date if term else None, "fees": fees, "total": total,
        "issued": a.decision_date or timezone.localdate(),
    }


def render_letter(a: App) -> tuple[str, bytes]:
    ctx, school = letter_context(a), a.school
    branding = resolve(a.school_id)
    theme = pdf.Theme(branding.accent_color)
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph("ADMISSION LETTER", theme.h1), Spacer(1, 4),
              pdf.key_value_grid([("Reference", ctx["reference"]), ("Date", ctx["issued"].strftime("%d %b %Y"))]), Spacer(1, 10),
              Paragraph(f"Dear {pdf.esc(ctx['guardian'])},", pdf.BODY), Spacer(1, 6)]
    where = f"<b>{pdf.esc(ctx['class_name'])}</b>" if ctx["class_name"] else "our school"
    when = f" for the <b>{pdf.esc(ctx['year'])}</b> academic year" if ctx["year"] else ""
    story.append(Paragraph(f"We are pleased to offer <b>{pdf.esc(ctx['child'])}</b> a place in {where}{when}.", pdf.BODY))
    if ctx["term_start"]:
        story.append(Paragraph(f"{pdf.esc(ctx['term_name'])} begins on <b>{ctx['term_start']:%A %d %B %Y}</b>.", pdf.BODY))
    if ctx["fees"]:
        story += [Spacer(1, 8), Paragraph(f"Fees for {pdf.esc(ctx['term_name'])}", theme.h2), Spacer(1, 3),
                  pdf.data_table(["Item", "Amount"], [[n, pdf.ugx(v)] for n, v in ctx["fees"]] + [["Total", pdf.ugx(ctx["total"])]],
                                 [110 * mm, 50 * mm], right_cols=(1,), theme=theme)]
    story += [Spacer(1, 8), Paragraph("Please bring on the first day", theme.h2), Spacer(1, 3)]
    story += [Paragraph(f"• {pdf.esc(r)}", pdf.BODY) for r in REQUIREMENTS]
    story += [Spacer(1, 8), Paragraph("Please confirm that you accept this place by contacting the school office.", pdf.BODY)]
    if branding.receipt_footer_note:
        story += [Spacer(1, 8), Paragraph(pdf.esc(branding.receipt_footer_note), pdf.SMALL)]
    story += [Spacer(1, 28), Paragraph(f"{pdf.esc(branding.report_right_label)}: ______________________________ &nbsp;&nbsp; Signature / stamp: ______________________", pdf.BODY)]
    data = pdf.build_pdf(story, title=f"Admission letter {ctx['reference']}", footer=f"{school.name} · Admission letter {ctx['reference']}")
    return f"admission-letter-{ctx['reference'] or 'draft'}.pdf", data
