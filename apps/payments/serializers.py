from rest_framework import serializers

from apps.payments.models import Payment, PaymentAllocation, PaymentReversal, Receipt


class PaymentAllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentAllocation
        fields = ["id", "invoice_line", "amount_minor_units"]
        read_only_fields = fields


class ReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Receipt
        fields = ["id", "receipt_number", "pdf_url", "issued_at"]
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    allocations = PaymentAllocationSerializer(many=True, read_only=True)
    receipt = ReceiptSerializer(read_only=True)
    unallocated_minor_units = serializers.SerializerMethodField(
        help_text="Part of this payment not spent on any charge yet: it is the pupil's credit.")

    def get_unallocated_minor_units(self, obj) -> int:
        from apps.payments.services import unallocated_amount
        return unallocated_amount(obj) if obj.status == Payment.Status.CONFIRMED else 0

    class Meta:
        model = Payment
        fields = [
            "id", "pupil", "amount_minor_units", "method", "provider", "provider_reference",
            "status", "paid_at", "allocations", "receipt", "unallocated_minor_units",
        ]
        read_only_fields = fields


class RecordPaymentSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    amount_minor_units = serializers.IntegerField(min_value=1)
    method = serializers.ChoiceField(choices=[Payment.Method.CASH, Payment.Method.BANK])
    target_line_ids = serializers.ListField(child=serializers.UUIDField(), required=False, allow_null=True)
    client_reference = serializers.CharField(max_length=64, required=False, allow_blank=True, default="", help_text="A unique value per form submission. Sending the same one again returns the original payment instead of recording a second.")


class InitiateMobileMoneyPaymentSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    amount_minor_units = serializers.IntegerField(min_value=1)


class ReversePaymentSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class PaymentReversalSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentReversal
        fields = ["id", "payment", "amount_minor_units", "reason", "reversed_at"]
        read_only_fields = fields


class ApplyCreditSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    target_line_ids = serializers.ListField(child=serializers.UUIDField(), required=False, allow_null=True)
    amount_minor_units = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class ApplyCreditResultSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    applied_minor_units = serializers.IntegerField()
    credit_minor_units = serializers.IntegerField(help_text="Credit still left after this.")
    outstanding_minor_units = serializers.IntegerField()
