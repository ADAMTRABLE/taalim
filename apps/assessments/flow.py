"""
The flow of a term's marks, in the order the school runs it.

  1. Components   exam sets (Beginning, Midterm, End) and the term's continuous assessment (ExamSetType, `kind`).
  2. Scheme       one result scheme says how much each component counts. It is the ONLY place weights are decided.
  3. Grading      grading bands per class level (tenancy.GradingScale), with starter presets.
  4. Exam event   an ExamSession tagged with a component; "generate papers" creates one paper per subject for each
                  class level, so teachers never create exam papers themselves.
  5. Marks        teachers enter marks on their sheets and submit each sheet when every pupil has a mark.
  6. Close        the event cannot close while sheets are missing (the Director of Studies may override, with a reason).

A school with no result scheme yet keeps the old behaviour (per-assessment weights), unchanged, until it sets one.
"""
from __future__ import annotations

import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.academics_structure.models import ClassLevel, ClassSubject, Term
from apps.assessments import schemes
from apps.assessments.models import Assessment, AssessmentScore, ExamSession, ExamSetType, ResultScheme
from apps.core.audit import log_change
from apps.pupils.models import Enrollment
from apps.tenancy.models import GradingBand, GradingScale

CONTINUOUS_SESSION_NAME = "Continuous assessment"


# ---------- where the school stands ----------

def scheme_in_force(school_id) -> bool:
    """True once the school has any active result scheme: from then on weights come from the scheme alone."""
    return ResultScheme.objects.filter(school_id=school_id, is_active=True).exists()


def continuous_set_type(school_id) -> ExamSetType | None:
    return ExamSetType.objects.filter(school_id=school_id, kind=ExamSetType.Kind.CONTINUOUS, is_active=True).order_by("sequence", "name").first()


def ensure_continuous_session(*, term: Term, school_id, actor=None) -> ExamSession | None:
    """The one session that holds a term's continuous assessments, made on first use. None if the school has no such component."""
    component = continuous_set_type(school_id)
    if component is None:
        return None
    session = ExamSession.objects.filter(term=term, set_type=component).order_by("created_at").first()
    if session is None:
        name = CONTINUOUS_SESSION_NAME
        if ExamSession.objects.filter(term=term, name=name).exists():
            name = f"{CONTINUOUS_SESSION_NAME} ({component.name})"
        session = ExamSession.objects.create(
            school_id=school_id, term=term, name=name, set_type=component, status=ExamSession.Status.MARKS_OPEN,
            status_changed_at=timezone.now(), status_changed_by=actor, created_by=actor,
        )
    return session


# ---------- creating assessments under a scheme ----------

def prepare_new_assessment(*, attrs: dict, actor) -> bool:
    """
    The rules for a new assessment once the school has a result scheme. Edits `attrs` (session, weight) and returns
    True when a scheme applies (so the old "weights add up to 100" check is skipped), False for the old behaviour.
    Raises ValidationError with a message meant for the person creating it.
    """
    from apps.assessments.services import is_academic_admin

    term = attrs["term"]
    level = attrs.get("class_level") or (attrs["stream"].class_level if attrs.get("stream") else None)
    scheme = schemes.resolve_scheme(school_id=actor.school_id, class_level_id=level.id if level else None, on_date=term.start_date)
    if scheme is None:
        return False

    kind = attrs.get("assessment_type")
    continuous = kind == Assessment.AssessmentType.CONTINUOUS
    session = attrs.get("session")
    if not continuous and not is_academic_admin(actor):
        raise ValidationError("Exam papers are created by the Director of Studies from the exam event. You can add continuous assessments.")

    if continuous:
        counted = [c for c in scheme.components.all() if c.included and c.set_type.kind == ExamSetType.Kind.CONTINUOUS]
        if not counted:
            raise ValidationError("This school's result scheme does not count continuous assessment, so these marks would not count. Ask the Director of Studies to add it to the scheme.")
        if session is None:
            session = ensure_continuous_session(term=term, school_id=actor.school_id, actor=actor)
            attrs["session"] = session
        elif session.set_type is None or session.set_type.kind != ExamSetType.Kind.CONTINUOUS:
            raise ValidationError("A continuous assessment belongs to the continuous assessment session, not to an exam event.")
    else:
        if session is None:
            raise ValidationError("Choose the exam event this paper belongs to.")
        if session.set_type is None or session.set_type.kind != ExamSetType.Kind.EXAM:
            raise ValidationError("This exam event is not linked to an exam set, so its marks would not count. Choose the exam set on the event first.")

    if attrs.get("weight_percent") is None:
        attrs["weight_percent"] = 100  # inside a set, weights are only relative to each other
    return True


# ---------- exam event: generate the papers ----------

