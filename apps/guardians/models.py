"""
Stage 2 §4.3 (as revised after the confirmed decision): `Guardian` is
fully tenant-scoped, like every other operational record — NOT a
platform-level identity. A person with children at two different
schools on the platform holds two completely separate Guardian rows,
one per tenant, with no cross-reference between them. This isn't a
convenience trade-off; it's the direct schema consequence of "tenants
are strictly independent and never share data at any point."
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel


class Guardian(TenantScopedModel):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    national_id = models.CharField(max_length=50, blank=True)
    # Nullable — a guardian record can exist before the guardian ever
    # self-registers for portal access (Phase 8 of the roadmap).
    user_account = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="guardian_profile",
    )

    class Meta:
        constraints = [
            # Unique WITHIN a school, not globally — the same phone
            # number can legitimately belong to a different Guardian
            # row in a different tenant (see module docstring).
            models.UniqueConstraint(
                fields=["school", "phone"],
                condition=models.Q(phone__gt=""),
                name="uniq_guardian_phone_per_school",
            )
        ]
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name} ({self.school.short_code})"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class PupilGuardian(TenantScopedModel):
    class RelationshipType(models.TextChoices):
        MOTHER = "mother", "Mother"
        FATHER = "father", "Father"
        GUARDIAN = "guardian", "Guardian"
        OTHER = "other", "Other"

    class PermissionLevel(models.TextChoices):
        FULL = "full", "Full"
        VIEW_ONLY = "view_only", "View Only"
        NO_PAYMENT = "no_payment", "No Payment"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="pupil_guardians")
    guardian = models.ForeignKey(Guardian, on_delete=models.CASCADE, related_name="pupil_guardians")
    relationship_type = models.CharField(max_length=16, choices=RelationshipType.choices)
    is_primary_contact = models.BooleanField(default=False)
    permission_level = models.CharField(max_length=16, choices=PermissionLevel.choices, default=PermissionLevel.FULL)
    priority_order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["pupil", "guardian"], name="uniq_pupil_guardian_pair")
        ]
        ordering = ["priority_order"]

    def __str__(self) -> str:
        return f"{self.guardian.full_name} -> {self.pupil.full_name} ({self.relationship_type})"


class ParentRequest(TenantScopedModel):
    """Something a parent asks the school to do, because it needs a person to check it (no SMS yet)."""

    class Kind(models.TextChoices):
        PASSWORD_RESET = "password_reset", "Password reset"
        PHONE_CHANGE = "phone_change", "Change of phone number"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Done"
        REJECTED = "rejected", "Declined"

    guardian = models.ForeignKey(Guardian, on_delete=models.CASCADE, related_name="requests")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    new_phone = models.CharField(max_length=32, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_note = models.CharField(max_length=300, blank=True)

    class Meta:
        indexes = [models.Index(fields=["school", "status"])]
        ordering = ["-created_at"]


class ParentFeedback(TenantScopedModel):
    """A parent's comment or query about one child's fees, attendance or marks, answered by the right staff."""

    class Topic(models.TextChoices):
        FEES = "fees", "Fees"
        ATTENDANCE = "attendance", "Attendance"
        MARKS = "marks", "Marks"
        OTHER = "other", "Other"

    guardian = models.ForeignKey(Guardian, on_delete=models.CASCADE, related_name="feedback")
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="parent_feedback")
    topic = models.CharField(max_length=12, choices=Topic.choices)
    message = models.TextField(max_length=1000)
    reply = models.TextField(max_length=1000, blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    replied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["school", "topic"])]
        ordering = ["-created_at"]
