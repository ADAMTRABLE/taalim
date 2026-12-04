from django.contrib import admin

from apps.fees.models import DiscountWaiver, FeeItem, FeeStructure, Invoice, InvoiceLine


class FeeItemInline(admin.TabularInline):
    model = FeeItem
    extra = 0


@admin.register(FeeStructure)
class FeeStructureAdmin(admin.ModelAdmin):
    list_display = ("name", "term", "class_level", "status")
    list_filter = ("status",)
    inlines = [FeeItemInline]


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    readonly_fields = ("fee_item", "description", "amount_minor_units", "line_type")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("pupil", "term", "total_amount_minor_units", "status")
    list_filter = ("status",)
    inlines = [InvoiceLineInline]


@admin.register(DiscountWaiver)
class DiscountWaiverAdmin(admin.ModelAdmin):
    list_display = ("pupil", "waiver_type", "amount_minor_units", "percent")
    list_filter = ("waiver_type",)
