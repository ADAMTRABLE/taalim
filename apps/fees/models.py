"""
Stage 2 §4.7 — Fees. Money is stored as integer minor units (Stage 2,
Assumption 11) — UGX has no minor currency unit in practice, so these
are effectively whole-shilling integers, never floats/decimals, to
avoid rounding ambiguity anywhere in the payment/allocation chain.

`fees` is deliberately a separate app from `payments` (Part 6's
architecture decision): fee structures/invoices change on a
school-term cadence edited by finance staff, while payments arrive
continuously — often from an external provider webhook — and need
their own retry/reconciliation concerns without fee-structure editing
logic tangled into that code path.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class FeeStructure(TenantScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    academic_year = models.ForeignKey("academics_structure.AcademicYear", on_delete=models.PROTECT, related_name="fee_structures")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.PROTECT, related_name="fee_structures")
    # Nullable = school-wide (applies to every class); set = specific
    # class level only (Stage 2 §4.7).
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.PROTECT, related_name="fee_structures"
    )
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=50, blank=True, help_text='e.g. "day", "boarding" — school-defined')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)

    def __str__(self) -> str:
        return f"{self.name} ({self.term.name})"


class FeeItem(TenantScopedModel):
    fee_structure = models.ForeignKey(FeeStructure, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=100, help_text="e.g. Tuition, Lunch, Transport, Exam Fee")
    amount_minor_units = models.PositiveBigIntegerField()
    is_mandatory = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.name}: {self.amount_minor_units}"


class Invoice(TenantScopedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="invoices")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.PROTECT, related_name="invoices")
    # Cached/derived from invoice_line — recomputed by
    # services.recompute_invoice_total() whenever lines change (Stage 2
    # normalization note: recalculated, not joined-and-summed on every read).
    total_amount_minor_units = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    generated_from_fee_structure = models.ForeignKey(
        FeeStructure, null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices"
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "term"], name="uniq_invoice_per_pupil_per_term")]
        indexes = [models.Index(fields=["school", "status"])]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.term.name}: {self.total_amount_minor_units}"


class InvoiceLine(TenantScopedModel):
    class LineType(models.TextChoices):
        STRUCTURE = "structure", "From Fee Structure"
        AD_HOC = "ad_hoc", "Ad-hoc Charge"
        DISCOUNT = "discount", "Discount"
        WAIVER = "waiver", "Waiver"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    fee_item = models.ForeignKey(FeeItem, null=True, blank=True, on_delete=models.SET_NULL, related_name="invoice_lines")
    description = models.CharField(max_length=255)
    # Always stored as a positive magnitude — DISCOUNT/WAIVER lines are
    # subtracted from the invoice total by line_type, not by sign, so
    # every amount in this table stays non-negative (defense against a
    # sign-flip bug corrupting a balance calculation silently).
    amount_minor_units = models.PositiveBigIntegerField()
    line_type = models.CharField(max_length=16, choices=LineType.choices)
    # Set on discount lines created by a bursary award, so a revoked award can take its own lines back.
    bursary = models.ForeignKey("fees.Bursary", null=True, blank=True, on_delete=models.SET_NULL, related_name="lines")
    # Marks money moved between terms (a waiver on the old term, an arrears charge on the new one) or an opening
    # balance from the previous system. Such lines are never discounted and are left out of "fees billed" figures.
    is_carry_forward = models.BooleanField(default=False)

    def __str__(self) -> str:
        return f"{self.description}: {self.amount_minor_units} ({self.line_type})"


class DiscountWaiver(TenantScopedModel):
    class WaiverType(models.TextChoices):
        SCHOLARSHIP = "scholarship", "Scholarship"
        SIBLING_DISCOUNT = "sibling_discount", "Sibling Discount"
        HARDSHIP_WAIVER = "hardship_waiver", "Hardship Waiver"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="discount_waivers")
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.SET_NULL, related_name="discount_waivers")
    waiver_type = models.CharField(max_length=20, choices=WaiverType.choices)
    amount_minor_units = models.PositiveBigIntegerField(null=True, blank=True)
    percent = models.PositiveSmallIntegerField(null=True, blank=True)
    approved_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_minor_units__isnull=False) | models.Q(percent__isnull=False),
                name="discount_waiver_requires_amount_or_percent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_waiver_type_display()} — {self.pupil.full_name}"


class Bursary(TenantScopedModel):
    """
    A standing fee reduction for one pupil (scholarship, bursary, sibling discount...), with a
    request -> approve workflow. Once approved it is applied to every covered invoice, existing and
    future, as a DISCOUNT line. Whole UGX integers; a percent or a fixed amount per term, never both.
    """

    class Kind(models.TextChoices):
        SCHOLARSHIP = "scholarship", "Scholarship"
        BURSARY = "bursary", "Bursary (need-based)"
        SIBLING = "sibling", "Sibling discount"
        STAFF_CHILD = "staff_child", "Staff child"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Awaiting approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REVOKED = "revoked", "Ended"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="bursaries")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    academic_year = models.ForeignKey("academics_structure.AcademicYear", on_delete=models.PROTECT, related_name="bursaries")
    # Empty = every term of the year; otherwise only this term.
    term = models.ForeignKey("academics_structure.Term", null=True, blank=True, on_delete=models.PROTECT, related_name="bursaries")
    percent = models.PositiveSmallIntegerField(null=True, blank=True)
    amount_minor_units = models.PositiveBigIntegerField(null=True, blank=True, help_text="Fixed amount per term")
    # Empty = the whole bill; otherwise only the fee item with this name (e.g. "Tuition").
    fee_item_name = models.CharField(max_length=100, blank=True)
    reason = models.TextField()
    sponsor = models.CharField(max_length=150, blank=True, help_text="Who funds it, if anyone (e.g. a church, an NGO)")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey("accounts.UserAccount", null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(percent__isnull=False, amount_minor_units__isnull=True)
                           | models.Q(percent__isnull=True, amount_minor_units__isnull=False)),
                name="bursary_percent_xor_amount",
            ),
        ]
        indexes = [models.Index(fields=["school", "status"]), models.Index(fields=["school", "pupil"])]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} — {self.pupil.full_name} ({self.status})"
