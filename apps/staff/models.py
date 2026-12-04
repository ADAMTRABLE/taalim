"""
Stage 2 §4.4 — Staff. `Staff` carries employment data; login/role
identity stays on `UserAccount` (apps.accounts) — kept as two models,
one-to-one, rather than merging them, because not every UserAccount is
staff (guardians and pupils have accounts too, Phase 3+) and not every
employment record necessarily has system access from day one (e.g. a
support staff member entered for record-keeping before their account
is provisioned).
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel


class Staff(TenantScopedModel):
    class EmploymentStatus(models.TextChoices):
        ACTIVE = "active", "Active"
        ON_LEAVE = "on_leave", "On Leave"
        TERMINATED = "terminated", "Terminated"

    user_account = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_profile",
    )
    staff_number = models.CharField(max_length=32)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    job_title = models.CharField(max_length=100, blank=True)
    employment_status = models.CharField(
        max_length=16, choices=EmploymentStatus.choices, default=EmploymentStatus.ACTIVE
    )
    hire_date = models.DateField(null=True, blank=True)

    # Bio data (Step 2). All optional so existing records stay valid.
    class Gender(models.TextChoices):
        FEMALE = "F", "Female"
        MALE = "M", "Male"

    class Qualification(models.TextChoices):
        CERTIFICATE = "certificate", "Certificate (Grade III)"
        DIPLOMA = "diploma", "Diploma"
        DEGREE = "degree", "Bachelor's degree"
        POSTGRAD = "postgraduate", "Postgraduate"
        OTHER = "other", "Other"

    gender = models.CharField(max_length=1, choices=Gender.choices, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.CharField(max_length=255, blank=True)
    qualification = models.CharField(max_length=16, choices=Qualification.choices, blank=True)
    qualification_details = models.CharField(max_length=255, blank=True)  # institution / course / year
    specialisation = models.CharField(max_length=255, blank=True)  # e.g. "Mathematics, Science"
    teacher_registration_number = models.CharField(max_length=64, blank=True)
    # Sensitive: only returned to admins/head teachers and the person themselves.
    national_id = models.CharField(max_length=32, blank=True)
    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=32, blank=True)
    emergency_contact_relationship = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "staff_number"], name="uniq_staff_number_per_school")
        ]
        ordering = ["last_name", "first_name"]
        verbose_name_plural = "staff"

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name} ({self.staff_number})"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class TeacherAssignment(TenantScopedModel):
    """
    Stage 2 §4.4 — links a teacher to the subject/class they teach,
    per term. Re-declared each term rather than edited, so "who taught
    this class in Term 1 2026" stays answerable later (relevant for
    accountability on marks entry — Part 12's audit rationale extends
    to "who was even authorized to enter these marks").
    """

    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="teacher_assignments")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="teacher_assignments")
    # Same optional-stream pattern as pupils.Enrollment (Stage 1 §6) —
    # a class with no streams is assigned at class_level instead.
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="teacher_assignments"
    )
    stream = models.ForeignKey(
        "academics_structure.Stream", null=True, blank=True, on_delete=models.CASCADE, related_name="teacher_assignments"
    )
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="teacher_assignments")
    is_class_teacher = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["staff", "subject", "class_level", "stream", "term"],
                name="uniq_teacher_assignment",
            ),
            models.CheckConstraint(
                condition=models.Q(class_level__isnull=False) | models.Q(stream__isnull=False),
                name="teacher_assignment_requires_class_level_or_stream",
            ),
        ]
        indexes = [models.Index(fields=["school", "stream", "term"])]

    def __str__(self) -> str:
        placement = self.stream_id and str(self.stream) or str(self.class_level)
        return f"{self.staff.full_name} — {self.subject.name} @ {placement} ({self.term.name})"
