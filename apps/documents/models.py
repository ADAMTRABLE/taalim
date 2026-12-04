"""
Stage 2 §4.9 — Documents. A generic file reference, not a file-upload
handler itself — `file_url` points at object storage (Stage 2's
pattern for every binary reference in this schema: PDFs and photos are
stored by reference, never as DB blobs). `owner_type`/`owner_id` form
a lightweight polymorphic reference (pupil/staff/school) rather than a
true Django GenericForeignKey, since RLS policies need a plain
`school_id` column to filter on regardless of which owner type a row
points at.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class Document(TenantScopedModel):
    class OwnerType(models.TextChoices):
        PUPIL = "pupil", "Pupil"
        STAFF = "staff", "Staff"
        SCHOOL = "school", "School"

    class DocumentType(models.TextChoices):
        BIRTH_CERTIFICATE = "birth_cert", "Birth Certificate"
        TRANSFER_LETTER = "transfer_letter", "Transfer Letter"
        ID = "id", "ID Document"
        CERTIFICATE = "certificate", "Certificate"
        OTHER = "other", "Other"

    owner_type = models.CharField(max_length=16, choices=OwnerType.choices)
    owner_id = models.UUIDField()
    document_type = models.CharField(max_length=20, choices=DocumentType.choices, default=DocumentType.OTHER)
    file_url = models.URLField()
    uploaded_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["school", "owner_type", "owner_id"])]

    def __str__(self) -> str:
        return f"{self.get_document_type_display()} ({self.owner_type}:{self.owner_id})"
