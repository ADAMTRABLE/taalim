"""
Bursaries and discounts (Step 3): request -> approval -> automatic application.

Rules
  * A request names one pupil, a year (and optionally one term), and either a percent (1-100) or a
    fixed UGX amount per term, for the whole bill or for one fee item.
  * Two live awards (requested or approved) may not cover the same pupil, term and fee item: end or
    reject the first. This stops a pupil being discounted twice by accident.
  * Someone other than the requester approves. A school administrator may approve their own request
    (a one-administrator school would otherwise be stuck); that is recorded as self-approval.
  * Approval applies the award to every covered existing invoice and, from then on, to new invoices.
    The discount is a DISCOUNT line, never more than what the pupil is still charged.
  * Ending an award removes its lines from bills of terms that have not finished; past terms keep
    what was granted.
"""
from __future__ import annotations

import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.fees.models import Bursary, Invoice, InvoiceLine
from apps.fees.services import recompute_invoice_total

CHARGES = (InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC)
REDUCTIONS = (InvoiceLine.LineType.DISCOUNT, InvoiceLine.LineType.WAIVER)
LIVE = (Bursary.Status.REQUESTED, Bursary.Status.APPROVED)


def _snap(b: Bursary) -> dict:
    return {"pupil": str(b.pupil_id), "kind": b.kind, "year": str(b.academic_year_id),
            "term": str(b.term_id) if b.term_id else None, "percent": b.percent,
            "amount": b.amount_minor_units, "fee_item": b.fee_item_name, "status": b.status}


def _overlaps(a: dict, other: Bursary) -> bool:
    same_item = (a["fee_item_name"] or "").lower() == (other.fee_item_name or "").lower() \
        or not a["fee_item_name"] or not other.fee_item_name
    terms = a["term"] is None or other.term_id is None or a["term"].id == other.term_id
    return same_item and terms


@transaction.atomic
def request_bursary(*, actor: UserAccount, pupil, kind, academic_year, term=None, percent=None,
                    amount_minor_units=None, fee_item_name="", reason="", sponsor="") -> Bursary:
    if (percent is None) == (amount_minor_units is None):
        raise ValidationError("Give either a percentage or a fixed amount, not both and not neither.")
    if percent is not None and not 1 <= percent <= 100:
        raise ValidationError("The percentage must be between 1 and 100.")
    if amount_minor_units is not None and amount_minor_units < 1:
        raise ValidationError("The amount must be more than zero.")
    if not reason.strip():
        raise ValidationError("Say why this reduction is being given.")
    if term is not None and term.academic_year_id != academic_year.id:
        raise ValidationError(f"{term.name} is not part of {academic_year.name}.")
    if pupil.status != pupil.Status.ACTIVE:
        raise ValidationError(f"{pupil.full_name} is not an active pupil.")
    probe = {"fee_item_name": fee_item_name.strip(), "term": term}
    for other in Bursary.objects.filter(pupil=pupil, academic_year=academic_year, status__in=LIVE):
        if _overlaps(probe, other):
            raise ValidationError(
                f"{pupil.full_name} already has a {other.get_kind_display().lower()} ({other.get_status_display().lower()}) "
                "covering this. End or reject that one first.")
    b = Bursary.objects.create(
        school_id=actor.school_id, pupil=pupil, kind=kind, academic_year=academic_year, term=term, percent=percent,
        amount_minor_units=amount_minor_units, fee_item_name=fee_item_name.strip(), reason=reason.strip(),
        sponsor=sponsor.strip(), requested_by=actor, created_by=actor)
    log_change(actor=actor, action="create", table_name="bursary", record_id=str(b.id), new_value=_snap(b), school_id=actor.school_id)
    from apps.approvals import services as approvals

    label = f"{b.percent}%" if b.percent is not None else f"UGX {b.amount_minor_units:,}"
    if not approvals.open_for_record(actor=actor, key="fees.bursary", record_id=b.id, summary=f"{b.get_kind_display()}: {label} for {pupil.full_name}"):
        b = decide(actor=actor, bursary=b, approve=True, note="Approval is switched off for this school.", via_engine=True)
    return b


def _discount_for(bursary: Bursary, invoice: Invoice) -> int:
    lines = list(invoice.lines.all())
    charges = [l for l in lines if l.line_type in CHARGES]
    billable = [l for l in charges if not l.is_carry_forward]
    if bursary.fee_item_name:
        key = bursary.fee_item_name.lower()
        eligible = sum(l.amount_minor_units for l in billable if key in l.description.lower())
    else:
        eligible = sum(l.amount_minor_units for l in billable)
    want = (eligible * bursary.percent) // 100 if bursary.percent is not None else min(bursary.amount_minor_units, eligible)
    room = sum(l.amount_minor_units for l in charges) - sum(l.amount_minor_units for l in lines if l.line_type in REDUCTIONS)
    return max(min(want, eligible, room), 0)


