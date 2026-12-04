"""
Stage 2 §4.5 — Attendance. Fields `is_offline_captured`, `synced_at`,
and `idempotency_key` exist specifically for Part 15's offline
capture/sync workflow — a teacher on a low-spec Android device with no
signal marks the register locally, and it syncs (and reconciles
conflicts) once connectivity returns.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class PupilAttendance(TenantScopedModel):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        EXCUSED = "excused", "Excused"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="attendance_records")
    enrollment = models.ForeignKey("pupils.Enrollment", on_delete=models.CASCADE, related_name="attendance_records")
    date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices)
    reason_code = models.CharField(max_length=50, blank=True)
    marked_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_offline_captured = models.BooleanField(default=False)
    synced_at = models.DateTimeField(null=True, blank=True)
    # Lets a retried offline-sync submission be applied safely without
    # double-processing — see services.sync_offline_attendance.
    idempotency_key = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["pupil", "date"], name="uniq_attendance_per_pupil_per_day"),
            models.UniqueConstraint(
                fields=["school", "idempotency_key"],
                condition=models.Q(idempotency_key__gt=""),
                name="uniq_attendance_idempotency_key_per_school",
            ),
        ]
        indexes = [
            models.Index(fields=["school", "date"]),
        ]
        ordering = ["-date"]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.date}: {self.status}"
