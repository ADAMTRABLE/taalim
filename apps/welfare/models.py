"""
Stage 2 §4.9 — Discipline, Medical/Welfare. The highest-sensitivity
tier in the whole schema (Part 3): visibility is need-to-know, not
role-default. Deliberately kept in its OWN app, separate from
`pupils`, specifically so the stricter access-control layer here can't
accidentally be bypassed through a general "pupil detail" endpoint
that doesn't apply the extra check (Part 6's app-boundary rationale).

`visibility_tier` on DisciplineRecord is NOT a stored column — Stage 2
is explicit that it "drives access-control checks, not a data field
per se — enforced in the permission layer." The enforcement lives in
permissions.py's `can_view_welfare_record()`, not here.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class DisciplineRecord(TenantScopedModel):
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="discipline_records")
    incident_date = models.DateField()
    description = models.TextField()
    action_taken = models.TextField(blank=True)
    recorded_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-incident_date"]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.incident_date}"


class MedicalRecord(TenantScopedModel):
    """
    One record per pupil. `access_list` from Stage 2's schema note is
    implemented as a separate join table (`MedicalRecordAccess`) —
    Stage 2 explicitly offers this as the alternative to JSONB, and a
    real table is queryable/RLS-able in a way an embedded JSON array
    of staff IDs isn't.
    """

    pupil = models.OneToOneField("pupils.Pupil", on_delete=models.CASCADE, related_name="medical_record")
    condition_notes = models.TextField(blank=True)
    allergies = models.TextField(blank=True)
    emergency_contact_name = models.CharField(max_length=200, blank=True)
    emergency_contact_phone = models.CharField(max_length=32, blank=True)

    def __str__(self) -> str:
        return f"Medical record — {self.pupil.full_name}"


class MedicalRecordAccess(TenantScopedModel):
    """
    Explicit allow-list entry: names a specific staff member as having
    access to one MedicalRecord beyond whatever their role would
    otherwise grant (Part 3: "an explicit allow-list per record for
    anyone beyond the default Head Teacher/Admin/relevant Class
    Teacher visibility"). e.g. a school nurse who isn't a class
    teacher for this pupil but needs to see their allergy notes.
    """

    medical_record = models.ForeignKey(MedicalRecord, on_delete=models.CASCADE, related_name="access_grants")
    staff = models.ForeignKey("staff.Staff", on_delete=models.CASCADE, related_name="+")
    granted_by = models.ForeignKey(
        "staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["medical_record", "staff"], name="uniq_medical_record_access")
        ]

    def __str__(self) -> str:
        return f"{self.staff} -> {self.medical_record}"
