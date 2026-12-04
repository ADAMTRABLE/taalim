from django.contrib import admin

from apps.payments.models import Payment, PaymentAllocation, PaymentReversal, Receipt, ReceiptSequence


class PaymentAllocationInline(admin.TabularInline):
    model = PaymentAllocation
    extra = 0
    readonly_fields = ("invoice_line", "amount_minor_units")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("pupil", "amount_minor_units", "method", "status", "paid_at")
    list_filter = ("method", "status")
    inlines = [PaymentAllocationInline]


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "payment", "issued_at")


@admin.register(PaymentReversal)
class PaymentReversalAdmin(admin.ModelAdmin):
    list_display = ("payment", "amount_minor_units", "reversed_at")


@admin.register(ReceiptSequence)
class ReceiptSequenceAdmin(admin.ModelAdmin):
    list_display = ("school", "last_number")
