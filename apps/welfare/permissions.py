"""
Part 3: discipline/medical records are need-to-know by default, not
role-default-visible — even School Admin/Head Teacher access should
in principle be logged distinctly from routine academic data access
(the audit trail already covers this generically via
apps.core.audit.log_change, called from every write in services.py).

Default visibility: Platform Super Admin, School Admin, Head Teacher,
and the pupil's own current class teacher. Medical records additionally
honor explicit `MedicalRecordAccess` grants (e.g. a school nurse).
Discipline records have no such explicit-grant mechanism in the schema
(Stage 2 only specifies one for medical records) — a discipline case
needing wider visibility is a School Admin/Head Teacher decision made
through the ordinary channel, not a per-record ACL.
"""

from __future__ import annotations

from apps.accounts.models import UserAccount
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import TeacherAssignment


def _is_current_class_teacher(*, staff_profile, pupil: Pupil) -> bool:
    if not staff_profile:
        return False
    active_enrollment = Enrollment.objects.filter(pupil=pupil, status=Enrollment.Status.ACTIVE).first()
    if not active_enrollment:
        return False

    qs = TeacherAssignment.objects.filter(staff=staff_profile, is_class_teacher=True)
    if active_enrollment.stream_id:
        qs = qs.filter(stream_id=active_enrollment.stream_id)
    elif active_enrollment.class_level_id:
        qs = qs.filter(class_level_id=active_enrollment.class_level_id)
    else:
        return False
    return qs.exists()


def _has_default_visibility(actor: UserAccount, pupil: Pupil) -> bool:
    if actor.is_platform_super_admin:
        return True
    if actor.role in (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER):
        return True
    return _is_current_class_teacher(staff_profile=getattr(actor, "staff_profile", None), pupil=pupil)


def can_view_discipline_record(actor: UserAccount, pupil: Pupil) -> bool:
    return _has_default_visibility(actor, pupil)


def can_manage_discipline_record(actor: UserAccount, pupil: Pupil) -> bool:
    """Part 3 matrix: Admin/Head Teacher unrestricted; Class Teacher only their own class's incidents."""
    return _has_default_visibility(actor, pupil)


def can_view_medical_record(actor: UserAccount, pupil: Pupil) -> bool:
    if _has_default_visibility(actor, pupil):
        return True
    staff_profile = getattr(actor, "staff_profile", None)
    if not staff_profile:
        return False
    from apps.welfare.models import MedicalRecordAccess

    return MedicalRecordAccess.objects.filter(medical_record__pupil=pupil, staff=staff_profile).exists()


def can_manage_medical_record(actor: UserAccount, pupil: Pupil) -> bool:
    """Only Admin/Head Teacher/current class teacher create or edit — an explicit access grant is view-only."""
    return _has_default_visibility(actor, pupil)
