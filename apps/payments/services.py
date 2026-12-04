"""
The highest-scrutiny service module in the project (Part 19's Risks
table flags this test suite explicitly). Every function here is
wrapped in a transaction with row-level locking on exactly the rows
whose consistency matters, per Part 11:

  - allocation is FIFO (oldest outstanding charge first) by default,
    overridable per-call to a specific set of invoice lines
  - SUM(allocations for a payment) must never exceed the payment's
    own amount — enforced by construction here (we stop allocating
    once the payment is exhausted), not just documented as a rule
  - reversal never deletes or edits history — it adds a new
    PaymentReversal record and the original Payment's status changes,
    but every PaymentAllocation it ever made stays exactly as it was
  - webhook confirmation is idempotent against replay
"""

from __future__ import annotations

import datetime
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.fees.models import Invoice, InvoiceLine
from apps.fees.services import recompute_invoice_total
from apps.payments.models import Payment, PaymentAllocation, PaymentReversal, Receipt, ReceiptSequence
from apps.pupils.models import Pupil


@transaction.atomic
def generate_receipt_number(school_id: str) -> str:
    sequence, _ = ReceiptSequence.objects.select_for_update().get_or_create(school_id=school_id)
    sequence.last_number += 1
    sequence.save(update_fields=["last_number", "updated_at"])
    return f"RCT-{sequence.last_number:06d}"


def _allocated_amount_for_line(invoice_line: InvoiceLine) -> int:
    """Sum of allocations from CONFIRMED payments only — reversed/failed/pending payments don't count as paid."""
    return sum(
        PaymentAllocation.objects.filter(
            invoice_line=invoice_line, payment__status=Payment.Status.CONFIRMED
        ).values_list("amount_minor_units", flat=True)
    )


def recompute_invoice_status(invoice: Invoice) -> Invoice:
    if invoice.status == Invoice.Status.VOID:
        return invoice

    total_allocated = sum(_allocated_amount_for_line(line) for line in invoice.lines.all())

    if total_allocated <= 0:
        new_status = Invoice.Status.OPEN
    elif total_allocated >= invoice.total_amount_minor_units:
        new_status = Invoice.Status.PAID
    else:
        new_status = Invoice.Status.PARTIALLY_PAID

    if new_status != invoice.status:
        invoice.status = new_status
        invoice.save(update_fields=["status", "updated_at"])
    return invoice


@transaction.atomic
def release_excess_allocations(invoice: Invoice) -> int:
    """
    When a bill is reduced after money was paid against it (a bursary or waiver arriving late), the
    part paid beyond the new total is not "spent": it goes back to the pupil as credit. Allocations
    are trimmed from the last line backwards, so the credit is derived (unspent payment) exactly like
    any other overpayment and no balance is stored. Returns the amount released.
    """
    allocs = list(PaymentAllocation.objects.select_for_update().filter(
        invoice_line__invoice=invoice, payment__status=Payment.Status.CONFIRMED).order_by("-created_at", "-id"))
    excess = sum(a.amount_minor_units for a in allocs) - invoice.total_amount_minor_units
    released = 0
    for a in allocs:
        if excess <= 0:
            break
        cut = min(a.amount_minor_units, excess)
        if cut == a.amount_minor_units:
            a.delete()
        else:
            a.amount_minor_units -= cut
            a.save(update_fields=["amount_minor_units"])
        excess -= cut
        released += cut
    return released


def _invoice_room(invoice_id) -> int:
    """What the bill still owes: its current total less confirmed money already allocated to it."""
    total = Invoice.objects.filter(id=invoice_id).values_list("total_amount_minor_units", flat=True).first() or 0
    paid = sum(PaymentAllocation.objects.filter(
        invoice_line__invoice_id=invoice_id, payment__status=Payment.Status.CONFIRMED).values_list("amount_minor_units", flat=True))
    return max(total - paid, 0)


