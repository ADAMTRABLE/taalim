"""
Moving what a pupil still owes from finished terms onto the current term's bill, and entering opening balances
from a previous system.

Carrying forward is bookkeeping, not forgiveness: the old invoice gets a carry-forward waiver for exactly what
is unpaid (so it shows as settled), and the new invoice gets an "Arrears brought forward" charge for the same
amount. The pupil's total owed does not change. Both lines are flagged `is_carry_forward`, so they never earn
a discount and can be left out of "fees billed" reports. Running it twice does nothing the second time.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.academics_structure.models import Term
from apps.core.audit import log_change
from apps.fees.models import Invoice, InvoiceLine
from apps.payments.models import Payment, PaymentAllocation
from apps.payments.services import recompute_invoice_status

L = InvoiceLine.LineType


def invoice_balance(inv: Invoice) -> int:
    paid = PaymentAllocation.objects.filter(invoice_line__invoice=inv, payment__status=Payment.Status.CONFIRMED).aggregate(t=Sum("amount_minor_units"))["t"] or 0
    return inv.total_amount_minor_units - paid


def _earlier_open_invoices(pupil_id, to_term: Term):
    return (Invoice.objects.filter(pupil_id=pupil_id, term__start_date__lt=to_term.start_date).exclude(status=Invoice.Status.VOID)
            .select_related("term").order_by("term__start_date"))


def preview(to_term: Term) -> list[dict]:
    """Pupils with an invoice for `to_term` who still owe money from earlier terms."""
    out = []
    for target in Invoice.objects.filter(term=to_term).exclude(status=Invoice.Status.VOID).select_related("pupil"):
        parts = [(i, invoice_balance(i)) for i in _earlier_open_invoices(target.pupil_id, to_term)]
        parts = [(i, b) for i, b in parts if b > 0]
        if parts:
            out.append({"pupil_id": str(target.pupil_id), "pupil": target.pupil.full_name, "admission_number": target.pupil.admission_number,
                        "amount": sum(b for _, b in parts), "from_terms": ", ".join(f"{i.term.name}" for i, _ in parts)})
    return sorted(out, key=lambda r: -r["amount"])


@transaction.atomic
def apply(*, actor, to_term: Term) -> dict:
    moved, pupils = 0, 0
    for target in Invoice.objects.select_for_update().filter(term=to_term).exclude(status=Invoice.Status.VOID).select_related("pupil"):
        parts = [(i, invoice_balance(i)) for i in _earlier_open_invoices(target.pupil_id, to_term)]
        parts = [(i, b) for i, b in parts if b > 0]
        if not parts:
            continue
        from apps.fees.services import recompute_invoice_total
        for old, bal in parts:
            InvoiceLine.objects.create(school_id=old.school_id, invoice=old, line_type=L.WAIVER, amount_minor_units=bal, is_carry_forward=True,
                                       description=f"Carried forward to {to_term.name}", created_by=actor)
            recompute_invoice_total(old); recompute_invoice_status(old)
            InvoiceLine.objects.create(school_id=target.school_id, invoice=target, line_type=L.AD_HOC, amount_minor_units=bal, is_carry_forward=True,
                                       description=f"Arrears brought forward from {old.term.name}", created_by=actor)
            moved += bal
        recompute_invoice_total(target); recompute_invoice_status(target)
        pupils += 1
        log_change(actor=actor, action="update", table_name="invoice", record_id=str(target.id), new_value={"arrears_brought_forward": sum(b for _, b in parts)}, school_id=target.school_id)
    return {"pupils": pupils, "amount": moved}


@transaction.atomic
def opening_balance(*, actor, pupil, term: Term, amount: int, note: str = "") -> InvoiceLine:
    """A balance owed from before the system was used, added to the pupil's invoice for `term`."""
    if amount <= 0:
        raise ValidationError("The opening balance must be more than zero.")
    inv = Invoice.objects.filter(pupil=pupil, term=term).exclude(status=Invoice.Status.VOID).first()
    if inv is None:
        raise ValidationError("This pupil has no invoice for that term yet. Generate the term's invoices first.")
    if inv.lines.filter(is_carry_forward=True, description__startswith="Opening balance").exists():
        raise ValidationError("An opening balance has already been entered for this pupil. Correct it with a waiver instead of adding another.")
    from apps.fees.services import recompute_invoice_total
    line = InvoiceLine.objects.create(school_id=inv.school_id, invoice=inv, line_type=L.AD_HOC, amount_minor_units=amount, is_carry_forward=True,
                                      description="Opening balance" + (f" ({note.strip()[:120]})" if note.strip() else " (previous system)"), created_by=actor)
    recompute_invoice_total(inv); recompute_invoice_status(inv)
    log_change(actor=actor, action="create", table_name="invoice_line", record_id=str(line.id), new_value={"opening_balance": amount, "pupil": str(pupil.id)}, school_id=inv.school_id)
    return line
