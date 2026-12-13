"""
Step 2 — teacher assignment rules, matrix, copy-forward and workload.

Placement = a stream, or a class level with no streams (never both).
Rules enforced here (not scattered over views):
  * the teacher must be active and hold a teaching-capable role;
  * the stream must belong to the term's academic year;
  * if the class level has a declared subject list for that year, the
    subject must be on it;
  * one teacher per subject per class per term (a class-level assignment
    and a stream assignment of the same class overlap);
  * one class teacher per class per term.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics_structure.models import ClassLevel, ClassSubject, Stream, Subject, Term
from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.staff.models import Staff, TeacherAssignment

TEACHING_ROLES = {
    UserAccount.Role.TEACHER, UserAccount.Role.CLASS_TEACHER,
    UserAccount.Role.HEAD_TEACHER, UserAccount.Role.DEPUTY_HEAD_TEACHER,
}


def _placement_label(stream, class_level) -> str:
    return stream.display_name if stream else class_level.name


def _overlap(qs, *, stream, class_level):
    """Assignments covering the same pupils: same stream, or the class level
    that contains the stream, or any stream of the class level."""
    from django.db.models import Q
    if stream:
        return qs.filter(Q(stream=stream) | Q(class_level_id=stream.class_level_id))
    return qs.filter(Q(class_level=class_level) | Q(stream__class_level=class_level))


def check_assignment(*, staff, subject, term, stream=None, class_level=None, is_class_teacher=False, exclude_id=None):
    if bool(stream) == bool(class_level):
        raise ValidationError("Choose either a stream or a class, not both and not neither.")
    if staff.employment_status != Staff.EmploymentStatus.ACTIVE:
        raise ValidationError(f"{staff.full_name} is not an active staff member.")
    if staff.user_account.role not in TEACHING_ROLES:
        raise ValidationError(f"{staff.full_name} is not a teaching role and cannot be assigned classes.")
    level = stream.class_level if stream else class_level
    if stream and stream.academic_year_id != term.academic_year_id:
        raise ValidationError(f"{_placement_label(stream, None)} belongs to a different academic year than {term.name}.")
    offered = ClassSubject.objects.filter(class_level=level, academic_year_id=term.academic_year_id)
    if offered.exists() and not offered.filter(subject=subject).exists():
        raise ValidationError(f"{subject.name} is not offered in {level.name} for {term.academic_year.name}.")

    where = _placement_label(stream, class_level)
    same = TeacherAssignment.objects.filter(term=term).select_related("staff", "subject", "stream__class_level", "class_level")
    if exclude_id:
        same = same.exclude(id=exclude_id)
    clash = _overlap(same.filter(subject=subject), stream=stream, class_level=class_level).first()
    if clash:
        if clash.staff_id == staff.id:
            raise ValidationError(f"{staff.full_name} is already assigned {subject.name} in {where}.")
        raise ValidationError(
            f"{subject.name} in {where} is already taught by {clash.staff.full_name}. Remove that assignment first."
        )
    if is_class_teacher:
        other = _overlap(same.filter(is_class_teacher=True), stream=stream, class_level=class_level).exclude(staff=staff).first()
        if other:
            raise ValidationError(f"{other.staff.full_name} is already the class teacher of {where}.")


def _snap(a: TeacherAssignment) -> dict:
    return {"staff": str(a.staff_id), "subject": str(a.subject_id), "term": str(a.term_id),
            "stream": str(a.stream_id) if a.stream_id else None,
            "class_level": str(a.class_level_id) if a.class_level_id else None,
            "is_class_teacher": a.is_class_teacher}


@transaction.atomic
def create_assignment(*, actor, staff, subject, term, stream=None, class_level=None, is_class_teacher=False):
    check_assignment(staff=staff, subject=subject, term=term, stream=stream, class_level=class_level,
                     is_class_teacher=is_class_teacher)
    a = TeacherAssignment.objects.create(
        school_id=actor.school_id, staff=staff, subject=subject, term=term, stream=stream,
        class_level=class_level, is_class_teacher=is_class_teacher, created_by=actor)
    log_change(actor=actor, action="create", table_name="teacher_assignment", record_id=str(a.id),
               new_value=_snap(a), school_id=actor.school_id)
    return a


@transaction.atomic
def update_assignment(*, actor, assignment, staff, subject, term, stream=None, class_level=None, is_class_teacher=False):
    check_assignment(staff=staff, subject=subject, term=term, stream=stream, class_level=class_level,
                     is_class_teacher=is_class_teacher, exclude_id=assignment.id)
    before = _snap(assignment)
    assignment.staff, assignment.subject, assignment.term = staff, subject, term
    assignment.stream, assignment.class_level, assignment.is_class_teacher = stream, class_level, is_class_teacher
    assignment.save()
    log_change(actor=actor, action="update", table_name="teacher_assignment", record_id=str(assignment.id),
               previous_value=before, new_value=_snap(assignment), school_id=actor.school_id)
    return assignment


@transaction.atomic
def delete_assignment(*, actor, assignment):
    # Marks already entered stay (they are history); we only warn via the audit trail.
    before = _snap(assignment)
    rid = str(assignment.id)
    assignment.delete()
    log_change(actor=actor, action="delete", table_name="teacher_assignment", record_id=rid,
               previous_value=before, school_id=actor.school_id)


def matrix(*, term: Term) -> dict:
    """Coverage grid for a term: one row per class/stream, one column per subject."""
    streams = list(Stream.objects.filter(academic_year_id=term.academic_year_id).select_related("class_level"))
    with_streams = {s.class_level_id for s in streams}
    levels = [l for l in ClassLevel.objects.all() if l.id not in with_streams]
    offered: dict = {}
    for cs in ClassSubject.objects.filter(academic_year_id=term.academic_year_id):
        offered.setdefault(cs.class_level_id, set()).add(cs.subject_id)
    assignments = list(TeacherAssignment.objects.filter(term=term).select_related("staff"))
    subjects = list(Subject.objects.order_by("name"))
    all_offered = set().union(*offered.values()) if offered else set()
    # With no declared curriculum we show every subject that is actually assigned.
    used = {a.subject_id for a in assignments}
    cols = [s for s in subjects if s.id in all_offered or s.id in used] or subjects

    rows = []
    placements = [(s, None) for s in streams] + [(None, l) for l in levels]
    placements.sort(key=lambda p: ((p[0].class_level.sequence if p[0] else p[1].sequence), p[0].name if p[0] else ""))
    for stream, level in placements:
        lvl = stream.class_level if stream else level
        cells, gaps = {}, 0
        expected = offered.get(lvl.id)
        for sub in cols:
            hit = next((a for a in assignments if a.subject_id == sub.id and (
                (stream and (a.stream_id == stream.id or a.class_level_id == lvl.id)) or
                (not stream and (a.class_level_id == lvl.id)))), None)
            in_scope = expected is None or sub.id in expected
            cells[str(sub.id)] = {"assignment_id": str(hit.id), "staff_id": str(hit.staff_id),
                                  "staff_name": hit.staff.full_name} if hit else ({"applicable": False} if not in_scope else None)
            if not hit and in_scope and (expected is not None or sub.id in used):
                gaps += 1
        ct = next((a for a in assignments if a.is_class_teacher and (
            (stream and (a.stream_id == stream.id or a.class_level_id == lvl.id)) or
            (not stream and a.class_level_id == lvl.id))), None)
        rows.append({"stream_id": str(stream.id) if stream else None, "class_level_id": str(lvl.id) if not stream else None,
                     "label": _placement_label(stream, level), "cells": cells, "gaps": gaps,
                     "class_teacher": ct.staff.full_name if ct else None})
    return {"term": str(term.id), "subjects": [{"id": str(s.id), "name": s.name} for s in cols],
            "rows": rows, "total_gaps": sum(r["gaps"] for r in rows),
            "classes_without_class_teacher": sum(1 for r in rows if not r["class_teacher"])}


@transaction.atomic
def copy_assignments(*, actor, from_term: Term, to_term: Term) -> dict:
    if from_term.id == to_term.id:
        raise ValidationError("Choose two different terms.")
    copied, skipped = 0, []
    streams_new = {(s.class_level_id, s.name): s for s in Stream.objects.filter(academic_year_id=to_term.academic_year_id)}
    for a in TeacherAssignment.objects.filter(term=from_term).select_related(
            "staff__user_account", "subject", "stream__class_level", "class_level"):
        stream = class_level = None
        if a.stream_id:
            stream = a.stream if a.stream.academic_year_id == to_term.academic_year_id else streams_new.get((a.stream.class_level_id, a.stream.name))
            if not stream:
                skipped.append(f"{a.staff.full_name} — {a.subject.name} {_placement_label(a.stream, None)}: no matching stream in {to_term.academic_year.name}")
                continue
        else:
            class_level = a.class_level
        try:
            check_assignment(staff=a.staff, subject=a.subject, term=to_term, stream=stream, class_level=class_level,
                             is_class_teacher=a.is_class_teacher)
        except ValidationError as e:
            skipped.append(f"{a.staff.full_name} — {a.subject.name}: {e.messages[0]}")
            continue
        n = TeacherAssignment.objects.create(school_id=actor.school_id, staff=a.staff, subject=a.subject, term=to_term,
                                             stream=stream, class_level=class_level, is_class_teacher=a.is_class_teacher,
                                             created_by=actor)
        log_change(actor=actor, action="create", table_name="teacher_assignment", record_id=str(n.id),
                   new_value={**_snap(n), "copied_from_term": str(from_term.id)}, school_id=actor.school_id)
        copied += 1
    return {"copied": copied, "skipped": skipped}


def _pupil_count(a: TeacherAssignment, year_id) -> int:
    from django.db.models import Q
    from apps.pupils.models import Enrollment
    q = Enrollment.objects.filter(academic_year_id=year_id, status="active")
    if a.stream_id:
        return q.filter(stream_id=a.stream_id).count()
    return q.filter(Q(class_level_id=a.class_level_id) | Q(stream__class_level_id=a.class_level_id)).count()


def _distinct_pupils(assigns, year_id) -> int:
    """Pupils taught, counted once however many subjects the teacher takes them for."""
    from django.db.models import Q
    from apps.pupils.models import Enrollment
    cond = Q()
    for a in assigns:
        cond |= Q(stream_id=a.stream_id) if a.stream_id else (Q(class_level_id=a.class_level_id) | Q(stream__class_level_id=a.class_level_id))
    if not assigns:
        return 0
    return Enrollment.objects.filter(cond, academic_year_id=year_id, status="active").values("pupil_id").distinct().count()


def workload(*, term: Term, staff_id=None) -> list[dict]:
    """Per-teacher summary for a term, including periods on the timetable."""
    from apps.timetable.models import TimetableSlot
    qs = TeacherAssignment.objects.filter(term=term).select_related("staff", "subject", "stream__class_level", "class_level")
    if staff_id:
        qs = qs.filter(staff_id=staff_id)
    by: dict = {}
    rows_by_staff: dict = {}
    for a in qs:
        rows_by_staff.setdefault(a.staff_id, []).append(a)
        e = by.setdefault(a.staff_id, {"staff_id": str(a.staff_id), "staff_name": a.staff.full_name,
                                       "staff_number": a.staff.staff_number, "assignments": []})
        e["assignments"].append({
            "id": str(a.id), "subject": a.subject.name, "subject_id": str(a.subject_id),
            "class_label": _placement_label(a.stream, a.class_level), "stream_id": str(a.stream_id) if a.stream_id else None,
            "class_level_id": str(a.class_level_id) if a.class_level_id else None,
            "is_class_teacher": a.is_class_teacher, "pupils": _pupil_count(a, term.academic_year_id)})
    periods = {}
    for slot in TimetableSlot.objects.filter(term=term):
        periods[slot.staff_id] = periods.get(slot.staff_id, 0) + 1
    out = []
    for sid, e in by.items():
        e["classes"] = len({x["class_label"] for x in e["assignments"]})
        e["subjects"] = len({x["subject_id"] for x in e["assignments"]})
        e["pupils"] = _distinct_pupils(rows_by_staff[sid], term.academic_year_id)
        e["periods_per_week"] = periods.get(sid, 0)
        e["class_teacher_of"] = [x["class_label"] for x in e["assignments"] if x["is_class_teacher"]]
        out.append(e)
    if not staff_id:  # include teaching staff with no load so gaps are visible
        have = set(by)
        for s in Staff.objects.filter(employment_status="active", user_account__role__in=TEACHING_ROLES).exclude(id__in=have):
            out.append({"staff_id": str(s.id), "staff_name": s.full_name, "staff_number": s.staff_number, "assignments": [],
                        "classes": 0, "subjects": 0, "pupils": 0, "periods_per_week": periods.get(s.id, 0), "class_teacher_of": []})
    out.sort(key=lambda e: (-len(e["assignments"]), e["staff_name"]))
    return out


def teacher_scope_pupil_ids(user):
    """Pupil ids a classroom teacher may see: pupils actively enrolled in a class they are assigned to this term.

    Returns None for everyone else (no restriction at this layer; module permissions still apply)."""
    if user.role not in (UserAccount.Role.TEACHER, UserAccount.Role.CLASS_TEACHER):
        return None
    from django.db.models import Q
    from apps.pupils.models import Enrollment

    staff = getattr(user, "staff_profile", None)
    if staff is None:
        return set()
    placements = TeacherAssignment.objects.filter(staff=staff, term__is_current=True)
    cond = Q(pk__in=[])
    for a in placements:
        cond |= Q(stream_id=a.stream_id) if a.stream_id else (Q(class_level_id=a.class_level_id) | Q(stream__class_level_id=a.class_level_id))
    return set(Enrollment.objects.filter(status="active").filter(cond).values_list("pupil_id", flat=True))
