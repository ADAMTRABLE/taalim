"""Report card PDF, rendered from the term's locked results and the snapshot taken when the card was published."""
from __future__ import annotations

from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.assessments.models import CONDUCT_CHOICES, PromotionDecision, ReportCard, TermResult
from apps.branding.services import resolve
from apps.core import pdf
from apps.pupils.models import Enrollment
from apps.tenancy.models import GradingBand, GradingScale


def _num(x) -> str:
    if x is None:
        return "—"
    x = float(x)
    return f"{x:.0f}" if x == int(x) else f"{x:.1f}"


def _class_name(pupil, term) -> str:
    e = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year).select_related("class_level", "stream", "stream__class_level").order_by("-created_at").first()
    from apps.parent_portal.selectors import class_label
    return class_label(e)


def _grading_key(school_id, results=()) -> str:
    """The bands that produced these results (several scales: each is labelled by name)."""
    scales = []
    for r in results:
        if r.grading_scale_id and r.grading_scale not in scales:
            scales.append(r.grading_scale)
    if not scales:
        fallback = GradingScale.objects.filter(is_default=True).first()
        scales = [fallback] if fallback else []
    parts = []
    for scale in scales:
        bands = GradingBand.objects.filter(grading_scale=scale).order_by("-min_score")
        text = "  ·  ".join(f"{b.grade_label}: {b.min_score}–{b.max_score}" for b in bands)
        parts.append(f"{scale.name}: {text}" if len(scales) > 1 else text)
    return "   |   ".join(parts)


def _set_columns(results) -> list[str]:
    """Exam set names that appear in these results, in the school's order (empty when no result scheme was used)."""
    from apps.assessments.models import ExamSetType

    names = {k for r in results for k in (r.set_scores or {})}
    order = {t.name: t.sequence for t in ExamSetType.objects.filter(name__in=names)}
    return sorted(names, key=lambda n: (order.get(n, 99), n))


def report_context(card: ReportCard) -> dict:
    pupil, term = card.pupil, card.term
    results = list(TermResult.objects.filter(pupil=pupil, term=term).select_related("subject", "grading_scale").order_by("subject__name"))
    sets = _set_columns(results)
    layout = {}
    snap = (card.results_snapshot or {}).get("table")
    if snap and snap.get("scheme"):
        # Published with a result scheme: print from the snapshot taken at publication (each set's contribution, its percentage
        # when the layout shows it, the final result). Nothing here reads the live scheme, so a later edit cannot change the card.
        from apps.assessments.reports_render import _pupil_rows, grade_note, method_note, pending_note

        header, rows, widths, right = _pupil_rows(snap)
        layout = {"headers": header, "widths": widths, "right": right, "set_rows": rows,
                  "notes": [n for n in (grade_note(snap), method_note(snap), pending_note(snap)) if n], "status": snap["status"], "status_note": snap.get("status_note", "")}
    elif sets:  # an older card, published before snapshots: show each exam set's stored score as it always did
        width = max(12, int(57 / len(sets)))
        layout = {
            "headers": ["Subject", *sets, "Final", "Grade", "Position"],
            "widths": [52 * mm, *([width * mm] * len(sets)), 22 * mm, 20 * mm, 23 * mm],
            "right": tuple(range(1, len(sets) + 2)) + (len(sets) + 3,),
            "set_rows": [[r.subject.name, *[_num((r.set_scores or {}).get(n)) for n in sets], _num(r.final_score), r.grade_label or "—",
                          str(r.class_position) if r.class_position else "—"] for r in results],
        }
    return {
        **layout,
        "pupil_name": pupil.full_name, "admission_number": pupil.admission_number, "class_name": _class_name(pupil, term),
        "term_label": f"{term.academic_year.name} — {term.name}",
        "rows": layout.get("set_rows") or [[r.subject.name, _num(r.continuous_score), _num(r.exam_score), _num(r.final_score), r.grade_label or "—", str(r.class_position) if r.class_position else "—"] for r in results],
        "finals": [float(r.final_score) for r in results if r.final_score is not None],
        "attendance": card.attendance_percent_snapshot, "fee_balance": card.fee_balance_snapshot,
        "grading_key": (card.results_snapshot or {}).get("grading_key") or _grading_key(card.school_id, results),
        "conduct": dict(CONDUCT_CHOICES).get(card.conduct, ""), "class_comment": card.class_teacher_comment, "head_comment": card.head_teacher_comment,
        "next_term": card.next_term_begins, "promotion": dict(PromotionDecision.Decision.choices).get(card.promotion_decision, ""), "promotion_reason": card.promotion_reason,
        "footer": f"{pupil.full_name} · {term.academic_year.name} {term.name} · issued {card.generated_at:%d %b %Y}" + (f" (version {card.version})" if card.version > 1 else ""),
    }