def apply_to_invoice(bursary: Bursary, invoice: Invoice) -> bool:
    """Idempotent. Returns True when a discount line was added."""
    from apps.payments.services import recompute_invoice_status, release_excess_allocations
    if invoice.status == Invoice.Status.VOID or invoice.lines.filter(bursary=bursary).exists():
        return False
    amount = _discount_for(bursary, invoice)
    if amount <= 0:
        return False
    InvoiceLine.objects.create(
        school_id=invoice.school_id, invoice=invoice, bursary=bursary, line_type=InvoiceLine.LineType.DISCOUNT,
        amount_minor_units=amount, description=f"{bursary.get_kind_display()}" + (f" ({bursary.fee_item_name})" if bursary.fee_item_name else ""))
    recompute_invoice_total(invoice)
    release_excess_allocations(invoice)
    recompute_invoice_status(invoice)
    return True


def apply_approved_to_invoice(invoice: Invoice) -> int:
    """Used when an invoice is created: every approved award covering it applies."""
    n = 0
    for b in Bursary.objects.filter(pupil=invoice.pupil, academic_year=invoice.term.academic_year,
                                    status=Bursary.Status.APPROVED).filter(Q(term__isnull=True) | Q(term=invoice.term)):
        n += apply_to_invoice(b, invoice)
    return n


@transaction.atomic
def decide(*, actor: UserAccount, bursary: Bursary, approve: bool, note: str = "", via_engine: bool = False) -> Bursary:
    if bursary.status != Bursary.Status.REQUESTED:
        raise ValidationError("This request has already been decided.")
    if not via_engine:
        from apps.approvals import services as approvals

        if approvals.route_decision(actor=actor, key="fees.bursary", record_id=bursary.id, approve=approve, note=note):
            bursary.refresh_from_db()
            return bursary
    if not approve and not note.strip():
        raise ValidationError("Say why the request is being rejected.")
    self_approved = bursary.requested_by_id == actor.id
    if approve and self_approved and not via_engine and actor.role != UserAccount.Role.SCHOOL_ADMIN:
        raise ValidationError("You cannot approve your own request; ask the head teacher or administrator.")
    before = _snap(bursary)
    bursary.status = Bursary.Status.APPROVED if approve else Bursary.Status.REJECTED
    bursary.decided_by, bursary.decided_at, bursary.decision_note = actor, timezone.now(), note.strip()
    bursary.save()
    applied = 0
    if approve:
        for inv in Invoice.objects.filter(pupil=bursary.pupil, term__academic_year=bursary.academic_year).select_related("term"):
            if bursary.term_id and inv.term_id != bursary.term_id:
                continue
            applied += apply_to_invoice(bursary, inv)
    log_change(actor=actor, action="approve" if approve else "reject", table_name="bursary", record_id=str(bursary.id),
               previous_value=before, new_value={**_snap(bursary), "self_approved": self_approved and approve, "applied_to_invoices": applied},
               school_id=actor.school_id)
    return bursary


@transaction.atomic
def revoke(*, actor: UserAccount, bursary: Bursary, note: str, today: datetime.date | None = None) -> Bursary:
    from apps.payments.services import recompute_invoice_status
    if bursary.status != Bursary.Status.APPROVED:
        raise ValidationError("Only an approved award can be ended.")
    if not note.strip():
        raise ValidationError("Say why this award is being ended.")
    today = today or datetime.date.today()
    removed = 0
    for line in bursary.lines.select_related("invoice__term"):
        if line.invoice.term.end_date >= today:  # past terms keep what was granted
            inv = line.invoice
            line.delete()
            recompute_invoice_total(inv)
            recompute_invoice_status(inv)
            removed += 1
    before = _snap(bursary)
    bursary.status, bursary.decision_note = Bursary.Status.REVOKED, (bursary.decision_note + "\nEnded: " + note.strip()).strip()
    bursary.save()
    log_change(actor=actor, action="revoke", table_name="bursary", record_id=str(bursary.id), previous_value=before,
               new_value={**_snap(bursary), "reason": note.strip(), "lines_removed": removed}, school_id=actor.school_id)
    return bursary


def value_granted(bursary: Bursary) -> int:
    return int(bursary.lines.aggregate(t=Sum("amount_minor_units"))["t"] or 0)
