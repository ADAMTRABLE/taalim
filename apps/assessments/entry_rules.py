"""
Who may enter marks on a mark sheet, and on what footing.

  own        the person is assigned to teach this subject in this class this term. Enters marks normally.
  on_behalf  a class teacher (for any subject of their own class) or the Director of Studies (for any subject) entering
             marks for a subject someone else teaches. A reason is required each time; it is kept with the mark.
  admin      the head teacher / school administrator / platform administrator. As before: any sheet, no reason needed.
  None       nobody else. A subject teacher sees and enters only the subjects assigned to them.

A class teacher or the Director of Studies who also teaches a subject is "own" for that subject, so no reason is asked.

Stream detail: an exam paper is made for a whole class level, but a teacher is often assigned to one stream of it. That
assignment covers the class's paper, and, for such a teacher, only the pupils of their stream (see `_covers`).
"""
from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q

from apps.accounts.models import UserAccount
from apps.pupils.models import Enrollment
from apps.staff.models import TeacherAssignment

OWN, ON_BEHALF, ADMIN = "own", "on_behalf", "admin"
SCOPED_ROLES = {UserAccount.Role.TEACHER, UserAccount.Role.CLASS_TEACHER}


def _is_academic_admin(actor) -> bool:
    from apps.assessments.services import is_academic_admin

    return is_academic_admin(actor)


class EntryScope:
    """One person's teaching assignments, loaded once per request and asked about many sheets."""

    def __init__(self, actor):
        self.actor = actor
        self.is_admin = _is_academic_admin(actor)
        staff = getattr(actor, "staff_profile", None)
        self.assignments = list(TeacherAssignment.objects.filter(staff=staff).select_related("stream")) if staff else []
        self._pupil_stream: dict = {}

    # -- placement helpers --

    @staticmethod
    def _level_of(assessment) -> str | None:
        return assessment.class_level_id or (assessment.stream.class_level_id if assessment.stream_id else None)

    def _stream_of_pupil(self, pupil, assessment):
        key = (pupil.id, assessment.term_id)
        if key not in self._pupil_stream:
            row = Enrollment.objects.filter(pupil=pupil, academic_year=assessment.term.academic_year, status=Enrollment.Status.ACTIVE).values_list("stream_id", flat=True).first()
            self._pupil_stream[key] = row
        return self._pupil_stream[key]

    def _covers(self, a: TeacherAssignment, assessment, pupil=None) -> bool:
        """Does this assignment's class (or stream) include the sheet and, when given, the pupil?"""
        if a.term_id != assessment.term_id:
            return False
        level = self._level_of(assessment)
        if assessment.stream_id:  # a paper for one stream
            return a.stream_id == assessment.stream_id or (a.stream_id is None and a.class_level_id == level)
        if a.stream_id is None:  # a paper for a whole class, a teacher of the whole class
            return a.class_level_id == assessment.class_level_id
        if a.stream.class_level_id != assessment.class_level_id:
            return False
        # a paper for a whole class, a teacher of one stream: their own pupils only
        return pupil is None or self._stream_of_pupil(pupil, assessment) == a.stream_id

    # -- the two questions --

    def teaches(self, assessment, pupil=None) -> bool:
        return any(a.subject_id == assessment.subject_id and self._covers(a, assessment, pupil) for a in self.assignments)

    def is_class_teacher_of(self, assessment, pupil=None) -> bool:
        return any(a.is_class_teacher and self._covers(a, assessment, pupil) for a in self.assignments)

    def basis(self, assessment, pupil=None) -> str | None:
        if self.teaches(assessment, pupil):
            return OWN
        if self.is_admin:
            return ON_BEHALF if self.actor.role == UserAccount.Role.DIRECTOR_OF_STUDIES else ADMIN
        if self.is_class_teacher_of(assessment, pupil):
            return ON_BEHALF
        return None

    # -- what a restricted person can see --

    @property
    def restricted(self) -> bool:
        return self.actor.role in SCOPED_ROLES and not self.is_admin

    def visible(self, qs):
        """Assessments this person may see: their own subjects, and every subject of a class they are class teacher of."""
        q = Q(pk__in=[])
        for a in self.assignments:
            place = (Q(stream=a.stream) | Q(stream__isnull=True, class_level=a.stream.class_level_id)) if a.stream_id else (Q(class_level=a.class_level_id) | Q(stream__class_level=a.class_level_id))
            q |= Q(term_id=a.term_id) & place & (Q() if a.is_class_teacher else Q(subject_id=a.subject_id))
        return qs.filter(q)


def assert_can_enter(*, actor, assessment, pupil=None, reason: str = "", scope: EntryScope | None = None) -> str:
    """Raises unless `actor` may enter marks on this sheet (for this pupil); returns the footing: own / on_behalf / admin."""
    basis = (scope or EntryScope(actor)).basis(assessment, pupil)
    if basis is None:
        raise PermissionDenied("You are not assigned to teach this subject/class for this term.")
    if basis == ON_BEHALF and not (reason or "").strip():
        raise ValidationError("Give a reason for entering marks on behalf of the subject teacher.")
    return basis
