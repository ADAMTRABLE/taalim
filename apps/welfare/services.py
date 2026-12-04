"""
Every write here is need-to-know-checked before it happens, and
audited afterward — sensitive-record access is explicitly called out
in Part 3/10 as needing its own accountability trail, distinct from
routine academic writes.
"""

from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.pupils.models import Pupil
from apps.welfare.models import DisciplineRecord, MedicalRecord, MedicalRecordAccess
from apps.welfare.permissions import can_manage_discipline_record, can_manage_medical_record


@transaction.atomic
def record_incident(
    *, pupil: Pupil, actor: UserAccount, incident_date, description: str, action_taken: str = ""
) -> DisciplineRecord:
    if not can_manage_discipline_record(actor, pupil):
        raise PermissionDenied("You do not have access to record a discipline incident for this pupil.")

    staff_profile = getattr(actor, "staff_profile", None)
    record = DisciplineRecord.objects.create(
        school_id=pupil.school_id, pupil=pupil, incident_date=incident_date, description=description,
        action_taken=action_taken, recorded_by=staff_profile, created_by=actor,
    )
    log_change(
        actor=actor, action="create", table_name="discipline_record", record_id=str(record.id),
        new_value={"pupil": str(pupil.id), "incident_date": str(incident_date)}, school_id=pupil.school_id,
    )
    return record


@transaction.atomic
def create_or_update_medical_record(
    *,
    pupil: Pupil,
    actor: UserAccount,
    condition_notes: str = "",
    allergies: str = "",
    emergency_contact_name: str = "",
    emergency_contact_phone: str = "",
) -> MedicalRecord:
    if not can_manage_medical_record(actor, pupil):
        raise PermissionDenied("You do not have access to manage this pupil's medical record.")

    record, created = MedicalRecord.objects.update_or_create(
        pupil=pupil,
        defaults={
            "school_id": pupil.school_id, "condition_notes": condition_notes, "allergies": allergies,
            "emergency_contact_name": emergency_contact_name, "emergency_contact_phone": emergency_contact_phone,
        },
    )
    log_change(
        actor=actor, action="create" if created else "update", table_name="medical_record", record_id=str(record.id),
        new_value={"pupil": str(pupil.id)}, school_id=pupil.school_id,
    )
    return record


@transaction.atomic
def grant_medical_access(*, medical_record: MedicalRecord, staff, actor: UserAccount) -> MedicalRecordAccess:
    """Explicitly widening who can VIEW — only someone with manage rights can grant this (e.g. Admin adding the school nurse)."""
    if not can_manage_medical_record(actor, medical_record.pupil):
        raise PermissionDenied("You do not have access to grant medical-record access for this pupil.")

    granter_staff_profile = getattr(actor, "staff_profile", None)
    grant, _created = MedicalRecordAccess.objects.get_or_create(
        school_id=medical_record.school_id, medical_record=medical_record, staff=staff,
        defaults={"granted_by": granter_staff_profile, "created_by": actor},
    )
    log_change(
        actor=actor, action="create", table_name="medical_record_access", record_id=str(grant.id),
        new_value={"medical_record": str(medical_record.id), "staff": str(staff.id)}, school_id=medical_record.school_id,
    )
    return grant


@transaction.atomic
def revoke_medical_access(*, medical_record: MedicalRecord, staff, actor: UserAccount) -> bool:
    """Takes a staff member off a record's allow-list. Same authority as granting; audited either way."""
    if not can_manage_medical_record(actor, medical_record.pupil):
        raise PermissionDenied("You do not have access to change who can see this pupil's medical record.")

    grant = MedicalRecordAccess.objects.filter(medical_record=medical_record, staff=staff).first()
    if grant is None:
        return False
    grant_id = str(grant.id)
    grant.delete()
    log_change(
        actor=actor, action="delete", table_name="medical_record_access", record_id=grant_id,
        previous_value={"medical_record": str(medical_record.id), "staff": str(staff.id)}, school_id=medical_record.school_id,
    )
    return True