def _open_lines(pupil: Pupil, target_line_ids: list[str] | None):
    """Locked, oldest-first open chargeable lines for a pupil (all of them, or just the chosen ones)."""
    qs = InvoiceLine.objects.select_for_update().filter(
        invoice__pupil=pupil,
        invoice__status__in=[Invoice.Status.OPEN, Invoice.Status.PARTIALLY_PAID],
        line_type__in=[InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC],
    )
    if target_line_ids:
        qs = qs.filter(id__in=target_line_ids)
    return list(qs.order_by("invoice__term__start_date", "created_at"))


def _allocate_up_to(*, payment: Payment, lines, remaining: int, touched: set) -> list[PaymentAllocation]:
    """Spend `remaining` of `payment` on `lines`, stopping the moment it runs out. Never over-fills a line."""
    made = []
    for line in lines:
        if remaining <= 0:
            break
        line_remaining = line.amount_minor_units - _allocated_amount_for_line(line)
        # A bill reduced by a discount or waiver owes less than its lines add up to: never take more than the bill still owes.
        line_remaining = min(line_remaining, _invoice_room(line.invoice_id))
        if line_remaining <= 0:
            continue
        amount = min(remaining, line_remaining)
        made.append(PaymentAllocation.objects.create(
            school_id=payment.school_id, payment=payment, invoice_line=line, amount_minor_units=amount,
        ))
        remaining -= amount
        touched.add(line.invoice_id)
    return made


@transaction.atomic
def allocate_payment(*, payment: Payment, target_line_ids: list[str] | None = None) -> list[PaymentAllocation]:
    """
    Default: oldest-outstanding-charge-first (FIFO) across the pupil's
    open invoice lines. Override: bursar specifies exactly which
    line(s) this payment settles (e.g. "this is for transport only").
    Allocation stops the moment the payment is exhausted, so
    sum(allocations) <= payment.amount holds by construction. Whatever
    is left over is NOT lost: it is the pupil's credit (see
    `credit_available`) and can be applied to any bill later.
    """
    if payment.status != Payment.Status.CONFIRMED:
        raise ValidationError("Only a confirmed payment can be allocated.")
    touched: set = set()
    allocations = _allocate_up_to(
        payment=payment, lines=_open_lines(payment.pupil, target_line_ids),
        remaining=payment.amount_minor_units, touched=touched,
    )
    for invoice_id in touched:
        recompute_invoice_status(Invoice.objects.get(id=invoice_id))
    return allocations


def unallocated_amount(payment: Payment) -> int:
    """The part of a confirmed payment not (yet) spent on any charge."""
    spent = sum(PaymentAllocation.objects.filter(payment=payment).values_list("amount_minor_units", flat=True))
    # Money promised back to the parent (approved) or already handed back (paid) is no longer credit.
    from apps.payments.models import Refund
    returned = sum(Refund.objects.filter(payment=payment, status__in=[Refund.Status.APPROVED, Refund.Status.PAID]).values_list("amount_minor_units", flat=True))
    return max(payment.amount_minor_units - spent - returned, 0)


def credit_available(pupil: Pupil) -> int:
    """
    A pupil's credit = money received and confirmed but not yet spent on
    any charge. Derived from the payment records, never stored as a
    separate balance, so it cannot drift: reversing a payment removes its
    unspent part automatically, and applying credit just adds ordinary
    allocations. Pending, failed and reversed payments never count.
    """
    return sum(unallocated_amount(p) for p in Payment.objects.filter(pupil=pupil, status=Payment.Status.CONFIRMED))


