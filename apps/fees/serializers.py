from rest_framework import serializers

from apps.fees.models import Bursary, DiscountWaiver, FeeItem, FeeStructure, Invoice, InvoiceLine


class FeeItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeItem
        fields = ["id", "name", "amount_minor_units", "is_mandatory"]
        read_only_fields = ["id"]


class FeeStructureSerializer(serializers.ModelSerializer):
    items = FeeItemSerializer(many=True, read_only=True)

    class Meta:
        model = FeeStructure
        fields = ["id", "academic_year", "term", "class_level", "name", "category", "status", "items"]
        read_only_fields = ["id", "status"]


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ["id", "fee_item", "description", "amount_minor_units", "line_type"]
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    paid_minor_units = serializers.SerializerMethodField()
    balance_minor_units = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "pupil", "term", "total_amount_minor_units", "paid_minor_units", "balance_minor_units",
            "status", "generated_from_fee_structure", "lines",
        ]
        read_only_fields = fields


    def get_paid_minor_units(self, invoice) -> int:
        # CONFIRMED payments only — same rule as get_outstanding_balance.
        from django.db.models import Sum

        from apps.payments.models import Payment, PaymentAllocation

        total = PaymentAllocation.objects.filter(
            invoice_line__invoice=invoice, payment__status=Payment.Status.CONFIRMED
        ).aggregate(t=Sum("amount_minor_units"))["t"]
        return int(total or 0)

    def get_balance_minor_units(self, invoice) -> int:
        if invoice.status == Invoice.Status.VOID:
            return 0
        return invoice.total_amount_minor_units - self.get_paid_minor_units(invoice)


class DiscountWaiverSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiscountWaiver
        fields = ["id", "pupil", "invoice", "waiver_type", "amount_minor_units", "percent", "reason"]
        read_only_fields = ["id"]


class GenerateInvoicesSerializer(serializers.Serializer):
    pass  # fee_structure comes from the URL — nothing else needed


class BalanceSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    outstanding_minor_units = serializers.IntegerField()
    credit_minor_units = serializers.IntegerField(help_text="Money paid beyond what was owed, not yet applied to any bill.")


class BursarySerializer(serializers.ModelSerializer):
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    admission_number = serializers.CharField(source="pupil.admission_number", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    academic_year_name = serializers.CharField(source="academic_year.name", read_only=True)
    term_name = serializers.CharField(source="term.name", read_only=True, default=None)
    requested_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    value_granted_minor_units = serializers.SerializerMethodField()

    class Meta:
        model = Bursary
        fields = ["id", "pupil", "pupil_name", "admission_number", "kind", "kind_label", "academic_year", "academic_year_name",
                  "term", "term_name", "percent", "amount_minor_units", "fee_item_name", "reason", "sponsor", "status",
                  "status_label", "requested_by_name", "decided_by_name", "decided_at", "decision_note",
                  "value_granted_minor_units", "created_at"]
        read_only_fields = ["id", "status", "decided_at", "decision_note", "created_at"]

    def get_requested_by_name(self, b) -> str:
        return b.requested_by.username_or_phone if b.requested_by_id else ""

    def get_decided_by_name(self, b) -> str:
        return b.decided_by.username_or_phone if b.decided_by_id else ""

    def get_value_granted_minor_units(self, b) -> int:
        from apps.fees.bursaries import value_granted
        return value_granted(b)


class BursaryDecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(required=False, allow_blank=True, default="")


class BursaryEndSerializer(serializers.Serializer):
    note = serializers.CharField()
