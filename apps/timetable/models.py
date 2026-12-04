"""
Stage 2 §4.5 — Timetable. The two unique constraints below are the
whole point of this model: they make clash detection a database
guarantee, not something application code has to remember to check.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class TimetableSlot(TenantScopedModel):
    class DayOfWeek(models.IntegerChoices):
        MONDAY = 1, "Monday"
        TUESDAY = 2, "Tuesday"
        WEDNESDAY = 3, "Wednesday"
        THURSDAY = 4, "Thursday"
        FRIDAY = 5, "Friday"

    # A timetable belongs to a class: to one of its streams if the class has streams, to the whole class if not.
    class_level = models.ForeignKey("academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="timetable_slots")
    stream = models.ForeignKey("academics_structure.Stream", null=True, blank=True, on_delete=models.CASCADE, related_name="timetable_slots")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="timetable_slots")
    staff = models.ForeignKey("staff.Staff", on_delete=models.CASCADE, related_name="timetable_slots")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="timetable_slots")
    day_of_week = models.PositiveSmallIntegerField(choices=DayOfWeek.choices)
    period_number = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=50, blank=True)

    class Meta:
        constraints = [
            # A stream can't be in two places at once in the same period.
            models.UniqueConstraint(
                fields=["stream", "day_of_week", "period_number", "term"],
                condition=models.Q(stream__isnull=False),
                name="uniq_stream_period_slot",
            ),
            # Nor can a whole class (one with no streams).
            models.UniqueConstraint(
                fields=["class_level", "day_of_week", "period_number", "term"],
                condition=models.Q(stream__isnull=True),
                name="uniq_class_period_slot",
            ),
            # A teacher can't teach two classes in the same period.
            models.UniqueConstraint(
                fields=["staff", "day_of_week", "period_number", "term"],
                name="uniq_staff_period_slot",
            ),
        ]
        ordering = ["day_of_week", "period_number"]

    def save(self, *args, **kwargs):
        if self.stream_id and not self.class_level_id:
            self.class_level_id = self.stream.class_level_id
        super().save(*args, **kwargs)

    @property
    def class_label(self) -> str:
        return self.stream.label if self.stream_id else self.class_level.name

    def __str__(self) -> str:
        return f"{self.class_label} — {self.subject.name} (day {self.day_of_week}, period {self.period_number})"


class Period(TenantScopedModel):
    """The school's bell schedule: when period N starts and ends, for one class level or for the whole school."""

    class_level = models.ForeignKey("academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="periods",
                                    help_text="Leave empty for a period that applies to every class.")
    number = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=40, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_break = models.BooleanField(default=False, help_text="A break or lunch: nothing can be scheduled in it.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "class_level", "number"], name="uniq_period_number_per_class")]
        ordering = ["number"]