@transaction.atomic
def apply_credit(
    *, pupil: Pupil, actor: UserAccount, target_line_ids: list[str] | None = None, amount_minor_units: int | None = None,
) -> int:
    """
    Spend the pupil's credit on any of their open bills: the lines chosen
    (any term), or oldest-first when none are chosen. Optionally capped at
    `amount_minor_units`. Credit is taken from the oldest payments first,
    and each use is a normal PaymentAllocation row, so history is
    preserved and a later reversal of the source payment stays correct.
    Returns the amount applied.
    """
    payments = list(Payment.objects.select_for_update().filter(
        pupil=pupil, status=Payment.Status.CONFIRMED).order_by("paid_at", "created_at"))
    available = sum(unallocated_amount(p) for p in payments)
    if available <= 0:
        raise ValidationError("This pupil has no credit to apply.")
    lines = _open_lines(pupil, target_line_ids)
    if not lines:
        raise ValidationError("There is nothing owed on the chosen charges.")
    owed = sum(max(l.amount_minor_units - _allocated_amount_for_line(l), 0) for l in lines)
    if owed <= 0:
        raise ValidationError("There is nothing owed on the chosen charges.")
    budget = min(available, owed)
    if amount_minor_units is not None:
        if amount_minor_units > available:
            raise ValidationError(f"Only UGX {available:,} of credit is available.")
        budget = min(budget, amount_minor_units)

    touched: set = set()
    applied = 0
    for payment in payments:
        if budget - applied <= 0:
            break
        leftover = unallocated_amount(payment)
        if leftover <= 0:
            continue
        made = _allocate_up_to(payment=payment, lines=lines, remaining=min(leftover, budget - applied), touched=touched)
        applied += sum(m.amount_minor_units for m in made)
    for invoice_id in touched:
        recompute_invoice_status(Invoice.objects.get(id=invoice_id))
    log_change(
        actor=actor, action="update", table_name="pupil_credit", record_id=str(pupil.id),
        new_value={"applied_minor_units": applied, "target_line_ids": [str(i) for i in target_line_ids or []]},
        school_id=pupil.school_id,
    )
    return applied


@transaction.atomic
def record_payment(
    *,
    pupil: Pupil,
    amount_minor_units: int,
    method: str,
    actor: UserAccount,
    target_line_ids: list[str] | None = None,
    client_reference: str = "",
) -> Payment:
    """
    Manual (cash/bank) payment recording — confirmed immediately, since
    the bursar is physically recording money already received (Part
    11: "Cash/bank payments: recorded directly as confirmed by the
    bursar"). Mobile money goes through initiate + confirm_mobile_money_webhook
    instead, never this function.
    """
    if method == Payment.Method.MOBILE_MONEY:
        raise ValidationError("Mobile money payments must go through the webhook confirmation flow, not record_payment().")

    if client_reference:
        again = Payment.objects.filter(client_reference=client_reference).first()
        if again is not None:
            if again.pupil_id != pupil.id or again.amount_minor_units != amount_minor_units or again.method != method:
                raise ValidationError("That submission reference was already used for a different payment.")
            again.was_replay = True  # the caller reports 200 instead of 201; nothing new is recorded
            return again
    staff_profile = getattr(actor, "staff_profile", None)
    payment = Payment.objects.create(
        school_id=pupil.school_id, pupil=pupil, amount_minor_units=amount_minor_units, method=method, client_reference=client_reference,
        status=Payment.Status.CONFIRMED, paid_at=timezone.now(), recorded_by=staff_profile, created_by=actor,
    )

    allocate_payment(payment=payment, target_line_ids=target_line_ids)

    Receipt.objects.create(
        school_id=pupil.school_id, payment=payment, receipt_number=generate_receipt_number(pupil.school_id),
    )

    log_change(
        actor=actor, action="create", table_name="payment", record_id=str(payment.id),
        new_value={"amount_minor_units": amount_minor_units, "method": method}, school_id=pupil.school_id,
    )

    return payment


