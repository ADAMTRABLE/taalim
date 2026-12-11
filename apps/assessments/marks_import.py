"""Bulk marks: a downloadable template, and an upload that is previewed row by row before anything is saved."""
from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from openpyxl import Workbook, load_workbook

from apps.assessments.models import Assessment, AssessmentScore
from apps.assessments.services import assert_can_enter, assert_session_allows, enter_scores
from apps.pupils.models import Enrollment, Pupil

ABSENT = {"AB", "ABS", "ABSENT"}
EXCUSED = {"EX", "EXC", "EXCUSED"}
MAX_ROWS = 2000


def roster(assessment: Assessment):
    """Pupils actively enrolled in the assessment's stream or class level for the term's year, by name."""
    year = assessment.term.academic_year
    base = Enrollment.objects.filter(academic_year=year, status=Enrollment.Status.ACTIVE)
    if assessment.stream_id:
        base = base.filter(stream_id=assessment.stream_id)
    else:
        base = base.filter(class_level_id=assessment.class_level_id)
    return list(Pupil.objects.filter(enrollments__in=base).distinct().order_by("last_name", "first_name"))


def build_template(assessment: Assessment) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Marks"
    ws.append(["Admission number", "Pupil", f"Mark (out of {assessment.max_score})"])
    existing = {s.pupil_id: s for s in AssessmentScore.objects.filter(assessment=assessment)}
    for p in roster(assessment):
        s = existing.get(p.id)
        cell = "" if not s else (float(s.score) if s.status == "present" else ("AB" if s.status == "absent" else "EX"))
        ws.append([p.admission_number, p.full_name, cell])
    ws.column_dimensions["A"].width = 20; ws.column_dimensions["B"].width = 32; ws.column_dimensions["C"].width = 20
    help_ws = wb.create_sheet("How to fill")
    for line in [
        f"{assessment.name} - {assessment.subject.name} - {assessment.term.name}",
        f"Enter each pupil's mark in the Mark column, out of {assessment.max_score}.",
        "Write AB for a pupil who was absent (counts as 0). Write EX for an excused pupil (left out of the result).",
        "Leave the cell empty if the mark is not available yet. Do not change the admission numbers.",
    ]:
        help_ws.append([line])
    help_ws.column_dimensions["A"].width = 100
    out = io.BytesIO(); wb.save(out); return out.getvalue()


def _read_rows(filename: str, data: bytes) -> list[list]:
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        try:
            ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        except Exception:
            raise ValidationError("That file could not be read as an Excel workbook.")
        return [list(r) for r in ws.iter_rows(values_only=True)]
    if name.endswith(".csv") or name.endswith(".txt"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError("That CSV is not UTF-8. Save it as 'CSV UTF-8' and try again.")
        return list(csv.reader(io.StringIO(text)))
    raise ValidationError("Upload an Excel (.xlsx) or CSV file.")


def _find_columns(header: list) -> tuple[int, int]:
    lowered = [str(h or "").strip().lower() for h in header]
    adm = next((i for i, h in enumerate(lowered) if "admission" in h), None)
    mark = next((i for i, h in enumerate(lowered) if h.startswith(("mark", "score"))), None)
    if adm is None or mark is None:
        raise ValidationError("The first row must have the columns 'Admission number' and 'Mark'. Use the template.")
    return adm, mark


def preview(*, assessment: Assessment, filename: str, data: bytes, actor, reason: str = "") -> dict:
    """Check every row against the class and the rules. Nothing is saved."""
    assert_can_enter(actor=actor, assessment=assessment)
    assert_session_allows(actor=actor, assessment=assessment, reason=reason)
    rows = _read_rows(filename, data)
    if not rows:
        raise ValidationError("The file is empty.")
    adm_i, mark_i = _find_columns(rows[0])
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise ValidationError(f"The file has more than {MAX_ROWS} rows.")

    by_adm = {p.admission_number.strip().lower(): p for p in roster(assessment)}
    existing = {s.pupil_id: s for s in AssessmentScore.objects.filter(assessment=assessment)}
    seen: set = set()
    out = []
    for n, raw in enumerate(body, start=2):
        cells = list(raw) + [None] * (max(adm_i, mark_i) + 1 - len(raw))
        adm = str(cells[adm_i] if cells[adm_i] is not None else "").strip()
        mark_text = str(cells[mark_i]).strip() if cells[mark_i] is not None else ""
        if not adm and not mark_text:
            continue
        row = {"row": n, "admission_number": adm, "pupil_name": "", "mark": mark_text, "action": "", "status": "", "score": None, "error": ""}
        pupil = by_adm.get(adm.lower())
        if not pupil:
            row.update(action="error", error="This admission number is not in this class.")
        elif pupil.id in seen:
            row.update(pupil_name=pupil.full_name, action="error", error="This pupil appears twice in the file.")
        else:
            seen.add(pupil.id)
            row["pupil_name"] = pupil.full_name
            token = mark_text.upper()
            if mark_text == "":
                row.update(action="skip")
            elif token in ABSENT or token in EXCUSED:
                st = "absent" if token in ABSENT else "excused"
                row.update(status=st, score=None)
            else:
                try:
                    val = Decimal(mark_text.replace(",", "."))
                except InvalidOperation:
                    val = None
                if val is None:
                    row.update(action="error", error=f"“{mark_text}” is not a number. Use a mark, AB or EX.")
                elif val < 0 or val > assessment.max_score:
                    row.update(action="error", error=f"The mark must be between 0 and {assessment.max_score}.")
                else:
                    row.update(status="present", score=val)
            if not row["action"]:
                prev = existing.get(pupil.id)
                same = prev and prev.status == row["status"] and prev.score == row["score"]
                row["action"] = "unchanged" if same else ("change" if prev else "new")
            row["pupil_id"] = str(pupil.id)
        out.append(row)
    summary = {k: sum(1 for r in out if r["action"] == k) for k in ("new", "change", "unchanged", "skip", "error")}
    return {"rows": out, "summary": summary}


@transaction.atomic
def apply(*, assessment: Assessment, filename: str, data: bytes, actor, reason: str = "") -> dict:
    """Save a clean file. All or nothing: any error row means nothing is saved."""
    result = preview(assessment=assessment, filename=filename, data=data, actor=actor, reason=reason)
    if result["summary"]["error"]:
        return {**result, "applied": False}
    pupils = {str(p.id): p for p in roster(assessment)}
    for r in result["rows"]:
        if r["action"] in ("new", "change"):
            enter_scores(assessment=assessment, pupil=pupils[r["pupil_id"]], score=r["score"], status=r["status"], actor=actor, reason=reason)
    return {**result, "applied": True}
