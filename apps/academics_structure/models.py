"""
Stage 2 §4.2 — Academic Structure. All tenant-scoped (Part 9), all
protected by the same RLS pattern as Phase 1's tenancy app.

Business rules that can't be expressed as plain DB constraints (only
one current academic year per school; no term date overlap within a
year) are enforced in apps/academics_structure/services.py, not here —
per the blueprint's business-logic-placement rule (Part 6): models
hold fields and simple validation, services hold multi-step/
cross-record rules.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class AcademicYear(TenantScopedModel):
    name = models.CharField(max_length=20, help_text='e.g. "2026"')
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="uniq_academic_year_name_per_school")
        ]
        ordering = ["-start_date"]

    def __str__(self) -> str:
        return f"{self.name} ({self.school.short_code})"


class Term(TenantScopedModel):
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="terms")
    name = models.CharField(max_length=50, help_text='e.g. "Term 1"')
    sequence = models.PositiveSmallIntegerField()
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)
    next_term_begins = models.DateField(null=True, blank=True, help_text="Printed on report cards")

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    # A closed term is frozen: no marks, attendance or timetable edits (marks only change through an approved
    # re-mark request). Money for the term stays open to the bursar.
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["academic_year", "sequence"], name="uniq_term_sequence_per_year")
        ]
        ordering = ["academic_year", "sequence"]

    def __str__(self) -> str:
        return f"{self.name} ({self.academic_year.name})"


def stream_label(class_name: str, stream_name: str | None = None) -> str:
    """"P7 - Blue" for a streamed placement, "P7" for a class with no stream."""
    return f"{class_name} - {stream_name}" if stream_name else class_name


class ClassLevel(TenantScopedModel):
    class CurriculumMode(models.TextChoices):
        THEMATIC = "thematic", "Thematic"
        SUBJECT_BASED = "subject_based", "Subject-based"

    name = models.CharField(max_length=50, help_text='e.g. "P1"')
    sequence = models.PositiveSmallIntegerField(help_text="Ordering for promotion, e.g. P1=1 ... P7=7")
    curriculum_mode = models.CharField(
        max_length=16, choices=CurriculumMode.choices, default=CurriculumMode.SUBJECT_BASED
    )
    # Seats for an unstreamed class (a streamed class uses each stream's own capacity). Empty = no limit.
    capacity = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="uniq_class_level_name_per_school"),
            models.UniqueConstraint(fields=["school", "sequence"], name="uniq_class_level_sequence_per_school"),
        ]
        ordering = ["sequence"]

    def __str__(self) -> str:
        return f"{self.name} ({self.school.short_code})"


class Stream(TenantScopedModel):
    """
    Streams are optional (Stage 1, Assumption 3) and re-declared each
    academic year (Stage 2 §4.2) — a class with no stream rows is a
    perfectly valid small school, not a data gap.
    """

    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name="streams")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="streams")
    name = models.CharField(max_length=50)
    capacity = models.PositiveSmallIntegerField(null=True, blank=True)
    # Class-teacher assignment (Stage 2 §4.2) deferred to Phase 4 once
    # apps.staff.TeacherAssignment exists — left as a plain nullable FK
    # placeholder is intentionally NOT added here to avoid a forward
    # reference into an app that doesn't exist yet; Phase 4 adds it.

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["class_level", "academic_year", "name"], name="uniq_stream_name_per_class_year"
            )
        ]
        ordering = ["class_level__sequence", "name"]

    @staticmethod
    def clean_name(class_name: str, raw: str) -> str:
        """A stream stores only its own part ("Blue"). "P7 Blue" / "P7 - Blue" typed by a user becomes "Blue"."""
        import re
        name = " ".join((raw or "").split())
        m = re.match(rf"^{re.escape(class_name)}\s*[-\u2013:]?\s*(.+)$", name, flags=re.IGNORECASE)
        return (m.group(1).strip() if m else name)

    def save(self, *args, **kwargs):
        self.name = self.clean_name(self.class_level.name, self.name)
        super().save(*args, **kwargs)

    @property
    def label(self) -> str:
        """The one way a stream is ever shown: "P7 - Blue". A stream does not exist without its class."""
        return stream_label(self.class_level.name, self.clean_name(self.class_level.name, self.name))

    display_name = label  # older call sites

    def __str__(self) -> str:
        return f"{self.label} ({self.academic_year.name})"


class Subject(TenantScopedModel):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, blank=True)
    is_thematic_group = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_subject_name_per_school")]

    def __str__(self) -> str:
        return self.name


class ClassSubject(TenantScopedModel):
    """Which subjects are offered at which class level, for a given academic year."""

    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name="class_subjects")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="class_subjects")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="class_subjects")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["class_level", "subject", "academic_year"], name="uniq_class_subject_per_year"
            )
        ]

    def __str__(self) -> str:
        return f"{self.subject.name} @ {self.class_level.name} ({self.academic_year.name})"