@transaction.atomic
def initiate_mobile_money_payment(*, pupil: Pupil, amount_minor_units: int, actor: UserAccount) -> Payment:
    """
    Creates the PENDING payment record representing "awaiting provider
    confirmation." The actual Pesapal-hosted checkout redirect is
    PesapalAdapter.initiate_payment() (stubbed — see providers.py) —
    this function only owns the local bookkeeping side, which is real
    and testable regardless of live provider access.
    """
    provider_reference = f"PESAPAL-{uuid.uuid4()}"
    payment = Payment.objects.create(
        school_id=pupil.school_id, pupil=pupil, amount_minor_units=amount_minor_units,
        method=Payment.Method.MOBILE_MONEY, provider="pesapal", provider_reference=provider_reference,
        status=Payment.Status.PENDING, created_by=actor,
    )
    log_change(
        actor=actor, action="create", table_name="payment", record_id=str(payment.id),
        new_value={"amount_minor_units": amount_minor_units, "method": "mobile_money", "status": "pending"},
        school_id=pupil.school_id,
    )
    return payment


@transaction.atomic
def confirm_mobile_money_webhook(*, provider_reference: str, provider: str = "pesapal") -> Payment | None:
    """
    Idempotent against replay (Part 10): if this provider_reference is
    already CONFIRMED, this is a no-op returning the existing payment
    — a duplicated webhook delivery can't double-credit it. Returns
    None if no matching PENDING payment exists at all (unrecognized
    reference — logged by the caller, not raised, since webhook
    endpoints should return 200 even for references they don't
    recognize, to stop the provider from endlessly retrying).
    """
    payment = Payment.objects.select_for_update().filter(provider_reference=provider_reference).first()
    if payment is None:
        return None
    if payment.status == Payment.Status.CONFIRMED:
        return payment  # already processed — safe no-op

    payment.status = Payment.Status.CONFIRMED
    payment.paid_at = timezone.now()
    payment.save(update_fields=["status", "paid_at", "updated_at"])

    allocate_payment(payment=payment)

    Receipt.objects.get_or_create(
        payment=payment,
        defaults={"school_id": payment.school_id, "receipt_number": generate_receipt_number(payment.school_id)},
    )

    log_change(
        actor=None, action="update", table_name="payment", record_id=str(payment.id),
        previous_value={"status": "pending"}, new_value={"status": "confirmed", "provider": provider},
        school_id=payment.school_id,
    )

    return payment


@transaction.atomic
def reverse_payment(*, payment: Payment, actor: UserAccount, reason: str = "") -> PaymentReversal:
    """
    Never deletes or edits the original Payment's allocation history —
    marks it REVERSED and records a separate PaymentReversal (Part 11).
    Affected invoices are recomputed immediately afterward, since
    `recompute_invoice_status` already excludes non-CONFIRMED payments'
    allocations from the "amount paid" calculation.
    """
    if payment.status != Payment.Status.CONFIRMED:
        raise ValidationError("Only a confirmed payment can be reversed.")
    from apps.payments.models import Refund
    if Refund.objects.filter(payment=payment, status__in=[Refund.Status.APPROVED, Refund.Status.PAID]).exists():
        raise ValidationError("Part of this payment has already been refunded, so it cannot also be reversed.")

    affected_invoice_ids = set(
        PaymentAllocation.objects.filter(payment=payment).values_list("invoice_line__invoice_id", flat=True)
    )

    payment.status = Payment.Status.REVERSED
    payment.save(update_fields=["status", "updated_at"])

    staff_profile = getattr(actor, "staff_profile", None)
    reversal = PaymentReversal.objects.create(
        school_id=payment.school_id, payment=payment, amount_minor_units=payment.amount_minor_units,
        reason=reason, reversed_by=staff_profile, created_by=actor,
    )

    for invoice_id in affected_invoice_ids:
        recompute_invoice_status(Invoice.objects.get(id=invoice_id))

    log_change(
        actor=actor, action="reverse", table_name="payment", record_id=str(payment.id),
        previous_value={"status": "confirmed"}, new_value={"status": "reversed", "reason": reason},
        school_id=payment.school_id,
    )

    return reversal
