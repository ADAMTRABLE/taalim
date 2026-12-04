"""
Stage 2 §4.3 — Pupils, Admissions, Enrollment, Transfers.

The load-bearing design decision here is `Enrollment`: a pupil's class
placement is a time-bound HISTORY, not a field on Pupil that gets
overwritten. Promotion, repeating a class, and transfers all create a
NEW Enrollment row and close the old one — never an in-place edit —
so "what class was this pupil in during Term 2 2024?" stays answerable
forever (Stage 1 §10).
"""

from django.db import models

from apps.core.models import TenantScopedModel


class Pupil(TenantScopedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        TRANSFERRED = "transferred", "Transferred"
        GRADUATED = "graduated", "Graduated"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Sex(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"

    # Unique per school, immutable once set (Stage 1 §8 — schools will
    # resist any system that hides this behind an opaque ID; the
    # DB-level UUID `id` is for internal joins, this is the number
    # staff actually use on paper). Immutability is enforced at the
    # serializer level (read-only after creation), not the DB, since
    # Postgres has no first-class "write-once" column constraint.
    admission_number = models.CharField(max_length=32)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    other_names = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=8, choices=Sex.choices, blank=True)
    photo_url = models.URLField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    admission_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "admission_number"], name="uniq_admission_number_per_school")
        ]
        indexes = [
            models.Index(fields=["school", "status"]),
            models.Index(fields=["school", "last_name", "first_name"]),
        ]
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name} ({self.admission_number})"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Enrollment(TenantScopedModel):
    class EnrollmentType(models.TextChoices):
        NEW = "new", "New"
        PROMOTED = "promoted", "Promoted"
        REPEATED = "repeated", "Repeated"
        TRANSFERRED_IN = "transferred_in", "Transferred In"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    pupil = models.ForeignKey(Pupil, on_delete=models.CASCADE, related_name="enrollments")
    academic_year = models.ForeignKey(
        "academics_structure.AcademicYear", on_delete=models.PROTECT, related_name="enrollments"
    )
    # A class with no streams enrolls pupils directly at class_level;
    # a class with streams enrolls at stream instead (Stage 1 §6/§10 —
    # streams are optional, this is the schema consequence).
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.PROTECT, related_name="enrollments"
    )
    stream = models.ForeignKey(
        "academics_structure.Stream", null=True, blank=True, on_delete=models.PROTECT, related_name="enrollments"
    )
    enrollment_type = models.CharField(max_length=16, choices=EnrollmentType.choices)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [
            # Exactly one ACTIVE enrollment per pupil per academic year
            # (Stage 2 §4.3) — a partial unique index, since "at most
            # one" only applies to active rows; closed history can and
            # should accumulate freely.
            models.UniqueConstraint(
                fields=["pupil", "academic_year"],
                condition=models.Q(status="active"),
                name="uniq_active_enrollment_per_pupil_per_year",
            ),
            models.CheckConstraint(
                condition=models.Q(class_level__isnull=False) | models.Q(stream__isnull=False),
                name="enrollment_requires_class_level_or_stream",
            ),
        ]
        indexes = [models.Index(fields=["school", "pupil", "academic_year"])]
        ordering = ["-start_date"]

    def save(self, *args, **kwargs):
        # The class is always stored; a stream only refines it.
        if self.stream_id and not self.class_level_id:
            self.class_level_id = self.stream.class_level_id
        super().save(*args, **kwargs)

    @property
    def label(self) -> str:
        return self.stream.label if self.stream_id else (self.class_level.name if self.class_level_id else "")

    def __str__(self) -> str:
        return f"{self.pupil.full_name} @ {self.label} ({self.academic_year.name})"


