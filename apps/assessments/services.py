"""
Assessment scoring, term result computation, and report card
publishing — all multi-step and audit-sensitive (Part 6, Assumption
17), so none of this lives in a viewset.
"""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.academics_structure.models import Term
from apps.accounts.models import UserAccount
from apps.academics_structure.services import assert_term_open_for_marks
from apps.assessments.models import Assessment, AssessmentScore, ExamSession, ReportCard, ScoreHistory, TermResult
from apps.core.audit import log_change
from apps.fees.services import get_outstanding_balance
from apps.pupils.models import Enrollment, Pupil
from apps.staff.services import is_teacher_assigned
from apps.tenancy.models import GradingBand, GradingScale


ADMIN_ROLES = (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER)  # kept for old imports; use is_academic_admin()


def is_academic_admin(actor: UserAccount) -> bool:
    """Runs academic work for the whole school (Director of Studies, head teacher, administrator).

    Decided by the assessments.approve permission rather than a fixed list of roles, so the platform
    administrator can widen or narrow it, and a Director of Studies qualifies without special-casing."""
    from apps.core.permissions import role_has_permission

    return role_has_permission(actor, "assessments", "approve")


def assert_can_enter(*, actor: UserAccount, assessment: Assessment, pupil=None, reason: str = "", scope=None) -> str:
    """
    Who may enter marks: the subject teacher; a class teacher or the Director of Studies for any subject of their
    class / school, with a reason (unless it is a subject they teach themselves); the head teacher / administrator.
    Returns "own", "on_behalf" or "admin". The rules, and why, are in apps/assessments/entry_rules.py.
    """
    from apps.assessments import entry_rules

    return entry_rules.assert_can_enter(actor=actor, assessment=assessment, pupil=pupil, reason=reason, scope=scope)


def assert_session_allows(*, actor: UserAccount, assessment: Assessment, reason: str = "", via_remark: bool = False) -> None:
    """Marks can only be entered while the exam session is open; after that only the head teacher/admin, with a reason.

    A closed term is frozen for everyone; its marks change only through an approved re-mark request (via_remark)."""
    if not via_remark:
        assert_term_open_for_marks(assessment.term)
    if via_remark:
        return
    session = assessment.session
    if not session:
        return
    if session.status == ExamSession.Status.DRAFT:
        raise ValidationError(f"Marks for “{session.name}” are not open yet. The head teacher opens them when it is time.")
    if session.status in (ExamSession.Status.CLOSED, ExamSession.Status.MODERATED):
        if not is_academic_admin(actor):
            raise PermissionDenied(f"Marking for “{session.name}” is closed. Ask the head teacher to reopen it or to correct a mark.")
        if not (reason or "").strip():
            raise ValidationError("Give a reason for changing a mark after marking has closed.")


