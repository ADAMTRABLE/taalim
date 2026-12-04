"""Receipt PDF. A reversed payment is stamped REVERSED so an old paper receipt can't be passed off as valid."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.branding.services import resolve
from apps.core import pdf
from apps.fees.services import get_outstanding_balance
from apps.payments.models import Payment, PaymentAllocation
from apps.payments.services import unallocated_amount
from apps.pupils.models import Enrollment


def _class_name(pupil) -> str:
    e = Enrollment.objects.filter(pupil=pupil, status=Enrollment.Status.ACTIVE).select_related("class_level", "stream", "stream__class_level").order_by("-created_at").first()
    from apps.parent_portal.selectors import class_label  # same rule the parent app uses: no repeated class name
    return class_label(e)


def receipt_context(payment: Payment) -> dict:
    receipt = getattr(payment, "receipt", None)
    if payment.status not in (Payment.Status.CONFIRMED, Payment.Status.REVERSED) or receipt is None:
        raise ValidationError("This payment has no receipt: it has not been confirmed.")
    pupil = payment.pupil
    reversed_ = payment.status == Payment.Status.REVERSED
    allocations = PaymentAllocation.objects.filter(payment=payment).select_related("invoice_line", "invoice_line__invoice__term", "invoice_line__invoice__term__academic_year").order_by("created_at")
    return {
        "number": receipt.receipt_number,
        "paid_at": timezone.localtime(payment.paid_at or receipt.issued_at),
        "pupil_name": pupil.full_name, "admission_number": pupil.admission_number, "class_name": _class_name(pupil),
        "method": payment.method.replace("_", " ").title(), "reference": payment.provider_reference or "",
        "amount": payment.amount_minor_units,
        "rows": [[a.invoice_line.description, f"{a.invoice_line.invoice.term.academic_year.name} {a.invoice_line.invoice.term.name}", a.amount_minor_units] for a in allocations],
        "kept": 0 if reversed_ else unallocated_amount(payment),
        "reversed": reversed_,
        "owed_now": None if reversed_ else get_outstanding_balance(pupil),
    }


def build_receipt(school, branding, ctx: dict, *, sample: bool = False) -> bytes:
    theme = pdf.Theme(branding.accent_color)
    reversed_ = ctx["reversed"]
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph("OFFICIAL RECEIPT" if not reversed_ else "RECEIPT — REVERSED (NOT VALID)", theme.h1), Spacer(1, 6)]
    story.append(pdf.key_value_grid([
        ("Receipt no.", ctx["number"]), ("Date", ctx["paid_at"].strftime("%d %b %Y, %H:%M")),
        ("Received for", ctx["pupil_name"]), ("Admission no.", ctx["admission_number"]),
        ("Class", ctx["class_name"]), ("Payment method", ctx["method"]),
    ] + ([("Reference", ctx["reference"])] if ctx["reference"] else [])))
    story += [Spacer(1, 6), Paragraph(f"Amount received: <b>{pdf.esc(pdf.ugx(ctx['amount']))}</b>", pdf.style("amt", fontSize=13, leading=17, fontName=pdf.BOLD)), Spacer(1, 8)]
    if ctx["rows"]:
        rows = [[d, t, pdf.ugx(a)] for d, t, a in ctx["rows"]]
        story += [Paragraph("Applied to", theme.h2), Spacer(1, 3), pdf.data_table(["Charge", "Term", "Amount"], rows, [80 * mm, 52 * mm, 42 * mm], right_cols=(2,), theme=theme), Spacer(1, 6)]
    kept = ctx["kept"]
    if kept > 0:
        why = "was not needed for any bill yet" if kept == ctx["amount"] else "was more than the amount owed"
        story.append(Paragraph(f"<b>{pdf.esc(pdf.ugx(kept))}</b> {why}. It is held as credit on this pupil’s account and can be applied to any of their bills.", pdf.BODY))
    if reversed_:
        story.append(Paragraph("This payment was reversed. The money is no longer counted against the pupil’s fees.", pdf.style("rev", textColor=pdf.colors.HexColor("#a33"))))
    elif ctx["owed_now"] is not None:
        story += [Spacer(1, 4), Paragraph(f"Balance owed on the account today ({timezone.localdate():%d %b %Y}): <b>{pdf.esc(pdf.ugx(ctx['owed_now']))}</b>", pdf.SMALL)]
    if branding.receipt_footer_note:
        story += [Spacer(1, 10), Paragraph(pdf.esc(branding.receipt_footer_note), pdf.SMALL)]
    story += [Spacer(1, 26), Paragraph(f"{pdf.esc(branding.receipt_signature_label)}: ______________________________ &nbsp;&nbsp; Signature / stamp: ______________________", pdf.BODY)]
    return pdf.build_pdf(story, title=f"Receipt {ctx['number']}", footer=f"{school.name} · Receipt {ctx['number']}", watermark="SAMPLE" if sample else ("REVERSED" if reversed_ else ""))


def render_receipt(payment: Payment) -> tuple[str, bytes]:
    """Returns (filename, pdf bytes). Pending/failed payments have no receipt."""
    ctx = receipt_context(payment)
    return f"receipt-{ctx['number']}.pdf", build_receipt(payment.school, resolve(payment.school_id), ctx)


def sample_receipt(school) -> bytes:
    ctx = {
        "number": "RCT-000123", "paid_at": timezone.localtime(), "pupil_name": "Sample Pupil", "admission_number": "SAMPLE/001",
        "class_name": "P5 Blue", "method": "Mobile Money", "reference": "", "amount": 650000,
        "rows": [["Tuition", "2026 Term 1", 500000], ["Lunch", "2026 Term 1", 120000]], "kept": 30000, "reversed": False, "owed_now": 0,
    }
    return build_receipt(school, resolve(school.id), ctx, sample=True)