class AdmissionApplication(TenantScopedModel):
    """
    One child's application. Pipeline: submitted -> (waitlisted) -> offered -> accepted (becomes a pupil),
    or rejected / withdrawn at any point before that. "reviewed" is kept for older records.
    """

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        REVIEWED = "reviewed", "Reviewed"
        WAITLISTED = "waitlisted", "Waiting list"
        OFFERED = "offered", "Place offered"
        ACCEPTED = "accepted", "Admitted"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    reference = models.CharField(max_length=24, blank=True)
    prospective_pupil_name = models.CharField(max_length=200)
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    other_names = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=8, blank=True)
    previous_school = models.CharField(max_length=200, blank=True)
    previous_class = models.CharField(max_length=50, blank=True)
    guardian_name = models.CharField(max_length=150, blank=True)
    guardian_relationship = models.CharField(max_length=64, blank=True)
    guardian_contact = models.CharField(max_length=100, blank=True)  # phone
    guardian_email = models.EmailField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    desired_class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.SET_NULL
    )
    desired_academic_year = models.ForeignKey(
        "academics_structure.AcademicYear", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUBMITTED)
    applied_on = models.DateField(null=True, blank=True)
    decision_date = models.DateField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)
    resulting_pupil = models.ForeignKey(
        Pupil, null=True, blank=True, on_delete=models.SET_NULL, related_name="admission_application"
    )
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "reference"], condition=~models.Q(reference=""), name="uniq_application_reference")]
        indexes = [models.Index(fields=["school", "status"])]

    def __str__(self) -> str:
        return f"{self.prospective_pupil_name} ({self.status})"


class Transfer(TenantScopedModel):
    class TransferType(models.TextChoices):
        OUT = "out", "Transferred Out"
        IN = "in", "Transferred In"
        INTER_CAMPUS = "inter_campus", "Inter-Campus"

    pupil = models.ForeignKey(Pupil, on_delete=models.CASCADE, related_name="transfers")
    transfer_type = models.CharField(max_length=16, choices=TransferType.choices)
    # Free text, deliberately — the origin/destination school may not
    # be on this platform at all (Stage 1: "transfers happen mid-year,
    # informally, with inconsistent paperwork"), so this can't be a FK.
    origin_school_name = models.CharField(max_length=255, blank=True)
    destination_school_name = models.CharField(max_length=255, blank=True)
    reason = models.TextField(blank=True)
    transfer_date = models.DateField()
    related_enrollment = models.ForeignKey(
        Enrollment, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers"
    )

    class Meta:
        indexes = [models.Index(fields=["school", "pupil"])]
        ordering = ["-transfer_date"]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.get_transfer_type_display()} ({self.transfer_date})"


class PupilProfile(TenantScopedModel):
    """
    Bio data that is not part of the pupil's identity row: where the child lives, who to call in an
    emergency, learning-support needs. One row per pupil, created on first save. Medical records stay in
    the welfare app, which logs every read of them.
    """

    class Residence(models.TextChoices):
        DAY = "day", "Day scholar"
        BOARDING = "boarding", "Boarder"

    pupil = models.OneToOneField(Pupil, on_delete=models.CASCADE, related_name="profile")
    nationality = models.CharField(max_length=60, blank=True)
    religion = models.CharField(max_length=60, blank=True)
    place_of_birth = models.CharField(max_length=100, blank=True)
    home_address = models.CharField(max_length=255, blank=True)
    village = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=100, blank=True)
    residence = models.CharField(max_length=10, choices=Residence.choices, default=Residence.DAY)
    house = models.CharField(max_length=60, blank=True)
    previous_school = models.CharField(max_length=150, blank=True)
    previous_class = models.CharField(max_length=60, blank=True)
    learning_support_note = models.TextField(blank=True)
    emergency_name = models.CharField(max_length=120, blank=True)
    emergency_phone = models.CharField(max_length=32, blank=True)
    emergency_relationship = models.CharField(max_length=60, blank=True)
    emergency2_name = models.CharField(max_length=120, blank=True)
    emergency2_phone = models.CharField(max_length=32, blank=True)
    emergency2_relationship = models.CharField(max_length=60, blank=True)


class PupilPhoto(TenantScopedModel):
    """The photo is re-encoded on upload (see apps/branding/images.py) and kept in the database, apart from the pupil row so lists never load image bytes."""

    pupil = models.OneToOneField(Pupil, on_delete=models.CASCADE, related_name="photo")
    data = models.BinaryField()
    content_type = models.CharField(max_length=32)