@transaction.atomic
def enter_scores(*, assessment: Assessment, pupil: Pupil, score=None, actor: UserAccount, status: str = "present", reason: str = "", via_remark: bool = False) -> AssessmentScore:
    """
    Enter (or change) one pupil's mark, absence or excusal. Subject-teacher
    scoped, gated by the exam session, refused once results are published,
    and every change keeps a history row (who, when, from, to, why).
    """
    St = AssessmentScore.Status
    if status not in St.values:
        raise ValidationError("Unknown mark status.")
    if status == St.PRESENT:
        if score is None:
            raise ValidationError("Enter a mark, or mark the pupil absent or excused.")
        if score < 0:
            raise ValidationError("A mark cannot be negative.")
        if score > assessment.max_score:
            raise ValidationError(f"Score cannot exceed the assessment's max_score ({assessment.max_score}).")
    else:
        score = None

    basis = None
    if not via_remark:
        basis = assert_can_enter(actor=actor, assessment=assessment, pupil=pupil, reason=reason)
    assert_session_allows(actor=actor, assessment=assessment, reason=reason, via_remark=via_remark)

    existing = TermResult.objects.filter(pupil=pupil, subject=assessment.subject, term=assessment.term).first()
    if existing and existing.is_locked:
        raise ValidationError(
            "Results for this pupil/subject/term are locked (report cards already published). "
            "Use reopen_term_result() first, with Head Teacher/Admin approval."
        )

    staff_profile = getattr(actor, "staff_profile", None)
    previous = AssessmentScore.objects.filter(assessment=assessment, pupil=pupil).first()
    if previous and previous.score == score and previous.status == status:
        return previous  # nothing changed: no history, no audit noise

    assessment_score, _created = AssessmentScore.objects.update_or_create(
        assessment=assessment, pupil=pupil,
        defaults={"score": score, "status": status, "entered_by": staff_profile, "school_id": assessment.school_id},
    )
    ScoreHistory.objects.create(
        school_id=assessment.school_id, assessment=assessment, pupil=pupil,
        old_score=previous.score if previous else None, old_status=previous.status if previous else "",
        new_score=score, new_status=status, changed_by=actor,
        reason=(f"On behalf of the subject teacher: {(reason or '').strip()}" if basis == "on_behalf" else (reason or "").strip())[:300],
    )
    log_change(
        actor=actor, action="update" if previous else "create", table_name="assessment_score", record_id=str(assessment_score.id),
        previous_value={"score": str(previous.score), "status": previous.status} if previous else None,
        new_value={"score": str(score) if score is not None else None, "status": status, "reason": (reason or "")[:300], "on_behalf": basis == "on_behalf"},
        school_id=assessment.school_id,
    )
    if assessment.submitted_at and (assessment.session is None or assessment.session.status == ExamSession.Status.MARKS_OPEN):
        # A changed mark takes the sheet back: "submitted" must always mean "complete as of now".
        Assessment.objects.filter(pk=assessment.pk).update(submitted_at=None, submitted_by=None)
        assessment.submitted_at = None
        assessment.submitted_by = None
    refresh_pupil_result(pupil=pupil, subject_id=assessment.subject_id, term=assessment.term)
    return assessment_score


_TRANSITIONS = {
    ExamSession.Status.DRAFT: {ExamSession.Status.MARKS_OPEN},
    ExamSession.Status.MARKS_OPEN: {ExamSession.Status.CLOSED},
    ExamSession.Status.CLOSED: {ExamSession.Status.MODERATED, ExamSession.Status.MARKS_OPEN},
    ExamSession.Status.MODERATED: {ExamSession.Status.CLOSED},
}
_REOPENS = {(ExamSession.Status.CLOSED, ExamSession.Status.MARKS_OPEN), (ExamSession.Status.MODERATED, ExamSession.Status.CLOSED)}


@transaction.atomic
def advance_session(*, session: ExamSession, to: str, actor: UserAccount, reason: str = "", allow_incomplete: bool = False) -> ExamSession:
    """Move an exam session along draft > marks open > closed > moderated. Going back needs a reason and is audited."""
    current = session.status
    if to not in _TRANSITIONS.get(current, set()):
        raise ValidationError(f"A session that is “{ExamSession.Status(current).label}” cannot go to “{ExamSession.Status(to).label}”.")
    if (current, to) in _REOPENS and not (reason or "").strip():
        raise ValidationError("Give a reason for reopening.")
    if to == ExamSession.Status.MARKS_OPEN and not session.assessments.exists():
        raise ValidationError("Add at least one assessment to this session before opening marks.")
    if to == ExamSession.Status.CLOSED and current == ExamSession.Status.MARKS_OPEN:
        from apps.assessments import flow

        if allow_incomplete:
            if not (reason or "").strip():
                raise ValidationError("Give a reason for closing while mark sheets are still missing.")
        else:
            flow.assert_ready_to_close(session=session)
    session.status = to
    session.status_changed_at = timezone.now()
    session.status_changed_by = actor
    session.save(update_fields=["status", "status_changed_at", "status_changed_by", "updated_at"])
    log_change(actor=actor, action="update", table_name="exam_session", record_id=str(session.id),
               previous_value={"status": current}, new_value={"status": to, "reason": (reason or "")[:300]}, school_id=session.school_id)
    return session


