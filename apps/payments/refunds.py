"""Refunds of unspent credit: request (bursar) -> approve (someone else with approval rights) -> mark paid."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.audit import log_change
from apps.payments.models import Payment, Refund
from apps.payments.services import unallocated_amount


def _snap(r: Refund) -> dict:
    return {"payment": str(r.payment_id), "amount": r.amount_minor_units, "method": r.method, "status": r.status, "reason": r.reason}


@transaction.atomic
def request_refund(*, actor, payment: Payment, amount_minor_units: int, method: str, reason: str) -> Refund:
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status != Payment.Status.CONFIRMED:
        raise ValidationError("Only a confirmed payment can be refunded.")
    if not reason.strip():
        raise ValidationError("Say why the money is being returned.")
    if amount_minor_units <= 0:
        raise ValidationError("The refund must be more than zero.")
    room = unallocated_amount(payment)
    if amount_minor_units > room:
        raise ValidationError(f"Only UGX {room:,} of this payment is unspent and can be refunded. Money already used on fees cannot be returned.")
    if method not in Payment.Method.values:
        raise ValidationError("Choose how the money will be returned.")
    r = Refund.objects.create(school_id=payment.school_id, pupil=payment.pupil, payment=payment, amount_minor_units=amount_minor_units,
                              method=method, reason=reason.strip(), requested_by=actor, created_by=actor)
    log_change(actor=actor, action="create", table_name="refund", record_id=str(r.id), new_value=_snap(r), school_id=payment.school_id)
    return r


@transaction.atomic
def decide(*, actor, refund: Refund, approve: bool, note: str = "") -> Refund:
    refund = Refund.objects.select_for_update().get(pk=refund.pk)
    if refund.status != Refund.Status.REQUESTED:
        raise ValidationError("This refund has already been decided.")
    if refund.requested_by_id == actor.id:
        raise ValidationError("A refund must be approved by someone other than the person who asked for it.")
    if not approve and not note.strip():
        raise ValidationError("Say why the refund is declined.")
    if approve:
        room = unallocated_amount(refund.payment)  # requested refunds hold nothing, so this is what is still free
        if refund.amount_minor_units > room:
            raise ValidationError(f"The credit has since been used. Only UGX {room:,} of this payment is still unspent.")
    before = _snap(refund)
    refund.status = Refund.Status.APPROVED if approve else Refund.Status.REJECTED
    refund.decided_by, refund.decided_at, refund.decision_note = actor, timezone.now(), note.strip()[:300]
    refund.save()
    log_change(actor=actor, action="update", table_name="refund", record_id=str(refund.id), previous_value=before, new_value=_snap(refund), school_id=refund.school_id)
    return refund


@transaction.atomic
def mark_paid(*, actor, refund: Refund, reference: str = "") -> Refund:
    refund = Refund.objects.select_for_update().get(pk=refund.pk)
    if refund.status != Refund.Status.APPROVED:
        raise ValidationError("Only an approved refund can be marked as paid.")
    if refund.method != Payment.Method.CASH and not reference.strip():
        raise ValidationError("Enter the bank or mobile money reference of the transfer.")
    before = _snap(refund)
    refund.status, refund.paid_by, refund.paid_at, refund.payout_reference = Refund.Status.PAID, actor, timezone.now(), reference.strip()[:100]
    refund.save()
    log_change(actor=actor, action="update", table_name="refund", record_id=str(refund.id), previous_value=before, new_value=_snap(refund), school_id=refund.school_id)
    return refund
