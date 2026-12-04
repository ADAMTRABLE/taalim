"""Results analysis: class mark sheet, subject analysis, top / improved pupils, Excel and PDF exports, pupil transcript."""
from __future__ import annotations

import io
from statistics import mean, median

from django.core.exceptions import ValidationError
from django.db.models import Q
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.academics_structure.models import Term
from apps.assessments.annual import get_policy
from apps.assessments.models import AnnualResult, PromotionDecision, TermResult
from apps.branding.services import resolve
from apps.core import pdf
from apps.pupils.models import Enrollment, Pupil

TOP_N = 5


def _roster(term, stream, class_level):
    base = Enrollment.objects.filter(academic_year=term.academic_year)
    base = base.filter(stream=stream) if stream else base.filter(Q(class_level=class_level) | Q(stream__class_level=class_level))
    return list(Pupil.objects.filter(enrollments__in=base).distinct().order_by("last_name", "first_name"))


def _dense_positions(values: dict) -> dict:
    ranked = sorted({v for v in values.values() if v is not None}, reverse=True)
    return {k: (ranked.index(v) + 1 if v is not None else None) for k, v in values.items()}


def class_sheet(*, term: Term, stream=None, class_level=None) -> dict:
    pupils = _roster(term, stream, class_level)
    rows = TermResult.objects.filter(term=term, pupil__in=pupils).select_related("subject")
    subjects = sorted({r.subject.name for r in rows})
    by = {}
    for r in rows:
        by.setdefault(r.pupil_id, {})[r.subject.name] = {"score": float(r.final_score) if r.final_score is not None else None, "grade": r.grade_label}
    avg = {}
    for p in pupils:
        vals = [m["score"] for m in by.get(p.id, {}).values() if m["score"] is not None]
        avg[p.id] = round(mean(vals), 1) if vals else None
    pos = _dense_positions(avg)
    out = [{"pupil": str(p.id), "name": p.full_name, "admission_number": p.admission_number, "marks": by.get(p.id, {}), "average": avg[p.id], "position": pos[p.id]} for p in pupils]
    out.sort(key=lambda r: (r["position"] is None, r["position"] or 0, r["name"]))
    return {"term": term.name, "subjects": subjects, "pupils": out}


def subject_analysis(*, term: Term, stream=None, class_level=None) -> list[dict]:
    pupils = _roster(term, stream, class_level)
    pass_mark = float(get_policy(term.school_id).promotion_subject_min)
    per: dict[str, list] = {}
    for r in TermResult.objects.filter(term=term, pupil__in=pupils, final_score__isnull=False).select_related("subject"):
        per.setdefault(r.subject.name, []).append((float(r.final_score), r.grade_label or "—"))
    out = []
    for name in sorted(per):
        vals = [v for v, _ in per[name]]
        dist: dict[str, int] = {}
        for _, g in per[name]:
            dist[g] = dist.get(g, 0) + 1
        out.append({"subject": name, "pupils": len(vals), "mean": round(mean(vals), 1), "median": round(median(vals), 1), "highest": max(vals), "lowest": min(vals),
                    "pass_mark": pass_mark, "pass_rate": round(100 * sum(1 for v in vals if v >= pass_mark) / len(vals)), "distribution": dist})
    return out


def _previous_term(term: Term):
    return Term.objects.filter(school_id=term.school_id, start_date__lt=term.start_date).order_by("-start_date").first()


def highlights(*, term: Term, stream=None, class_level=None) -> dict:
    sheet = class_sheet(term=term, stream=stream, class_level=class_level)
    scored = [p for p in sheet["pupils"] if p["average"] is not None]
    top = [{"name": p["name"], "average": p["average"]} for p in scored[:TOP_N]]
    support = [{"name": p["name"], "average": p["average"]} for p in sorted(scored, key=lambda p: p["average"])[:TOP_N]]
    prev = _previous_term(term)
    improved = []
    if prev:
        # Compare the same pupils: their previous-term marks, for pupils in this class now.
        pupils_now = {p["pupil"]: p for p in scored}
        prev_rows = TermResult.objects.filter(term=prev, pupil_id__in=list(pupils_now), final_score__isnull=False)
        sums: dict = {}
        for r in prev_rows:
            sums.setdefault(str(r.pupil_id), []).append(float(r.final_score))
        before = {k: mean(v) for k, v in sums.items()}
        deltas = [{"name": pupils_now[k]["name"], "before": round(before[k], 1), "after": pupils_now[k]["average"], "change": round(pupils_now[k]["average"] - before[k], 1)} for k in pupils_now if k in before]
        improved = sorted([d for d in deltas if d["change"] > 0], key=lambda d: -d["change"])[:TOP_N]
    return {"top": top, "improved": improved, "needs_support": support, "previous_term": prev.name if prev else None}