def resolve_scale(*, school_id, subject_id=None, class_level_id=None, on_date=None):
    """
    The grading scale that applies: the most specific one wins
    (subject + class level, then class level, then subject, then the
    school-wide default); among equals, the latest effective_from that
    is not after `on_date`.
    """
    candidates = []
    for scale in GradingScale.objects.filter(school_id=school_id):
        if scale.subject_id and str(scale.subject_id) != str(subject_id):
            continue
        if scale.class_level_id and str(scale.class_level_id) != str(class_level_id):
            continue
        if not scale.subject_id and not scale.class_level_id and not scale.is_default:
            continue
        if scale.effective_from and on_date and scale.effective_from > on_date:
            continue
        specificity = (2 if scale.subject_id else 0) + (1 if scale.class_level_id else 0)
        candidates.append((specificity, scale.effective_from or datetime.date.min, scale))
    if not candidates:
        return None
    return max(candidates, key=lambda c: (c[0], c[1]))[2]


def _resolve_grade(*, school_id, final_score, subject_id=None, class_level_id=None, on_date=None):
    scale = resolve_scale(school_id=school_id, subject_id=subject_id, class_level_id=class_level_id, on_date=on_date)
    if not scale:
        return None, "", None
    band = GradingBand.objects.filter(grading_scale=scale, min_score__lte=final_score, max_score__gte=final_score).first()
    if not band:
        return scale, "", None
    return scale, band.grade_label, band.points


def _expected_assessments(*, subject_id: str, term: Term, stream=None, class_level=None):
    """The assessments a pupil in this class is expected to have a mark for."""
    level = class_level or (stream.class_level if stream else None)
    q = Q(stream=stream) if stream else Q()
    if level:
        q |= Q(class_level=level)
    return Assessment.objects.filter(q, subject_id=subject_id, term=term) if (stream or level) else Assessment.objects.none()


def _compute_single_term_result(*, pupil: Pupil, subject_id: str, term: Term, expected=None, class_level_id=None) -> TermResult:
    # A published (locked) result is history: recomputing after a weighting or grading change must not alter it.
    existing = TermResult.objects.filter(pupil=pupil, subject_id=subject_id, term=term).first()
    if existing and existing.is_locked:
        return existing
    from apps.assessments import schemes

    scheme = schemes.resolve_scheme(school_id=pupil.school_id, class_level_id=class_level_id, on_date=term.start_date)
    if scheme is not None:
        return _compute_with_scheme(scheme=scheme, pupil=pupil, subject_id=subject_id, term=term, expected=expected, class_level_id=class_level_id)
    scores = AssessmentScore.objects.filter(pupil=pupil, assessment__subject_id=subject_id, assessment__term=term)
    expected_ids = set(a.id for a in expected) if expected is not None else set()
    scored_ids = set(scores.values_list("assessment_id", flat=True))
    missing = len(expected_ids - scored_ids)

    continuous_total = Decimal("0")
    exam_total = Decimal("0")
    excused_weight = 0
    for assessment_score in scores.select_related("assessment"):
        assessment = assessment_score.assessment
        if assessment_score.status == AssessmentScore.Status.EXCUSED:
            excused_weight += assessment.weight_percent  # left out; the rest is scaled up below
            continue
        mark = assessment_score.score if assessment_score.status == AssessmentScore.Status.PRESENT else Decimal("0")  # absent = 0
        weighted = (mark / assessment.max_score) * assessment.weight_percent
        if assessment.assessment_type == Assessment.AssessmentType.CONTINUOUS:
            continuous_total += weighted
        else:
            exam_total += weighted

    if excused_weight:
        full = Decimal(sum(a.weight_percent for a in expected)) if expected else Decimal(100)
        denominator = full - excused_weight
        if denominator <= 0:
            continuous_total = exam_total = None  # everything excused: no result to grade
        else:
            factor = full / denominator
            continuous_total *= factor
            exam_total *= factor

    final_score = None if continuous_total is None else continuous_total + exam_total
    if final_score is None:
        scale, grade_label, points = None, "", None
    else:
        scale, grade_label, points = _resolve_grade(
            school_id=pupil.school_id, final_score=final_score, subject_id=subject_id, class_level_id=class_level_id, on_date=term.start_date
        )

    term_result, _created = TermResult.objects.update_or_create(
        pupil=pupil, subject_id=subject_id, term=term,
        defaults={
            "continuous_score": continuous_total,
            "exam_score": exam_total,
            "final_score": final_score,
            "grade_label": grade_label,
            "grading_scale": scale,
            "points": points,
            "missing_marks": missing,
            "school_id": pupil.school_id,
        },
    )
    return term_result


