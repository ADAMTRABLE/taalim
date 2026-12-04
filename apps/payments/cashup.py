"""
The day's money: what came in by each method, what the drawer should hold, and the count at close.

Expected cash = cash received that day (confirmed payments)
              - cash paid back out that day (approved refunds marked paid, and reversals of payments taken on an EARLIER day).
A payment received and reversed on the same day is already absent from "confirmed", so it is not subtracted twice.
A closed day keeps the figures it was closed with; if a later correction changes what the system now says, the screen says so.
"""
from __future__ import annotations

import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.audit import log_change
from apps.payments.models import CashUp, Payment, PaymentReversal, Refund

M = Payment.Method


def _cashier(p: Payment) -> str:
    s = p.recorded_by
    return f"{s.first_name} {s.last_name}".strip() if s else "Online / not recorded by staff"


def day_summary(date: datetime.date) -> dict:
    pays = list(Payment.objects.filter(status=Payment.Status.CONFIRMED, paid_at__date=date).select_related("pupil", "recorded_by", "receipt").order_by("paid_at"))
    by_method = {m: {"count": 0, "total": 0} for m in M.values}
    by_cashier: dict[str, int] = {}
    rows = []
    for p in pays:
        by_method[p.method]["count"] += 1
        by_method[p.method]["total"] += p.amount_minor_units
        if p.method == M.CASH:
            by_cashier[_cashier(p)] = by_cashier.get(_cashier(p), 0) + p.amount_minor_units
        rows.append({"time": timezone.localtime(p.paid_at).strftime("%H:%M"), "receipt": getattr(getattr(p, "receipt", None), "receipt_number", ""),
                     "pupil": p.pupil.full_name, "admission_number": p.pupil.admission_number, "method": p.method,
                     "amount": p.amount_minor_units, "cashier": _cashier(p)})
    rev = [r for r in PaymentReversal.objects.filter(reversed_at__date=date, payment__method=M.CASH).select_related("payment", "payment__pupil")
           if timezone.localtime(r.payment.paid_at).date() < date]
    cash_reversed = sum(r.amount_minor_units for r in rev)
    refunds = list(Refund.objects.filter(status=Refund.Status.PAID, paid_at__date=date).select_related("pupil"))
    cash_refunded = sum(r.amount_minor_units for r in refunds if r.method == M.CASH)
    expected = by_method[M.CASH]["total"] - cash_reversed - cash_refunded
    closed = CashUp.objects.filter(date=date).select_related("closed_by", "reopened_by").first()
    return {
        "date": date.isoformat(), "by_method": by_method, "cash_by_cashier": by_cashier, "rows": rows, "payment_count": len(pays),
        "cash_reversed_out": cash_reversed, "cash_refunded_out": cash_refunded,
        "refunds": [{"pupil": r.pupil.full_name, "amount": r.amount_minor_units, "method": r.method, "reference": r.payout_reference} for r in refunds],
        "expected_cash": expected,
        "total_received": sum(v["total"] for v in by_method.values()),
        "closed": None if not closed else {
            "id": str(closed.id), "is_closed": closed.is_closed, "counted_cash": closed.counted_cash_minor_units, "expected_cash": closed.expected_cash_minor_units,
            "variance": closed.variance_minor_units, "note": closed.note, "closed_by": getattr(closed.closed_by, "username_or_phone", ""),
            "closed_at": timezone.localtime(closed.closed_at).isoformat(), "reopen_reason": closed.reopen_reason,
            "changed_since_close": closed.is_closed and closed.expected_cash_minor_units != expected,
        },
    }


@transaction.atomic
def close_day(*, actor, date: datetime.date, counted_cash: int, note: str = "") -> CashUp:
    if date > timezone.localdate():
        raise ValidationError("You cannot close a day that has not happened yet.")
    if counted_cash < 0:
        raise ValidationError("The counted cash cannot be negative.")
    existing = CashUp.objects.select_for_update().filter(date=date).first()
    if existing and existing.is_closed:
        raise ValidationError("This day is already closed. Ask an approver to reopen it if a correction is needed.")
    s = day_summary(date)
    variance = counted_cash - s["expected_cash"]
    if variance != 0 and not note.strip():
        raise ValidationError(f"The count is UGX {abs(variance):,} {'over' if variance > 0 else 'short'}. Write a note explaining the difference.")
    vals = dict(expected_cash_minor_units=s["expected_cash"], counted_cash_minor_units=counted_cash, variance_minor_units=variance,
                mobile_money_minor_units=s["by_method"][M.MOBILE_MONEY]["total"], bank_minor_units=s["by_method"][M.BANK]["total"],
                payment_count=s["payment_count"], note=note.strip()[:300], closed_by=actor, is_closed=True)
    if existing:
        for k, v in vals.items():
            setattr(existing, k, v)
        existing.save()
        cu = existing
    else:
        cu = CashUp.objects.create(school_id=actor.school_id, date=date, created_by=actor, **vals)
    log_change(actor=actor, action="create", table_name="cash_up", record_id=str(cu.id),
               new_value={"date": date.isoformat(), "expected": s["expected_cash"], "counted": counted_cash, "variance": variance}, school_id=actor.school_id)
    return cu


@transaction.atomic
def reopen_day(*, actor, date: datetime.date, reason: str) -> CashUp:
    cu = CashUp.objects.select_for_update().filter(date=date, is_closed=True).first()
    if not cu:
        raise ValidationError("That day is not closed.")
    if not reason.strip():
        raise ValidationError("Say why the day is being reopened.")
    cu.is_closed, cu.reopened_by, cu.reopened_at, cu.reopen_reason = False, actor, timezone.now(), reason.strip()[:300]
    cu.save()
    log_change(actor=actor, action="update", table_name="cash_up", record_id=str(cu.id), new_value={"reopened": reason}, school_id=actor.school_id)
    return cu


def history(limit: int = 31) -> list[dict]:
    return [{"date": c.date.isoformat(), "expected_cash": c.expected_cash_minor_units, "counted_cash": c.counted_cash_minor_units, "variance": c.variance_minor_units,
             "is_closed": c.is_closed, "closed_by": getattr(c.closed_by, "username_or_phone", ""), "note": c.note}
            for c in CashUp.objects.select_related("closed_by")[:limit]]
