"""
Multi-model, audited writes for the pupil lifecycle (Part 6,
Assumption 17). Every function here either creates more than one
model in one logical operation, or changes pupil/enrollment state in
a way that must be traceable later — exactly the cases the blueprint
says don't belong directly in a viewset.
"""

from __future__ import annotations

import datetime

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream
from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer


@transaction.atomic
def resolve_placement(*, academic_year, class_level, stream):
    """The class a pupil is placed in, plus the stream if any. A streamed class must use its streams."""
    if not class_level and not stream:
        raise ValidationError("Choose the class the pupil joins.")
    if stream and class_level and stream.class_level_id != class_level.id:
        raise ValidationError(f"{stream.label} is not a stream of {class_level.name}.")
    level = class_level or stream.class_level
    if not stream:
        names = list(Stream.objects.filter(class_level=level, academic_year=academic_year).order_by("name").values_list("name", flat=True))
        if names:
            raise ValidationError(f"{level.name} is split into streams for {academic_year.name} ({', '.join(f'{level.name} - {n}' for n in names)}). Choose one.")
    return level, stream


def admit_pupil(
    *,
    school_id: str,
    actor: UserAccount,
    admission_number: str,
    first_name: str,
    last_name: str,
    academic_year: AcademicYear,
    class_level: ClassLevel | None = None,
    stream: Stream | None = None,
    other_names: str = "",
    date_of_birth=None,
    sex: str = "",
    admission_date=None,
    application: AdmissionApplication | None = None,
) -> Pupil:
    """
    Creates a Pupil AND its first Enrollment atomically — a pupil
    without an enrollment (or vice versa) is an invalid intermediate
    state that should never be observable outside this function. If an
    AdmissionApplication is supplied, it's marked accepted and linked
    to the resulting pupil in the same transaction.
    """
    class_level, stream = resolve_placement(academic_year=academic_year, class_level=class_level, stream=stream)

    pupil = Pupil.objects.create(
        school_id=school_id,
        admission_number=admission_number,
        first_name=first_name,
        last_name=last_name,
        other_names=other_names,
        date_of_birth=date_of_birth,
        sex=sex,
        admission_date=admission_date or datetime.date.today(),
        created_by=actor,
    )

    enrollment = Enrollment.objects.create(
        school_id=school_id,
        pupil=pupil,
        academic_year=academic_year,
        class_level=class_level,
        stream=stream,
        enrollment_type=Enrollment.EnrollmentType.NEW,
        start_date=admission_date or datetime.date.today(),
        created_by=actor,
    )

    if application is not None:
        application.status = AdmissionApplication.Status.ACCEPTED
        application.decision_date = datetime.date.today()
        application.resulting_pupil = pupil
        application.save(update_fields=["status", "decision_date", "resulting_pupil", "updated_at"])

    log_change(
        actor=actor,
        action="create",
        table_name="pupil",
        record_id=str(pupil.id),
        new_value={"admission_number": admission_number, "first_name": first_name, "last_name": last_name},
        school_id=school_id,
    )

    return pupil


@transaction.atomic
def promote_enrollment(
    *,
    pupil: Pupil,
    actor: UserAccount,
    academic_year: AcademicYear,
    class_level: ClassLevel | None = None,
    stream: Stream | None = None,
    enrollment_type: str = Enrollment.EnrollmentType.PROMOTED,
) -> Enrollment:
    """
    Closes the pupil's current active enrollment (if any) and opens a
    NEW one for the target academic year — never edits the old row in
    place, so "what class was this pupil in last year" stays
    answerable (Stage 1 §10). This is the one function that should be
    used for promotion, repeating a class, or any other class-year
    change — never a direct `Enrollment.objects.filter(...).update()`.
    """
    class_level, stream = resolve_placement(academic_year=academic_year, class_level=class_level, stream=stream)
    if pupil.status != Pupil.Status.ACTIVE and enrollment_type != Enrollment.EnrollmentType.TRANSFERRED_IN:
        raise ValidationError(f"{pupil.full_name} is {pupil.get_status_display().lower()} and cannot be moved to another class.")

    current_active = Enrollment.objects.select_for_update().filter(pupil=pupil, status=Enrollment.Status.ACTIVE).first()
    if current_active:
        if current_active.academic_year_id == academic_year.id:
            raise ValidationError("This pupil already has an active enrollment for that academic year.")
        current_active.status = Enrollment.Status.CLOSED
        current_active.end_date = datetime.date.today()
        current_active.save(update_fields=["status", "end_date", "updated_at"])

    new_enrollment = Enrollment.objects.create(
        school_id=pupil.school_id,
        pupil=pupil,
        academic_year=academic_year,
        class_level=class_level,
        stream=stream,
        enrollment_type=enrollment_type,
        start_date=datetime.date.today(),
        created_by=actor,
    )

    log_change(
        actor=actor,
        action="create",
        table_name="enrollment",
        record_id=str(new_enrollment.id),
        new_value={"academic_year": academic_year.name, "enrollment_type": enrollment_type},
        school_id=pupil.school_id,
    )

    return new_enrollment


@transaction.atomic
def transfer_pupil_out(
    *,
    pupil: Pupil,
    actor: UserAccount,
    destination_school_name: str = "",
    reason: str = "",
    transfer_date=None,
) -> Transfer:
    """Closes the active enrollment, marks the pupil transferred, and records a Transfer — atomically."""
    transfer_date = transfer_date or datetime.date.today()

    active_enrollment = Enrollment.objects.select_for_update().filter(
        pupil=pupil, status=Enrollment.Status.ACTIVE
    ).first()
    if active_enrollment:
        active_enrollment.status = Enrollment.Status.CLOSED
        active_enrollment.end_date = transfer_date
        active_enrollment.save(update_fields=["status", "end_date", "updated_at"])

    pupil.status = Pupil.Status.TRANSFERRED
    pupil.save(update_fields=["status", "updated_at"])

    transfer = Transfer.objects.create(
        school_id=pupil.school_id,
        pupil=pupil,
        transfer_type=Transfer.TransferType.OUT,
        destination_school_name=destination_school_name,
        reason=reason,
        transfer_date=transfer_date,
        related_enrollment=active_enrollment,
        created_by=actor,
    )

    log_change(
        actor=actor,
        action="update",
        table_name="pupil",
        record_id=str(pupil.id),
        previous_value={"status": "active"},
        new_value={"status": "transferred", "destination": destination_school_name},
        school_id=pupil.school_id,
    )

    return transfer