def _compute_with_scheme(*, scheme, pupil, subject_id, term, expected, class_level_id) -> TermResult:
    from apps.assessments import schemes

    if expected is None:
        expected = list(Assessment.objects.filter(class_level_id=class_level_id, subject_id=subject_id, term=term)) if class_level_id else []
    built = schemes.compute_for_pupil(scheme=scheme, pupil=pupil, subject_id=subject_id, term=term, expected=expected)
    final = built["final"]
    if final is None:
        grade_scale, grade_label, points = None, "", None
    else:
        grade_scale, grade_label, points = _resolve_grade(school_id=pupil.school_id, final_score=final, subject_id=subject_id,
                                                          class_level_id=class_level_id, on_date=term.start_date)
    result, _ = TermResult.objects.update_or_create(
        pupil=pupil, subject_id=subject_id, term=term,
        defaults={"continuous_score": None, "exam_score": None, "final_score": final, "grade_label": grade_label, "grading_scale": grade_scale,
                  "points": points, "missing_marks": built["missing"], "scheme": scheme, "set_scores": built["set_scores"], "school_id": pupil.school_id},
    )
    return result


def _pupil_scope(pupil: Pupil, term: Term):
    """The (stream, class level) the pupil is actively enrolled in for the term's academic year, or (None, None)."""
    enrollment = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).select_related("stream").first()
    if enrollment is None:
        return None, None
    return enrollment.stream, (enrollment.class_level or (enrollment.stream.class_level if enrollment.stream else None))


def refresh_pupil_result(*, pupil: Pupil, subject_id, term: Term) -> None:
    """
    Keeps one pupil's term result in step with their marks the moment a mark changes, so results are never
    left stale. Class positions are not touched here (they need the whole class): they are recalculated when
    results are calculated for the class and again at publishing.
    """
    stream, level = _pupil_scope(pupil, term)
    if stream is None and level is None:
        return
    expected = list(_expected_assessments(subject_id=subject_id, term=term, stream=stream, class_level=level))
    level_id = level.id if level else stream.class_level_id
    _compute_single_term_result(pupil=pupil, subject_id=subject_id, term=term, expected=expected, class_level_id=level_id)


