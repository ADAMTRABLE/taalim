"""
Multi-model writes for staff — per Part 6's rule (Assumption 17):
anything touching more than one model, or requiring an audit entry,
belongs in a service function, not scattered across a viewset.
"""

from __future__ import annotations

from django.db import transaction

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.staff.models import Staff


@transaction.atomic
def create_staff_member(
    *,
    school_id: str,
    actor: UserAccount,
    username_or_phone: str,
    password: str,
    role: str,
    staff_number: str,
    first_name: str,
    last_name: str,
    phone: str = "",
    email: str = "",
    job_title: str = "",
    hire_date=None,
    **bio,
) -> Staff:
    """
    Creates the UserAccount and Staff row together, atomically, and
    records the account creation in the audit log (Part 3's "Manage
    staff accounts" is a School-Admin-only, auditable action) — this
    is exactly the kind of "touches more than one model, needs an
    audit entry" write Part 6 says must go through a service function
    rather than a bare viewset.create().
    """
    user_account = UserAccount.objects.create_user(
        username_or_phone=username_or_phone,
        password=password,
        school_id=school_id,
        role=role,
        email=email,
    )

    staff = Staff.objects.create(
        school_id=school_id,
        user_account=user_account,
        staff_number=staff_number,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        email=email,
        job_title=job_title,
        hire_date=hire_date,
        created_by=actor,
        **bio,
    )

    log_change(
        actor=actor,
        action="create",
        table_name="staff",
        record_id=str(staff.id),
        new_value={
            "staff_number": staff_number,
            "first_name": first_name,
            "last_name": last_name,
            "role": role,
        },
        school_id=school_id,
    )

    return staff


def is_teacher_assigned(*, staff, subject_id, term_id, stream_id=None, class_level_id=None) -> bool:
    """
    Authorization check reused by apps.assessments.services.enter_scores —
    a teacher may only enter marks for subjects/classes they're
    actually assigned to (Part 3's permission matrix: "Own
    classes/subjects only"). Kept here, not duplicated in assessments,
    since TeacherAssignment is this app's model.
    """
    from apps.staff.models import TeacherAssignment

    qs = TeacherAssignment.objects.filter(staff=staff, subject_id=subject_id, term_id=term_id)
    if stream_id:
        qs = qs.filter(stream_id=stream_id)
    elif class_level_id:
        qs = qs.filter(class_level_id=class_level_id)
    return qs.exists()


BIO_FIELDS = ["gender", "date_of_birth", "address", "qualification", "qualification_details", "specialisation",
              "teacher_registration_number", "national_id", "emergency_contact_name", "emergency_contact_phone",
              "emergency_contact_relationship"]
SENSITIVE_FIELDS = {"national_id", "emergency_contact_name", "emergency_contact_phone", "emergency_contact_relationship"}


@transaction.atomic
def update_staff_member(*, actor, staff: Staff, changes: dict) -> Staff:
    """Audited update. Sensitive values are logged as changed/not changed, not copied into the log."""
    before, after = {}, {}
    for k, v in changes.items():
        old = getattr(staff, k)
        if old == v:
            continue
        mask = k in SENSITIVE_FIELDS
        before[k] = "(set)" if mask and old else old
        after[k] = "(updated)" if mask else v
        setattr(staff, k, v)
    if after:
        staff.save()
        if "employment_status" in changes:
            # A person who has left must not keep signing in; coming back switches it on again.
            account = staff.user_account
            should_be_active = staff.employment_status != Staff.EmploymentStatus.TERMINATED
            if account.is_active != should_be_active:
                account.is_active = should_be_active
                account.save(update_fields=["is_active"])
                after["login_enabled"] = should_be_active
        log_change(actor=actor, action="update", table_name="staff", record_id=str(staff.id),
                   previous_value=_jsonable(before), new_value=_jsonable(after), school_id=staff.school_id)
    return staff


def _jsonable(d: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in d.items()}
