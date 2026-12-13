"""
Fee structure -> invoice generation, and waiver application. Both are
multi-model writes (Part 6, Assumption 17): generating invoices for a
whole class touches Invoice + InvoiceLine for every enrolled pupil in
one call, and a waiver touches DiscountWaiver + InvoiceLine +
recomputes the Invoice total together.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.fees.models import DiscountWaiver, FeeStructure, Invoice, InvoiceLine
from apps.pupils.models import Enrollment, Pupil


def recompute_invoice_total(invoice: Invoice) -> Invoice:
    """
    The one place `Invoice.total_amount_minor_units` is computed —
    STRUCTURE/AD_HOC lines add, DISCOUNT/WAIVER lines subtract, floor
    at zero. Called after every operation that changes an invoice's
    lines; never computed inline elsewhere; also updates `status`
    based on how much has actually been allocated against it (Part 11).
    """
    lines = invoice.lines.all()
    charges = sum(l.amount_minor_units for l in lines if l.line_type in (InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC))
    reductions = sum(l.amount_minor_units for l in lines if l.line_type in (InvoiceLine.LineType.DISCOUNT, InvoiceLine.LineType.WAIVER))
    total = max(charges - reductions, 0)

    invoice.total_amount_minor_units = total
    invoice.save(update_fields=["total_amount_minor_units", "updated_at"])
    return invoice


@transaction.atomic
def generate_invoices_for_term(*, fee_structure: FeeStructure, actor: UserAccount) -> list[Invoice]:
    """
    Creates one Invoice + its InvoiceLines per pupil actively enrolled
    in the fee structure's scope (school-wide if class_level is null,
    otherwise that class only), for the fee structure's term. Skips
    pupils who already have an invoice for that term — this can be
    re-run safely (e.g. after adding a new intake) without duplicating
    existing invoices.
    """
    if fee_structure.status != FeeStructure.Status.PUBLISHED:
        raise ValidationError("Cannot generate invoices from a draft fee structure — publish it first.")
    if fee_structure.term.status == "closed" and actor.role not in (UserAccount.Role.BURSAR, UserAccount.Role.SCHOOL_ADMIN):
        raise ValidationError(f"{fee_structure.term.name} is closed. Only the bursar can add invoices to a closed term.")

    enrollment_filter = {"academic_year": fee_structure.academic_year, "status": Enrollment.Status.ACTIVE}
    if fee_structure.class_level_id:
        enrollment_filter["class_level"] = fee_structure.class_level

    pupils = Pupil.objects.filter(enrollments__in=Enrollment.objects.filter(**enrollment_filter)).distinct()
    # A pupil admitted after a term ended never owes for it: new admissions start with the current term's bill.
    pupils = pupils.filter(Q(admission_date__isnull=True) | Q(admission_date__lte=fee_structure.term.end_date))
    fee_items = list(fee_structure.items.all())

    invoices = []
    for pupil in pupils:
        if Invoice.objects.filter(pupil=pupil, term=fee_structure.term).exists():
            continue

        invoice = Invoice.objects.create(
            school_id=pupil.school_id,
            pupil=pupil,
            term=fee_structure.term,
            generated_from_fee_structure=fee_structure,
            created_by=actor,
        )
        for fee_item in fee_items:
            InvoiceLine.objects.create(
                school_id=pupil.school_id,
                invoice=invoice,
                fee_item=fee_item,
                description=fee_item.name,
                amount_minor_units=fee_item.amount_minor_units,
                line_type=InvoiceLine.LineType.STRUCTURE,
            )
        recompute_invoice_total(invoice)
        from apps.fees.bursaries import apply_approved_to_invoice  # approved awards apply to new bills too
        apply_approved_to_invoice(invoice)
        invoices.append(invoice)

    log_change(
        actor=actor, action="create", table_name="invoice", record_id=str(fee_structure.id),
        new_value={"generated_count": len(invoices), "fee_structure": fee_structure.name},
        school_id=fee_structure.school_id,
    )

    return invoices


@transaction.atomic
def apply_waiver(
    *,
    pupil: Pupil,
    actor: UserAccount,
    waiver_type: str,
    invoice: Invoice | None = None,
    amount_minor_units: int | None = None,
    percent: int | None = None,
    approved_by=None,
    reason: str = "",
) -> DiscountWaiver:
    if amount_minor_units is None and percent is None:
        raise ValidationError("A waiver needs either amount_minor_units or percent.")
    if percent is not None and not 1 <= percent <= 100:
        raise ValidationError("The percentage must be between 1 and 100.")
    if amount_minor_units is not None and amount_minor_units < 1:
        raise ValidationError("The amount must be more than zero.")

    waiver = DiscountWaiver.objects.create(
        school_id=pupil.school_id, pupil=pupil, invoice=invoice, waiver_type=waiver_type,
        amount_minor_units=amount_minor_units, percent=percent, approved_by=approved_by,
        reason=reason, created_by=actor,
    )

    if invoice is not None:
        if percent is not None:
            charges = sum(
                l.amount_minor_units for l in invoice.lines.all()
                if l.line_type in (InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC)
            )
            discount_amount = (charges * percent) // 100
        else:
            discount_amount = amount_minor_units
        # Never reduce a bill by more than it still charges.
        room = sum(l.amount_minor_units for l in invoice.lines.all() if l.line_type in (InvoiceLine.LineType.STRUCTURE, InvoiceLine.LineType.AD_HOC)) \
            - sum(l.amount_minor_units for l in invoice.lines.all() if l.line_type in (InvoiceLine.LineType.DISCOUNT, InvoiceLine.LineType.WAIVER))
        if discount_amount > room:
            raise ValidationError(f"This reduction ({discount_amount:,}) is more than the bill still charges ({max(room, 0):,}).")

        InvoiceLine.objects.create(
            school_id=pupil.school_id, invoice=invoice, description=f"{waiver.get_waiver_type_display()}",
            amount_minor_units=discount_amount, line_type=InvoiceLine.LineType.WAIVER,
        )
        recompute_invoice_total(invoice)
        from apps.payments.services import recompute_invoice_status, release_excess_allocations
        release_excess_allocations(invoice)
        recompute_invoice_status(invoice)

    log_change(
        actor=actor, action="create", table_name="discount_waiver", record_id=str(waiver.id),
        new_value={"waiver_type": waiver_type, "amount_minor_units": amount_minor_units, "percent": percent},
        school_id=pupil.school_id,
    )

    return waiver


def get_outstanding_balance(pupil: Pupil) -> int:
    """
    Selector (Part 6): read-side aggregate, kept separate from the
    write-side services above. Must exclude allocations from
    non-CONFIRMED payments (reversed, pending, failed) — the same
    filter `recompute_invoice_status` applies — or a reversed payment
    would still count as having settled a charge.
    """
    from apps.payments.models import Payment, PaymentAllocation

    total_invoiced = Invoice.objects.filter(pupil=pupil).exclude(status=Invoice.Status.VOID).values_list(
        "total_amount_minor_units", flat=True
    )
    total_allocated = PaymentAllocation.objects.filter(
        invoice_line__invoice__pupil=pupil, payment__status=Payment.Status.CONFIRMED
    ).exclude(invoice_line__invoice__status=Invoice.Status.VOID).values_list("amount_minor_units", flat=True)

    return sum(total_invoiced) - sum(total_allocated)
