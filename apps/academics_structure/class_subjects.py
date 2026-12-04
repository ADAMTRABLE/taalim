"""
Which subjects each class takes in an academic year (`ClassSubject`), managed in bulk.

One place for every way a school sets this up: one subject to all classes, all subjects to one class, everything to
everything, or any subjects x any classes. Exam paper generation, mark entry and results all read these rows, so this
is the setup they depend on. It never makes a second table: it only creates and removes `ClassSubject` rows.

Safe to repeat: adding what is already there changes nothing. Adding never removes anything. Removing touches only the
subject x class pairs named. A closed academic year is history and cannot be changed.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Subject
from apps.core.audit import log_change


def _year(year_id) -> AcademicYear:
    year = AcademicYear.objects.filter(id=year_id).first()
    if year is None:
        raise ValidationError("That academic year does not exist.")
    return year


def _editable_year(year_id) -> AcademicYear:
    year = _year(year_id)
    if year.status == AcademicYear.Status.CLOSED:
        raise ValidationError(f"{year.name} is closed, so its subjects are history and cannot be changed. Choose an open year.")
    return year


def _pick(model, ids, everything: bool, what: str) -> list:
    if everything:
        rows = list(model.objects.all().order_by("name") if model is Subject else model.objects.all().order_by("sequence", "name"))
    else:
        wanted = set(ids or [])
        rows = list(model.objects.filter(id__in=wanted))
        if len(rows) != len(wanted):
            raise ValidationError(f"One of the chosen {what} does not exist.")
    if not rows:
        raise ValidationError(f"Choose at least one of the {what}." if not everything else f"There are no {what} set up yet.")
    return rows


def assign(*, actor, academic_year, subjects=None, class_levels=None, all_subjects=False, all_class_levels=False, dry_run=False) -> dict:
    """Give every chosen subject to every chosen class for the year. Adds only what is missing."""
    year = _editable_year(academic_year)
    subs = _pick(Subject, subjects, all_subjects, "subjects")
    levels = _pick(ClassLevel, class_levels, all_class_levels, "classes")
    existing = set(ClassSubject.objects.filter(academic_year=year, subject__in=subs, class_level__in=levels).values_list("class_level_id", "subject_id"))
    missing = [(lv, s) for lv in levels for s in subs if (lv.id, s.id) not in existing]
    result = {"academic_year": str(year.id), "subjects": len(subs), "class_levels": len(levels), "pairs": len(subs) * len(levels),
              "created": len(missing), "already_assigned": len(subs) * len(levels) - len(missing), "dry_run": bool(dry_run),
              "classes": [lv.name for lv in levels], "subject_names": [s.name for s in subs]}
    if dry_run or not missing:
        return result
    with transaction.atomic():
        ClassSubject.objects.bulk_create(
            [ClassSubject(school_id=year.school_id, class_level=lv, subject=s, academic_year=year, created_by=actor) for lv, s in missing],
            ignore_conflicts=True,  # a second request racing this one must not fail or duplicate
        )
        log_change(actor=actor, action="create", table_name="class_subject", record_id=str(year.id), previous_value=None,
                   new_value={"year": year.name, "created": len(missing), "classes": result["classes"], "subjects": result["subject_names"]}, school_id=year.school_id)
    return result


def remove(*, actor, academic_year, subjects=None, class_levels=None, all_subjects=False, all_class_levels=False, dry_run=False) -> dict:
    """Take the chosen subjects off the chosen classes for the year. Nothing else changes; marks already entered are kept."""
    from apps.assessments.models import Assessment

    year = _editable_year(academic_year)
    subs = _pick(Subject, subjects, all_subjects, "subjects")
    levels = _pick(ClassLevel, class_levels, all_class_levels, "classes")
    rows = ClassSubject.objects.filter(academic_year=year, subject__in=subs, class_level__in=levels)
    count = rows.count()
    used = Assessment.objects.filter(term__academic_year=year, subject__in=subs, class_level__in=levels).count()
    result = {"academic_year": str(year.id), "removed": count, "not_assigned": len(subs) * len(levels) - count, "dry_run": bool(dry_run),
              "assessments_kept": used, "classes": [lv.name for lv in levels], "subject_names": [s.name for s in subs]}
    if dry_run or not count:
        return result
    with transaction.atomic():
        rows.delete()
        log_change(actor=actor, action="delete", table_name="class_subject", record_id=str(year.id),
                   previous_value={"year": year.name, "removed": count, "classes": result["classes"], "subjects": result["subject_names"]}, new_value=None, school_id=year.school_id)
    return result


def summary(*, academic_year) -> dict:
    """Everything the Subjects per class screen shows, for one year, in one call."""
    year = _year(academic_year)
    subjects = list(Subject.objects.all().order_by("name"))
    levels = list(ClassLevel.objects.all().order_by("sequence", "name"))
    pairs = list(ClassSubject.objects.filter(academic_year=year).values_list("class_level_id", "subject_id"))
    by_level: dict = {}
    for lv, s in pairs:
        by_level.setdefault(lv, set()).add(s)
    used_subjects = {s for _, s in pairs}
    rows = []
    for lv in levels:
        n = len(by_level.get(lv.id, ()))
        status = "none" if n == 0 else ("all" if subjects and n == len(subjects) else "configured")
        rows.append({"id": str(lv.id), "name": lv.name, "assigned": n, "status": status, "subjects": sorted(str(s) for s in by_level.get(lv.id, ()))})
    return {
        "academic_year": {"id": str(year.id), "name": year.name, "status": year.status, "is_current": year.is_current},
        "subjects": [{"id": str(s.id), "name": s.name, "code": s.code, "is_thematic_group": s.is_thematic_group} for s in subjects],
        "class_levels": rows,
        "assignments": [[str(lv), str(s)] for lv, s in pairs],
        "totals": {"subjects": len(subjects), "class_levels": len(levels), "assignments": len(pairs)},
        "unassigned_subjects": [{"id": str(s.id), "name": s.name} for s in subjects if s.id not in used_subjects],
        "classes_without_subjects": [r["name"] for r in rows if r["assigned"] == 0],
    }
