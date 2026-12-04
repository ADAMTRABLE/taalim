from rest_framework import serializers


class BrandingSerializer(serializers.Serializer):
    accent_color = serializers.CharField(max_length=7)
    receipt_footer_note = serializers.CharField(max_length=300, allow_blank=True)
    report_footer_note = serializers.CharField(max_length=300, allow_blank=True)
    receipt_signature_label = serializers.CharField(max_length=60)
    report_left_label = serializers.CharField(max_length=60)
    report_right_label = serializers.CharField(max_length=60)
    has_logo = serializers.BooleanField(read_only=True)
    has_letterhead = serializers.BooleanField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)


class BrandingUpdateSerializer(serializers.Serializer):
    accent_color = serializers.CharField(max_length=7, required=False)
    receipt_footer_note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    report_footer_note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    receipt_signature_label = serializers.CharField(max_length=60, required=False)
    report_left_label = serializers.CharField(max_length=60, required=False)
    report_right_label = serializers.CharField(max_length=60, required=False)


class ImageUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
