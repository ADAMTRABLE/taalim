"""
Stage 2 §4.7 — Payments. Split from `fees` per Part 6's architecture
decision: payments arrive continuously, often via an external
provider webhook, and need their own retry/reconciliation concerns
without fee-structure editing logic tangled into this code path.
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel


class Payment(TenantScopedModel):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank"
        MOBILE_MONEY = "mobile_money", "Mobile Money"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        FAILED = "failed", "Failed"
        REVERSED = "reversed", "Reversed"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="payments")
    amount_minor_units = models.PositiveBigIntegerField()
    method = models.CharField(max_length=16, choices=Method.choices)
    # "pesapal" for mobile money (confirmed aggregator, Part 19) —
    # blank for cash/bank, which are bursar-recorded, not
    # provider-mediated.
    provider = models.CharField(max_length=32, blank=True)
    provider_reference = models.CharField(max_length=128, blank=True)
    # Set by the screen once per form so a double-click or a retry after a dropped connection cannot record the money twice.
    client_reference = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    paid_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            # Idempotency for webhook reconciliation (Part 10: "a
            # replayed/duplicate webhook can't double-credit a
            # payment") — unique WITHIN a school, not globally, since
            # provider references aren't guaranteed globally unique
            # across every school's separate merchant account.
            models.UniqueConstraint(
                fields=["school", "provider_reference"],
                condition=models.Q(provider_reference__gt=""),
                name="uniq_payment_provider_reference_per_school",
            ),
            models.UniqueConstraint(
                fields=["school", "client_reference"],
                condition=models.Q(client_reference__gt=""),
                name="uniq_payment_client_reference_per_school",
            ),
        ]
        indexes = [models.Index(fields=["provider_reference"])]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.amount_minor_units} ({self.status})"


class PaymentAllocation(TenantScopedModel):
    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="allocations")
    invoice_line = models.ForeignKey("fees.InvoiceLine", on_delete=models.CASCADE, related_name="allocations")
    amount_minor_units = models.PositiveBigIntegerField()

    def __str__(self) -> str:
        return f"{self.payment_id} -> {self.invoice_line_id}: {self.amount_minor_units}"


class Receipt(TenantScopedModel):
    payment = models.OneToOneField(Payment, on_delete=models.CASCADE, related_name="receipt")
    receipt_number = models.CharField(max_length=32)
    pdf_url = models.URLField(blank=True)
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "receipt_number"], name="uniq_receipt_number_per_school")]

    def __str__(self) -> str:
        return self.receipt_number


class ReceiptSequence(TenantScopedModel):
    """
    One row per school — the counter `generate_receipt_number()` locks
    (SELECT ... FOR UPDATE) and increments atomically, so two
    concurrent payments can never be issued the same receipt number.
    A plain `Receipt.objects.count() + 1` would race under concurrent
    writes; this doesn't.
    """

    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="uniq_receipt_sequence_per_school")]


class PaymentReversal(TenantScopedModel):
    """
    A refund/reversal is a NEW record referencing the original payment
    — never a deleted or silently-edited Payment row (Part 11) — so
    the full financial trail (what was paid, and separately, that it
    was later reversed and why) stays intact.
    """

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="reversals")
    amount_minor_units = models.PositiveBigIntegerField()
    reason = models.TextField(blank=True)
    reversed_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reversed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Reversal of {self.payment_id}: {self.amount_minor_units}"


class Refund(TenantScopedModel):
    """
    Money handed back to a parent out of a payment that was never spent on fees (an overpayment or a
    payment made in error). Requested by the bursar, approved by someone else with approval rights, then
    marked paid when the cash or transfer actually leaves. From approval on, the amount is no longer
    available as credit, so it can never be spent twice.
    """

    class Status(models.TextChoices):
        REQUESTED = "requested", "Awaiting approval"
        APPROVED = "approved", "Approved, not yet paid out"
        PAID = "paid", "Paid out"
        REJECTED = "rejected", "Declined"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="refunds")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount_minor_units = models.PositiveBigIntegerField()
    method = models.CharField(max_length=16, choices=Payment.Method.choices)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)
    payout_reference = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount_minor_units__gt=0), name="refund_amount_positive")]
        indexes = [models.Index(fields=["school", "status"])]
        ordering = ["-created_at"]


class CashUp(TenantScopedModel):
    """End-of-day count of the drawer against what the system says should be there. One per school per day."""

    date = models.DateField()
    expected_cash_minor_units = models.BigIntegerField()
    counted_cash_minor_units = models.BigIntegerField()
    variance_minor_units = models.BigIntegerField()
    mobile_money_minor_units = models.BigIntegerField(default=0)
    bank_minor_units = models.BigIntegerField(default=0)
    payment_count = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(auto_now_add=True)
    reopened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reopened_at = models.DateTimeField(null=True, blank=True)
    reopen_reason = models.CharField(max_length=300, blank=True)
    is_closed = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "date"], name="uniq_cashup_per_day")]
        ordering = ["-date"]