def build_workbook(*, term: Term, stream=None, class_level=None, title: str) -> bytes:
    sheet = class_sheet(term=term, stream=stream, class_level=class_level)
    wb = Workbook(); ws = wb.active; ws.title = "Mark sheet"
    ws.append([title]); ws["A1"].font = Font(bold=True, size=13); ws.append([])
    head = ["Pos.", "Admission no.", "Pupil"] + sheet["subjects"] + ["Average"]
    ws.append(head)
    for c in ws[3]: c.font = Font(bold=True)
    for p in sheet["pupils"]:
        ws.append([p["position"], p["admission_number"], p["name"]] + [(p["marks"].get(s) or {}).get("score") for s in sheet["subjects"]] + [p["average"]])
    ws.column_dimensions["B"].width = 18; ws.column_dimensions["C"].width = 28
    sa = wb.create_sheet("Subject analysis")
    sa.append(["Subject", "Pupils", "Mean", "Median", "Highest", "Lowest", "Pass rate %", "Grades"])
    for c in sa[1]: c.font = Font(bold=True)
    for s in subject_analysis(term=term, stream=stream, class_level=class_level):
        sa.append([s["subject"], s["pupils"], s["mean"], s["median"], s["highest"], s["lowest"], s["pass_rate"], ", ".join(f"{g}: {n}" for g, n in sorted(s["distribution"].items()))])
    sa.column_dimensions["A"].width = 24; sa.column_dimensions["H"].width = 50
    h = highlights(term=term, stream=stream, class_level=class_level)
    hs = wb.create_sheet("Top and improved")
    hs.append(["Top pupils"]); hs["A1"].font = Font(bold=True)
    for p in h["top"]: hs.append([p["name"], p["average"]])
    hs.append([]); hs.append([f"Most improved since {h['previous_term'] or 'the previous term'}"]); hs.cell(hs.max_row, 1).font = Font(bold=True)
    for p in h["improved"]: hs.append([p["name"], p["before"], p["after"], p["change"]])
    hs.append([]); hs.append(["Needing support"]); hs.cell(hs.max_row, 1).font = Font(bold=True)
    for p in h["needs_support"]: hs.append([p["name"], p["average"]])
    hs.column_dimensions["A"].width = 30
    out = io.BytesIO(); wb.save(out); return out.getvalue()


def class_sheet_pdf(*, school, term: Term, stream=None, class_level=None, title: str) -> bytes:
    branding = resolve(school.id); theme = pdf.Theme(branding.accent_color)
    sheet = class_sheet(term=term, stream=stream, class_level=class_level)
    story = pdf.letterhead(school, branding, theme) + [Paragraph(pdf.esc(f"CLASS MARK SHEET — {title}"), theme.h1), Paragraph(pdf.esc(term.name), pdf.BODY), Spacer(1, 6)]
    n = len(sheet["subjects"])
    avail = 178 * mm - 10 * mm - 38 * mm - 16 * mm
    sub_w = max(12 * mm, avail / max(n, 1))
    header = ["Pos.", "Pupil"] + [s[:9] for s in sheet["subjects"]] + ["Avg"]
    rows = [[str(p["position"] or "—"), p["name"]] + [("—" if (p["marks"].get(s) or {}).get("score") is None else f"{p['marks'][s]['score']:g}") for s in sheet["subjects"]] + ["—" if p["average"] is None else f"{p['average']:g}"] for p in sheet["pupils"]]
    story.append(pdf.data_table(header, rows, [10 * mm, 38 * mm] + [sub_w] * n + [16 * mm], right_cols=tuple(range(2, n + 3)), theme=theme))
    return pdf.build_pdf(story, title=f"Mark sheet {title}", footer=f"{school.name} · {title} · {term.name}")


def transcript_pdf(*, school, pupil: Pupil) -> bytes:
    branding = resolve(school.id); theme = pdf.Theme(branding.accent_color)
    story = pdf.letterhead(school, branding, theme) + [Paragraph("ACADEMIC TRANSCRIPT", theme.h1), Spacer(1, 4)]
    story.append(pdf.key_value_grid([("Pupil", pupil.full_name), ("Admission no.", pupil.admission_number)]))
    results = list(TermResult.objects.filter(pupil=pupil, is_locked=True).select_related("subject", "term__academic_year").order_by("term__academic_year__name", "term__sequence", "subject__name"))
    if not results:
        story += [Spacer(1, 8), Paragraph("No published results yet.", pdf.BODY)]
    years: dict = {}
    for r in results:
        years.setdefault(r.term.academic_year, {}).setdefault(r.term, []).append(r)
    for year, terms in years.items():
        story += [Spacer(1, 8), Paragraph(pdf.esc(f"Year {year.name}"), theme.h2)]
        rows = []
        for term, rs in terms.items():
            for r in rs:
                rows.append([term.name, r.subject.name, "—" if r.final_score is None else f"{r.final_score:g}", r.grade_label or "—", str(r.class_position) if r.class_position else "—"])
        story.append(pdf.data_table(["Term", "Subject", "Final", "Grade", "Position"], rows, [30 * mm, 70 * mm, 24 * mm, 24 * mm, 24 * mm], right_cols=(2, 4), theme=theme))
        ann = list(AnnualResult.objects.filter(pupil=pupil, academic_year=year).select_related("subject").order_by("subject__name"))
        if ann:
            story += [Spacer(1, 4), Paragraph("Year-end result", theme.h2),
                      pdf.data_table(["Subject", "Year result", "Grade"], [[a.subject.name, f"{a.final_score:g}", a.grade_label or "—"] for a in ann], [90 * mm, 40 * mm, 40 * mm], right_cols=(1,), theme=theme)]
        d = PromotionDecision.objects.filter(pupil=pupil, academic_year=year).first()
        if d:
            story += [Spacer(1, 4), Paragraph(pdf.esc(f"Decision: {d.get_decision_display()}" + (f" ({d.reason})" if d.reason else "")), pdf.BODY)]
    return pdf.build_pdf(story, title=f"Transcript {pupil.full_name}", footer=f"{school.name} · {pupil.full_name} · transcript")