@transaction.atomic
def generate_papers(*, session: ExamSession, class_levels: list[ClassLevel], max_score: int = 100, subjects=None, actor) -> dict:
    """One paper per subject for each chosen class level (a subject is offered at a level through ClassSubject). Safe to repeat."""
    if session.status not in (ExamSession.Status.DRAFT, ExamSession.Status.MARKS_OPEN):
        raise ValidationError("Papers can only be added while the exam event is a draft or marks are open.")
    if session.set_type is None or session.set_type.kind != ExamSetType.Kind.EXAM:
        raise ValidationError("Choose the exam set (Beginning, Midterm, End of term...) on this event first.")
    if not (1 <= int(max_score) <= 1000):
        raise ValidationError("The maximum mark must be between 1 and 1000.")
    term = session.term
    created, skipped, no_subjects = 0, 0, []
    for level in class_levels:
        offered = ClassSubject.objects.filter(class_level=level, academic_year=term.academic_year).select_related("subject")
        if subjects:
            offered = offered.filter(subject__in=subjects)
        if not offered.exists():
            no_subjects.append(level.name)
            continue
        for row in offered:
            if Assessment.objects.filter(session=session, subject=row.subject, class_level=level).exists():
                skipped += 1
                continue
            Assessment.objects.create(
                school_id=session.school_id, term=term, subject=row.subject, class_level=level, name=session.name,
                assessment_type=Assessment.AssessmentType.EXAM, max_score=max_score, weight_percent=100, session=session, created_by=actor,
            )
            created += 1
    log_change(actor=actor, action="update", table_name="exam_session", record_id=str(session.id), previous_value=None,
               new_value={"generated_papers": created, "skipped": skipped, "levels": [lv.name for lv in class_levels]}, school_id=session.school_id)
    return {"created": created, "skipped": skipped, "levels_without_subjects": no_subjects}


# ---------- mark sheets: submitting and readiness ----------

def _expected_pupils(a: Assessment) -> int:
    q = Enrollment.objects.filter(academic_year=a.term.academic_year, status=Enrollment.Status.ACTIVE)
    q = q.filter(stream=a.stream) if a.stream_id else q.filter(class_level=a.class_level)
    return q.values("pupil_id").distinct().count()


def sheet_status(a: Assessment) -> dict:
    pupils = _expected_pupils(a)
    marked = AssessmentScore.objects.filter(assessment=a).count()
    return {
        "assessment": str(a.id), "name": a.name, "subject": a.subject.name,
        "class_level": a.class_level.name if a.class_level_id else (a.stream.class_level.name if a.stream_id else ""),
        "stream": a.stream.label if a.stream_id else "",
        "pupils": pupils, "marked": marked, "missing": max(pupils - marked, 0),
        "submitted": a.submitted_at is not None,
    }


def session_readiness(session: ExamSession) -> dict:
    papers = [sheet_status(a) for a in session.assessments.select_related("subject", "class_level", "stream", "term__academic_year")]
    papers.sort(key=lambda p: (p["class_level"], p["subject"]))
    waiting = [p for p in papers if not p["submitted"]]
    return {
        "session": str(session.id), "papers": len(papers), "submitted": len(papers) - len(waiting),
        "waiting": waiting, "all_submitted": bool(papers) and not waiting,
    }


@transaction.atomic
def submit_sheet(*, assessment: Assessment, actor, reason: str = "") -> Assessment:
    from apps.assessments.services import assert_can_enter, assert_session_allows

    assert_can_enter(actor=actor, assessment=assessment, reason=reason)
    assert_session_allows(actor=actor, assessment=assessment, reason="Submitting the mark sheet")
    status = sheet_status(assessment)
    if status["pupils"] == 0:
        raise ValidationError("There are no pupils enrolled in this class, so there is nothing to submit.")
    if status["missing"]:
        raise ValidationError(f"{status['missing']} pupil(s) have no mark yet. Enter a mark, or mark them absent or excused, then submit.")
    assessment.submitted_at = timezone.now()
    assessment.submitted_by = actor
    assessment.save(update_fields=["submitted_at", "submitted_by", "updated_at"])
    log_change(actor=actor, action="update", table_name="assessment", record_id=str(assessment.id), previous_value={"submitted": False},
               new_value={"submitted": True, "reason": (reason or "")[:300]}, school_id=assessment.school_id)
    return assessment


@transaction.atomic
def unsubmit_sheet(*, assessment: Assessment, actor, reason: str = "") -> Assessment:
    from apps.assessments.services import assert_can_enter, is_academic_admin

    assert_can_enter(actor=actor, assessment=assessment, reason=reason)
    session = assessment.session
    if session and session.status in (ExamSession.Status.CLOSED, ExamSession.Status.MODERATED) and not is_academic_admin(actor):
        raise ValidationError("Marking is closed. Ask the Director of Studies to reopen the exam event.")
    assessment.submitted_at = None
    assessment.submitted_by = None
    assessment.save(update_fields=["submitted_at", "submitted_by", "updated_at"])
    return assessment


