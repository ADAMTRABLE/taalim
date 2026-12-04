"""Report-card remarks: class teacher and head teacher comments, conduct, and a bank of ready-made phrases."""
from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q

from apps.accounts.models import UserAccount
from apps.assessments.models import CONDUCT_CHOICES, CommentPhrase, ReportCard, TermRemark, TermResult
from apps.core.audit import log_change
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import TeacherAssignment

ADMIN_ROLES = (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER)
CONDUCT_VALUES = {v for v, _ in CONDUCT_CHOICES}

# Sensible starting phrases; each school edits them. (role, from average, to average, text)
DEFAULT_PHRASES = [
    ("class_teacher", 80, 100, "An excellent term. Keep up the outstanding work."),
    ("class_teacher", 65, 79, "A good term. With more practice, even better results are possible."),
    ("class_teacher", 50, 64, "A fair performance. More effort and revision will bring improvement."),
    ("class_teacher", 35, 49, "Needs to work harder and seek help in the weaker subjects."),
    ("class_teacher", 0, 34, "Performance is weak. Close support at home and school is needed."),
    ("head_teacher", 80, 100, "Congratulations on a very good result."),
    ("head_teacher", 50, 79, "Good progress. Keep working hard."),
    ("head_teacher", 0, 49, "More effort is expected next term."),
]


def ensure_default_phrases(school_id) -> None:
    if CommentPhrase.objects.exists():
        return
    for role, lo, hi, text in DEFAULT_PHRASES:
        CommentPhrase.objects.create(school_id=school_id, role=role, min_average=lo, max_average=hi, text=text)


def _roster(term, stream, class_level):
    base = Enrollment.objects.filter(academic_year=term.academic_year)
    base = base.filter(stream=stream) if stream else base.filter(Q(class_level=class_level) | Q(stream__class_level=class_level))
    return list(Pupil.objects.filter(enrollments__in=base).distinct().order_by("last_name", "first_name"))


def _average(pupil, term):
    vals = [float(r.final_score) for r in TermResult.objects.filter(pupil=pupil, term=term, final_score__isnull=False)]
    return round(sum(vals) / len(vals), 1) if vals else None


def _is_class_teacher_for(actor, term, stream_id, class_level_id) -> bool:
    """The class teacher is whoever has a teaching assignment marked 'class teacher' for this class in this term."""
    staff = getattr(actor, "staff_profile", None)
    if not staff:
        return False
    qs = TeacherAssignment.objects.filter(staff=staff, term=term, is_class_teacher=True)
    return qs.filter(stream_id=stream_id).exists() if stream_id else qs.filter(class_level_id=class_level_id).exists()


def _pupil_class(pupil, term):
    e = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year).select_related("stream").first()
    if not e:
        raise ValidationError("This pupil is not enrolled in that term's year.")
    return e.stream_id, (e.class_level_id or (e.stream.class_level_id if e.stream_id else None))


def list_remarks(*, term, stream=None, class_level=None) -> list[dict]:
    pupils = _roster(term, stream, class_level)
    remarks = {r.pupil_id: r for r in TermRemark.objects.filter(term=term, pupil__in=pupils)}
    published = set(ReportCard.objects.filter(term=term, pupil__in=pupils).values_list("pupil_id", flat=True))
    out = []
    for p in pupils:
        r = remarks.get(p.id)
        out.append({
            "pupil": str(p.id), "name": p.full_name, "admission_number": p.admission_number, "average": _average(p, term),
            "class_teacher_comment": r.class_teacher_comment if r else "", "head_teacher_comment": r.head_teacher_comment if r else "",
            "conduct": r.conduct if r else "", "published": p.id in published,
        })
    return out


def save_remark(*, pupil: Pupil, term, actor: UserAccount, data: dict) -> TermRemark:
    if ReportCard.objects.filter(pupil=pupil, term=term).exists():
        raise ValidationError("This pupil's report card is already published, so the comments can no longer be changed.")
    stream_id, level_id = _pupil_class(pupil, term)
    is_admin = actor.role in ADMIN_ROLES
    touches_class = any(k in data for k in ("class_teacher_comment", "conduct"))
    if "head_teacher_comment" in data and not is_admin:
        raise PermissionDenied("Only the head teacher or the administrator writes the head teacher's comment.")
    if touches_class and not (is_admin or _is_class_teacher_for(actor, term, stream_id, level_id)):
        raise PermissionDenied("Only this class's class teacher, the head teacher or the administrator can write these comments.")
    for k in ("class_teacher_comment", "head_teacher_comment"):
        if k in data and len(data[k] or "") > 400:
            raise ValidationError("A comment can be at most 400 characters.")
    if data.get("conduct") and data["conduct"] not in CONDUCT_VALUES:
        raise ValidationError("Unknown conduct grade.")
    remark, _ = TermRemark.objects.get_or_create(pupil=pupil, term=term, defaults={"school_id": pupil.school_id})
    before = {k: getattr(remark, k) for k in data}
    for k, v in data.items():
        setattr(remark, k, (v or "").strip())
    remark.save()
    log_change(actor=actor, action="update", table_name="term_remark", record_id=str(remark.id), previous_value=before,
               new_value=data, school_id=pupil.school_id)
    return remark


def phrases_for(*, school_id, role: str, average):
    ensure_default_phrases(school_id)
    qs = CommentPhrase.objects.filter(role=role)
    if average is not None:
        qs = qs.filter(min_average__lte=average, max_average__gte=average)
    return qs