@transaction.atomic
def compute_term_results_for_group(*, term: Term, subject_id: str, stream=None, class_level=None) -> list[TermResult]:
    """
    Recomputes TermResult for every pupil actively enrolled in the
    given stream/class_level for `term`'s academic year, then ranks
    them by final_score to fill in class_position (dense ranking —
    ties share a position, matching how schools actually report
    "position in class").
    """
    if not stream and not class_level:
        raise ValidationError("Must specify a stream or class_level.")

    enrollment_filter = {"academic_year": term.academic_year, "status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    else:
        enrollment_filter["class_level"] = class_level

    pupils = Pupil.objects.filter(enrollments__in=Enrollment.objects.filter(**enrollment_filter)).distinct()

    from apps.assessments import schemes

    expected = list(_expected_assessments(subject_id=subject_id, term=term, stream=stream, class_level=class_level))
    total_weight = sum(a.weight_percent for a in expected)
    group_level_id = class_level.id if class_level else stream.class_level_id
    uses_scheme = schemes.resolve_scheme(school_id=term.school_id, class_level_id=group_level_id, on_date=term.start_date) is not None
    if expected and total_weight != 100 and not uses_scheme:  # with a scheme, paper weights inside a set are relative
        raise ValidationError(
            f"The assessment weights for this subject add up to {total_weight}%, not 100%. "
            "Adjust the weights before calculating results."
        )

    level_id = class_level.id if class_level else stream.class_level_id
    if uses_scheme:
        # A result scheme builds each pupil's mark from the exam sets, so it keeps the per-pupil path.
        results = [
            _compute_single_term_result(pupil=pupil, subject_id=subject_id, term=term, expected=expected, class_level_id=level_id)
            for pupil in pupils
        ]
    else:
        # The ordinary continuous + exam arithmetic, for the whole class at once (a handful of queries in total).
        results = _compute_group_in_bulk(pupils=list(pupils), subject_id=subject_id, term=term, expected=expected, class_level_id=level_id)

    # Dense-rank by final_score, descending.
    ranked = sorted((r for r in results if r.final_score is not None), key=lambda r: r.final_score, reverse=True)
    position = 0
    last_score = None
    to_rank = []
    for term_result in ranked:
        if term_result.is_locked:
            continue  # published positions are history too
        if term_result.final_score != last_score:
            position += 1
            last_score = term_result.final_score
        term_result.class_position = position
        term_result.updated_at = timezone.now()
        to_rank.append(term_result)
    TermResult.objects.bulk_update(to_rank, ["class_position", "updated_at"], batch_size=1000)

    return results


def _compute_group_in_bulk(*, pupils, subject_id, term, expected, class_level_id) -> list[TermResult]:
    """
    The same arithmetic as _compute_single_term_result, for a whole class at once: a handful of queries in total
    instead of about ten per pupil (a 715-pupil stream x 6 subjects took 42 s one pupil at a time).
    """
    pupil_ids = [p.id for p in pupils]
    existing = {r.pupil_id: r for r in TermResult.objects.filter(pupil_id__in=pupil_ids, subject_id=subject_id, term=term)}
    by_pupil: dict = {}
    for sc in AssessmentScore.objects.filter(pupil_id__in=pupil_ids, assessment__subject_id=subject_id, assessment__term=term).select_related("assessment"):
        by_pupil.setdefault(sc.pupil_id, []).append(sc)
    expected_ids = {a.id for a in expected}
    school_id = pupils[0].school_id if pupils else None
    scale = resolve_scale(school_id=school_id, subject_id=subject_id, class_level_id=class_level_id, on_date=term.start_date) if pupils else None
    bands = list(GradingBand.objects.filter(grading_scale=scale).order_by("pk")) if scale else []

    out, create, update = [], [], []
    now = timezone.now()
    for pupil in pupils:
        prior = existing.get(pupil.id)
        if prior and prior.is_locked:
            out.append(prior)  # a published result is history
            continue
        rows = by_pupil.get(pupil.id, [])
        missing = len(expected_ids - {r.assessment_id for r in rows})
        continuous_total = Decimal("0")
        exam_total = Decimal("0")
        excused_weight = 0
        for sc in rows:
            assessment = sc.assessment
            if sc.status == AssessmentScore.Status.EXCUSED:
                excused_weight += assessment.weight_percent
                continue
            mark = sc.score if sc.status == AssessmentScore.Status.PRESENT else Decimal("0")
            weighted = (mark / assessment.max_score) * assessment.weight_percent
            if assessment.assessment_type == Assessment.AssessmentType.CONTINUOUS:
                continuous_total += weighted
            else:
                exam_total += weighted
        if excused_weight:
            full = Decimal(sum(a.weight_percent for a in expected)) if expected else Decimal(100)
            denominator = full - excused_weight
            if denominator <= 0:
                continuous_total = exam_total = None
            else:
                factor = full / denominator
                continuous_total *= factor
                exam_total *= factor
        final_score = None if continuous_total is None else continuous_total + exam_total
        grade_label, points, row_scale = "", None, None
        if final_score is not None and scale:
            row_scale = scale
            band = next((b for b in bands if b.min_score <= final_score <= b.max_score), None)
            if band:
                grade_label, points = band.grade_label, band.points
        fields = {"continuous_score": continuous_total, "exam_score": exam_total, "final_score": final_score, "grade_label": grade_label,
                  "grading_scale": row_scale, "points": points, "missing_marks": missing,
                  "scheme": None, "set_scores": {}}  # not built by a result scheme: clear anything left from one
        if prior:
            for k, v in fields.items():
                setattr(prior, k, v)
            prior.updated_at = now
            update.append(prior); out.append(prior)
        else:
            tr = TermResult(pupil=pupil, subject_id=subject_id, term=term, school_id=pupil.school_id, **fields)
            create.append(tr); out.append(tr)
    TermResult.objects.bulk_create(create, batch_size=1000)
    TermResult.objects.bulk_update(update, ["continuous_score", "exam_score", "final_score", "grade_label", "grading_scale", "points", "missing_marks", "scheme", "set_scores", "updated_at"], batch_size=1000)
    return out


def _term_attendance_percent(pupil: Pupil, term: Term):
    """Share of marked days in the term the pupil was PRESENT (late is not present, as everywhere else). None if no days were marked."""
    from decimal import Decimal

    from apps.attendance.models import PupilAttendance

    marks = list(PupilAttendance.objects.filter(pupil=pupil, date__gte=term.start_date, date__lte=term.end_date).values_list("status", flat=True))
    if not marks:
        return None
    present = sum(1 for m in marks if m == PupilAttendance.Status.PRESENT)
    return (Decimal(present) * 100 / Decimal(len(marks))).quantize(Decimal("0.01"))


def _remark_snapshot(pupil: Pupil, term: Term) -> dict:
    """What gets frozen onto the card: the remarks, the next-term date, and (in the year's last term) the promotion decision."""
    from apps.assessments.models import PromotionDecision, TermRemark

    snap = {"next_term_begins": term.next_term_begins}
    remark = TermRemark.objects.filter(pupil=pupil, term=term).first()
    if remark:
        snap.update(class_teacher_comment=remark.class_teacher_comment, head_teacher_comment=remark.head_teacher_comment, conduct=remark.conduct)
    last_term = Term.objects.filter(academic_year=term.academic_year).order_by("-sequence").first()
    decision = PromotionDecision.objects.filter(pupil=pupil, academic_year=term.academic_year).first()
    if decision and last_term and last_term.id == term.id:
        snap.update(promotion_decision=decision.decision, promotion_reason=decision.reason)
    return snap


@transaction.atomic
def publish_report_cards(*, term: Term, actor: UserAccount, stream=None, class_level=None, allow_incomplete: bool = False, layout=None) -> list[ReportCard]:
    """
    Locks every TermResult for the group (across all subjects, not
    just one) and generates a new, versioned ReportCard per pupil.
    Never overwrites a prior version — Stage 1 §18: a report card is a
    snapshot at generation time, and regenerating creates a new
    version rather than mutating history.
    """
    enrollment_filter = {"academic_year": term.academic_year, "status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    elif class_level:
        enrollment_filter["class_level"] = class_level
    else:
        raise ValidationError("Must specify a stream or class_level.")

    pupils = Pupil.objects.filter(enrollments__in=Enrollment.objects.filter(**enrollment_filter)).distinct()
    staff_profile = getattr(actor, "staff_profile", None)

    level_id = class_level.id if class_level else stream.class_level_id
    scope = Q(assessments__class_level_id=level_id) | (Q(assessments__stream=stream) if stream else Q())
    pending = list(ExamSession.objects.filter(scope, term=term).exclude(status=ExamSession.Status.MODERATED).distinct().values_list("name", flat=True))
    if pending:
        raise ValidationError(
            f"These exam sessions are not moderated yet: {', '.join(pending)}. "
            "Close marking and moderate them before publishing report cards."
        )

    # Results are recalculated for every subject first, so what gets locked is never stale.
    subject_ids = list(Assessment.objects.filter(Q(class_level_id=level_id) | (Q(stream=stream) if stream else Q()), term=term).values_list("subject_id", flat=True).distinct())
    for sid in subject_ids:
        compute_term_results_for_group(term=term, subject_id=str(sid), stream=stream, class_level=class_level)

    if not allow_incomplete:
        gaps = list(TermResult.objects.filter(pupil__in=pupils, term=term, missing_marks__gt=0, is_locked=False).select_related("pupil", "subject").order_by("pupil__last_name")[:3])
        if gaps:
            total = TermResult.objects.filter(pupil__in=pupils, term=term, missing_marks__gt=0, is_locked=False).values("pupil").distinct().count()
            e = "; ".join(f"{g.pupil.full_name}: {g.subject.name}" for g in gaps)
            raise ValidationError(
                f"{total} pupil{'s' if total != 1 else ''} have missing marks (for example {e}). "
                "Enter the marks, or publish anyway (incomplete) if those pupils were absent."
            )

    report_cards = []
    for pupil in pupils:
        TermResult.objects.filter(pupil=pupil, term=term).update(is_locked=True)
        snapshot = report_snapshot(pupil=pupil, term=term, layout=layout)

        next_version = (
            ReportCard.objects.filter(pupil=pupil, term=term).aggregate(Max("version"))["version__max"] or 0
        ) + 1

        report_card = ReportCard.objects.create(
            school_id=pupil.school_id,
            pupil=pupil,
            term=term,
            generated_by=staff_profile,
            version=next_version,
            created_by=actor,
            attendance_percent_snapshot=_term_attendance_percent(pupil, term),
            fee_balance_snapshot=get_outstanding_balance(pupil),
            results_snapshot=snapshot,
            **_remark_snapshot(pupil, term),
        )
        report_cards.append(report_card)

        log_change(
            actor=actor,
            action="create",
            table_name="report_card",
            record_id=str(report_card.id),
            new_value={"pupil": str(pupil.id), "term": term.name, "version": next_version, "scheme": (snapshot.get("scheme") or {}).get("name"),
                       "layout": (snapshot.get("layout") or {}).get("name"), "status": snapshot.get("status")},
            school_id=pupil.school_id,
        )

    return report_cards


def report_snapshot(*, pupil, term, layout=None) -> dict:
    """
    What a report card was built from, copied at the moment it is published: the printed table (every component's percentage,
    weight and contribution, the final result, the grade), the result scheme with its method, missing-set rule and weights, the
    grading key and the layout used. A later change to the scheme, the grading bands or the layout cannot alter a published
    card; a correction is a new version with a new snapshot.
    """
    from apps.assessments import reports
    from apps.assessments.report_layouts import layout_snapshot

    if layout is None:
        from apps.assessments.models import ReportLayout

        layout = ReportLayout.objects.filter(name="Term Report Card", is_active=True).first()
    table = reports.build(view="term", scope="pupil", term=term, pupil=pupil, layout=layout)
    results = list(TermResult.objects.filter(pupil=pupil, term=term).select_related("grading_scale"))
    from apps.assessments.pdf import _grading_key

    return {"table": table, "scheme": table["scheme"], "layout": layout_snapshot(layout), "status": table["status"],
            "grading_key": _grading_key(pupil.school_id, results), "taken_at": timezone.now().isoformat()}


@transaction.atomic
def reopen_term_result(*, term_result: TermResult, actor: UserAccount) -> TermResult:
    """
    Corrections after publishing require an explicit re-open (Stage 1
    §17) — restricted to Head Teacher/School Admin at the view-permission
    layer (assessments.approve), not here, but the audit trail lives
    here regardless of how the call arrived.
    """
    term_result.is_locked = False
    term_result.save(update_fields=["is_locked", "updated_at"])

    log_change(
        actor=actor,
        action="update",
        table_name="term_result",
        record_id=str(term_result.id),
        previous_value={"is_locked": True},
        new_value={"is_locked": False},
        school_id=term_result.school_id,
    )
    return term_result