def assert_ready_to_close(*, session: ExamSession) -> None:
    """Closing an exam event needs every paper submitted. Not applied to a school that has no result scheme yet."""
    if not (scheme_in_force(session.school_id) and session.set_type_id):
        return
    ready = session_readiness(session)
    if ready["papers"] and ready["waiting"]:
        names = ", ".join(f"{p['subject']} ({p['class_level']})" for p in ready["waiting"][:6])
        more = f" and {len(ready['waiting']) - 6} more" if len(ready["waiting"]) > 6 else ""
        raise ValidationError(f"{len(ready['waiting'])} of {ready['papers']} mark sheets are not submitted: {names}{more}. "
                              "Ask the teachers to submit them, or close anyway with a reason.")


# ---------- grading rules per class level ----------

GRADING_PRESETS = {
    "descriptors": {
        "label": "Lower primary descriptors (Exceeding, Meeting, Approaching, Beginning)",
        "bands": [(80, 100, "Exceeding", 4), (60, 79, "Meeting", 3), (40, 59, "Approaching", 2), (0, 39, "Beginning", 1)],
    },
    "letters": {
        "label": "Letter grades A to E",
        "bands": [(80, 100, "A", None), (70, 79, "B", None), (60, 69, "C", None), (50, 59, "D", None), (0, 49, "E", None)],
    },
    "ple": {
        "label": "Primary Leaving Examination style: D1 to F9",
        "bands": [(90, 100, "D1", 1), (80, 89, "D2", 2), (70, 79, "C3", 3), (60, 69, "C4", 4), (55, 59, "C5", 5),
                  (50, 54, "C6", 6), (45, 49, "P7", 7), (40, 44, "P8", 8), (0, 39, "F9", 9)],
    },
}


@transaction.atomic
def apply_grading_preset(*, preset: str, class_levels: list[ClassLevel], replace: bool, actor) -> dict:
    """Give each chosen class level its own grading scale from a starter preset. The bands stay editable afterwards."""
    spec = GRADING_PRESETS.get(preset)
    if spec is None:
        raise ValidationError("Unknown grading preset.")
    done, kept = [], []
    for level in class_levels:
        existing = GradingScale.objects.filter(school_id=actor.school_id, class_level=level, subject__isnull=True, effective_from__isnull=True)
        if existing.exists():
            if not replace:
                kept.append(level.name)
                continue
            existing.delete()
        scale = GradingScale.objects.create(school_id=actor.school_id, name=f"{level.name}: {spec['label']}", class_level=level, created_by=actor)
        GradingBand.objects.bulk_create([
            GradingBand(school_id=actor.school_id, grading_scale=scale, min_score=lo, max_score=hi, grade_label=label, points=pts)
            for lo, hi, label, pts in spec["bands"]])
        done.append(level.name)
    log_change(actor=actor, action="create", table_name="grading_scale", record_id=preset, previous_value=None,
               new_value={"preset": preset, "levels": done, "kept": kept}, school_id=actor.school_id)
    return {"applied_to": done, "kept_existing": kept}


# ---------- one screen for the three set-up decisions ----------

def setup_status(*, school_id) -> dict:
    """Where the school stands on: components, scheme, grading per class level. Drives the Exams page guide."""
    from apps.assessments.services import resolve_scale

    term = Term.objects.filter(school_id=school_id, is_current=True).first()
    on = term.start_date if term else datetime.date.today()
    types = list(ExamSetType.objects.filter(school_id=school_id, is_active=True))
    levels = list(ClassLevel.objects.filter(school_id=school_id).order_by("sequence", "name")) if hasattr(ClassLevel, "sequence") else list(ClassLevel.objects.filter(school_id=school_id))
    scheme_rows, grading_rows = [], []
    for level in levels:
        scheme = schemes.resolve_scheme(school_id=school_id, class_level_id=level.id, on_date=on)
        scheme_rows.append({"class_level": str(level.id), "name": level.name, "scheme": scheme.name if scheme else None,
                            "counts_continuous": bool(scheme and any(c.included and c.set_type.kind == ExamSetType.Kind.CONTINUOUS for c in scheme.components.all()))})
        scale = resolve_scale(school_id=school_id, subject_id=None, class_level_id=level.id, on_date=on)
        grading_rows.append({"class_level": str(level.id), "name": level.name, "scale": scale.name if scale else None,
                             "scope": "none" if scale is None else ("level" if scale.class_level_id else "default")})
    return {
        "components": {
            "done": any(t.kind == ExamSetType.Kind.EXAM for t in types),
            "exam_sets": [{"id": str(t.id), "name": t.name, "kind": t.kind} for t in types],
            "has_continuous": any(t.kind == ExamSetType.Kind.CONTINUOUS for t in types),
        },
        "scheme": {"done": bool(levels) and all(r["scheme"] for r in scheme_rows), "levels": scheme_rows,
                   "legacy_weights": not scheme_in_force(school_id)},
        "grading": {"done": bool(levels) and all(r["scale"] for r in grading_rows), "levels": grading_rows,
                    "presets": [{"key": k, "label": v["label"]} for k, v in GRADING_PRESETS.items()]},
    }
