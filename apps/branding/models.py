from django.db import models

from apps.core.models import TenantScopedModel

DEFAULT_ACCENT = "#1f3d2f"


class SchoolBranding(TenantScopedModel):
    """
    How a school's receipts and report cards look. One row per school. Images are small,
    re-encoded on upload (see images.py) and kept in the database for now; the PDFs read them
    from here, so there is no file storage to configure or secure.
    """

    logo_data = models.BinaryField(null=True, blank=True)
    logo_type = models.CharField(max_length=24, blank=True)
    # A full-width banner that replaces the printed school name and contact lines.
    letterhead_data = models.BinaryField(null=True, blank=True)
    letterhead_type = models.CharField(max_length=24, blank=True)
    accent_color = models.CharField(max_length=7, default=DEFAULT_ACCENT)
    receipt_footer_note = models.CharField(max_length=300, blank=True)
    report_footer_note = models.CharField(max_length=300, blank=True)
    receipt_signature_label = models.CharField(max_length=60, default="Received by")
    report_left_label = models.CharField(max_length=60, default="Class teacher")
    report_right_label = models.CharField(max_length=60, default="Head teacher")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="uniq_branding_per_school")]

    def __str__(self) -> str:
        return f"Branding for {self.school_id}"
