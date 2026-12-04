"""
Stage 2 §4.10 — optional module, toggle-gated. Deliberately minimal:
Stage 2 itself defers detailed schema for this module ("deferred to
Stage 5 roadmap phasing... consistent with their MVP-optional
status"), and most primary schools have modest or no transport
program (Stage 1 §36).
"""

from django.db import models

from apps.core.models import TenantScopedModel


class TransportRoute(TenantScopedModel):
    name = models.CharField(max_length=150)
    vehicle_info = models.CharField(max_length=200, blank=True)

    def __str__(self) -> str:
        return self.name


class PupilTransportAssignment(TenantScopedModel):
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="transport_assignments")
    route = models.ForeignKey(TransportRoute, on_delete=models.CASCADE, related_name="pupil_assignments")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "route"], name="uniq_pupil_transport_assignment")]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} -> {self.route.name}"
