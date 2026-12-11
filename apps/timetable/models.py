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

    stream = models.ForeignKey("academics_structure.Stream", on_delete=models.CASCADE, related_name="timetable_slots")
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
                name="uniq_stream_period_slot",
            ),
            # A teacher can't teach two classes in the same period.
            models.UniqueConstraint(
                fields=["staff", "day_of_week", "period_number", "term"],
                name="uniq_staff_period_slot",
            ),
        ]
        ordering = ["day_of_week", "period_number"]

    def __str__(self) -> str:
        return f"{self.stream} — {self.subject.name} (day {self.day_of_week}, period {self.period_number})"
