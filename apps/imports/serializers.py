from rest_framework import serializers

from apps.imports.models import ImportBatch, ImportRow


class ImportRowSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportRow
        fields = ["id", "row_number", "raw_data", "normalized_data", "status", "errors"]
        read_only_fields = fields


class ImportBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportBatch
        fields = ["id", "entity_type", "status", "original_filename", "summary", "committed_at"]
        read_only_fields = fields


class ImportBatchDetailSerializer(ImportBatchSerializer):
    rows = ImportRowSerializer(many=True, read_only=True)

    class Meta(ImportBatchSerializer.Meta):
        fields = ImportBatchSerializer.Meta.fields + ["rows"]


class UploadImportSerializer(serializers.Serializer):
    entity_type = serializers.ChoiceField(choices=ImportBatch.EntityType.choices)
    csv_content = serializers.CharField(trim_whitespace=False)
    original_filename = serializers.CharField(required=False, allow_blank=True, default="")
    academic_year = serializers.UUIDField(required=False, allow_null=True, help_text="Streams are checked against this year (pupils import). Defaults to the current year.")


class CommitImportSerializer(serializers.Serializer):
    academic_year = serializers.UUIDField(required=False, allow_null=True)
    term = serializers.UUIDField(required=False, allow_null=True)