def build_report_card(school, branding, ctx: dict, *, sample: bool = False) -> bytes:
    theme = pdf.Theme(branding.accent_color)
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph("PUPIL REPORT CARD", theme.h1), Spacer(1, 6)]
    if ctx.get("status") == "INTERIM":
        story += [Paragraph(f"<b>INTERIM (PROVISIONAL) RESULT</b>: {pdf.esc(ctx.get('status_note', ''))}", pdf.BODY), Spacer(1, 4)]
    story.append(pdf.key_value_grid([("Pupil", ctx["pupil_name"]), ("Admission no.", ctx["admission_number"]), ("Class", ctx["class_name"]), ("Term", ctx["term_label"])]))
    story.append(Spacer(1, 4))
    if ctx["rows"]:
        story.append(pdf.data_table(ctx.get("headers") or ["Subject", "Continuous", "Exam", "Final", "Grade", "Position"], ctx["rows"],
                                    ctx.get("widths") or [62 * mm, 25 * mm, 22 * mm, 22 * mm, 20 * mm, 23 * mm],
                                    right_cols=ctx.get("right") or (1, 2, 3, 5), theme=theme))
    else:
        story.append(Paragraph("No results were recorded for this term.", pdf.BODY))
    for note in ctx.get("notes", []):
        story += [Spacer(1, 3), Paragraph(pdf.esc(note), pdf.SMALL)]
    story.append(Spacer(1, 8))
    summary = []
    if ctx["finals"]:
        summary.append(("Average score", _num(sum(ctx["finals"]) / len(ctx["finals"]))))
    if ctx["attendance"] is not None:
        summary.append(("Attendance", f"{_num(ctx['attendance'])}%"))
    if ctx.get("conduct"):
        summary.append(("Conduct", ctx["conduct"]))
    if ctx["fee_balance"] is not None:
        summary.append(("Fees owed when issued", pdf.ugx(ctx["fee_balance"])))
    if summary:
        story += [pdf.key_value_grid(summary, cols=3), Spacer(1, 4)]
    if ctx["grading_key"]:
        story += [Paragraph("Grading key", theme.h2), Paragraph(pdf.esc(ctx["grading_key"]), pdf.SMALL), Spacer(1, 8)]
    def comment(title, text):
        body = Paragraph(pdf.esc(text), pdf.BODY) if text else Paragraph("_" * 98, pdf.SMALL)
        return [Paragraph(title, theme.h2), Spacer(1, 4 if text else 22), body, Spacer(1, 10)]
    story += comment("Class teacher’s comment", ctx.get("class_comment", "")) + comment("Head teacher’s comment", ctx.get("head_comment", ""))
    if ctx.get("promotion"):
        line = f"Year-end decision: {ctx['promotion']}" + (f" ({ctx['promotion_reason']})" if ctx.get("promotion_reason") else "")
        story += [Paragraph(pdf.esc(line), pdf.BODY), Spacer(1, 4)]
    if ctx.get("next_term"):
        story += [Paragraph(f"Next term begins: {ctx['next_term']:%A, %d %B %Y}", pdf.BODY), Spacer(1, 4)]
    if branding.report_footer_note:
        story += [Spacer(1, 10), Paragraph(pdf.esc(branding.report_footer_note), pdf.SMALL)]
    story += [Spacer(1, 18), Paragraph(f"{pdf.esc(branding.report_left_label)}: ____________________ &nbsp; {pdf.esc(branding.report_right_label)}: ____________________ &nbsp; Stamp:", pdf.BODY)]
    return pdf.build_pdf(story, title=f"Report card — {ctx['pupil_name']}", footer=f"{school.name} · {ctx['footer']}", watermark="INTERIM" if ctx.get("status") == "INTERIM" else ("SAMPLE" if sample else ""))


def render_report_card(card: ReportCard) -> tuple[str, bytes]:
    ctx = report_context(card)
    safe = "".join(c if c.isalnum() else "-" for c in ctx["pupil_name"]).strip("-").lower()
    return f"report-card-{safe}-{card.term.name.lower().replace(' ', '-')}.pdf", build_report_card(card.school, resolve(card.school_id), ctx)


def sample_report_card(school) -> bytes:
    ctx = {
        "pupil_name": "Sample Pupil", "admission_number": "SAMPLE/001", "class_name": "P5 Blue", "term_label": "2026 — Term 1",
        "rows": [["English", "70", "64", "66.5", "B", "3"], ["Mathematics", "85", "90", "88", "A", "1"], ["Science", "78", "81", "79.5", "B", "2"]],
        "finals": [66.5, 88, 79.5], "attendance": 94, "fee_balance": 0,
        "grading_key": _grading_key(school.id) or "A: 80–100  ·  B: 60–79  ·  C: 0–59",
        "footer": f"Sample Pupil · 2026 Term 1 · issued {timezone.localdate():%d %b %Y}",
        "conduct": "Very good", "class_comment": "A good term. With more practice, even better results are possible.", "head_comment": "Good progress. Keep working hard.",
        "next_term": None, "promotion": "", "promotion_reason": "",
    }
    return build_report_card(school, resolve(school.id), ctx, sample=True)
