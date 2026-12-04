"""
Part 16 — Data Migration.

NOTE on schema: Stage 2's table catalog doesn't itemize import-batch
tracking tables (the roadmap's Phase 10 row lists no new DB work), but
the preview/review workflow it describes — parse, validate, show the
Registrar/Admin a summary, THEN commit — has no way to persist that
in-between state without something like these two models. Added here
as a reasonable, documented extension rather than silently inventing
schema the blueprint didn't ask for.

`ImportBatch` is the upload; `ImportRow` is one CSV row's outcome.
Nothing commits to the real domain tables (Pupil, Guardian, ...) until
`services.commit_import_batch()` runs, and even then only rows marked
`valid` — a `flagged` row is never silently dropped or guessed at
(Part 16's explicit requirement), it just stays out of the commit
until someone fixes the source file and re-imports, or enters the
exception by hand.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class ImportBatch(TenantScopedModel):
    class EntityType(models.TextChoices):
        PUPILS = "pupils", "Pupils"
        GUARDIANS = "guardians", "Guardians"
        OPENING_BALANCES = "opening_balances", "Opening Balances"

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        VALIDATED = "validated", "Validated"
        COMMITTED = "committed", "Committed"
        FAILED = "failed", "Failed"

    entity_type = models.CharField(max_length=20, choices=EntityType.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.UPLOADED)
    uploaded_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    original_filename = models.CharField(max_length=255, blank=True)
    # {"total_rows": n, "valid_count": n, "flagged_count": n, "committed_count": n}
    summary = models.JSONField(default=dict, blank=True)
    committed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.get_entity_type_display()} import ({self.status})"


class ImportRow(TenantScopedModel):
    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        FLAGGED = "flagged", "Flagged"
        COMMITTED = "committed", "Committed"

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="rows")
    row_number = models.PositiveIntegerField()
    raw_data = models.JSONField()
    normalized_data = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    # List of {"field": ..., "reason": ...} — always a SPECIFIC reason
    # per row, per Part 16 ("the import summary lists every flagged
    # row with a specific reason"), never a generic "invalid" catch-all.
    errors = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["row_number"]

    def __str__(self) -> str:
        return f"Row {self.row_number} ({self.status})"
