"""
The one real business rule here — a pupil can only be linked to a
guardian in the SAME tenant — can't be expressed as a plain FK
constraint (Django FKs don't compare a third column across two related
rows), so it's enforced explicitly here rather than trusted to always
hold. Defense-in-depth: RLS would already stop a normal request from
even fetching a cross-tenant guardian_id to pass in, but this check
means the invariant holds even if that changes.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.audit import log_change
from apps.guardians.models import Guardian, PupilGuardian
from apps.pupils.models import Pupil


@transaction.atomic
def link_guardian_to_pupil(
    *,
    pupil: Pupil,
    guardian: Guardian,
    actor,
    relationship_type: str,
    is_primary_contact: bool = False,
    permission_level: str = PupilGuardian.PermissionLevel.FULL,
    priority_order: int = 1,
) -> PupilGuardian:
    if str(pupil.school_id) != str(guardian.school_id):
        raise ValidationError(
            "A pupil can only be linked to a guardian in the same school — "
            "guardians are never shared across tenants."
        )

    link = PupilGuardian.objects.create(
        school_id=pupil.school_id,
        pupil=pupil,
        guardian=guardian,
        relationship_type=relationship_type,
        is_primary_contact=is_primary_contact,
        permission_level=permission_level,
        priority_order=priority_order,
        created_by=actor,
    )

    log_change(
        actor=actor,
        action="create",
        table_name="pupil_guardian",
        record_id=str(link.id),
        new_value={"pupil": str(pupil.id), "guardian": str(guardian.id), "relationship_type": relationship_type},
        school_id=pupil.school_id,
    )

    return link
