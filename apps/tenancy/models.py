"""
Stage 2 §4.1 — Tenancy & Configuration.

`School` is the tenant itself and is deliberately NOT a TenantScopedModel
(it has no `school` FK to itself). Everything else in this app IS
tenant-scoped, including `GradingScale`/`GradingBand` — confirmed in
Stage 2 that grading is a per-school configuration, never a shared or
system-wide scale.
"""

import uuid

from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel


class School(TimeStampedModel):
    """The tenant. Every other tenant-scoped table hangs off this via `school_id`."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    short_code = models.SlugField(max_length=32, unique=True)
    motto = models.CharField(max_length=255, blank=True)
    logo_url = models.URLField(blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    subscription_tier = models.CharField(max_length=32, default="standard")

    class Meta:
        indexes = [models.Index(fields=["status"])]

    def __str__(self) -> str:
        return self.name


class SchoolConfig(TimeStampedModel):
    """One-to-one configuration object for a school."""

    class CommunicationChannel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"

    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="config")
    term_count_per_year = models.PositiveSmallIntegerField(default=3)
    default_communication_channel = models.CharField(
        max_length=16, choices=CommunicationChannel.choices, default=CommunicationChannel.SMS
    )
    # SMS vendor deliberately left unconfigured at Phase 1 — see Part 19
    # of the blueprint ("SMS vendor: deliberately deferred"). The
    # communication app (Phase 9) reads this but no adapter is wired to it yet.
    features_enabled = models.JSONField(
        default=dict,
        blank=True,
        help_text="Per-school module toggles, e.g. {'transport': false, 'library': false}",
    )
    # Retention policy is "flag for review", never auto-purge — confirmed
    # decision, Part 10.
    data_retention_years = models.PositiveSmallIntegerField(default=7)

    def __str__(self) -> str:
        return f"Config for {self.school.name}"


class Campus(TenantScopedModel):
    name = models.CharField(max_length=255)
    address = models.TextField(blank=True)
    is_main_campus = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="uniq_campus_name_per_school")
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.school.short_code})"


class GradingScale(TenantScopedModel):
    """
    Confirmed decision: each school configures its own grading bands —
    there is no platform-wide grading scale (Stage 1 Assumption 1,
    reconfirmed in Stage 5's pre-coding decisions).
    """

    name = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False, help_text="School-wide default (used when no scoped scale applies)")
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="grading_scales"
    )
    subject = models.ForeignKey(
        "academics_structure.Subject", null=True, blank=True, on_delete=models.CASCADE, related_name="grading_scales"
    )
    effective_from = models.DateField(null=True, blank=True, help_text="Applies to terms starting on or after this date")

    def __str__(self) -> str:
        return f"{self.name} ({self.school.short_code})"


class GradingBand(TenantScopedModel):
    grading_scale = models.ForeignKey(GradingScale, on_delete=models.CASCADE, related_name="bands")
    min_score = models.PositiveSmallIntegerField()
    max_score = models.PositiveSmallIntegerField()
    grade_label = models.CharField(max_length=16)
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    comment_template = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["min_score"]

    def __str__(self) -> str:
        return f"{self.grade_label} [{self.min_score}-{self.max_score}]"
