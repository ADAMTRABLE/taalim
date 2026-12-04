import datetime

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.welfare.models import DisciplineRecord, MedicalRecord


class DisciplineRecordSerializer(serializers.ModelSerializer):
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    pupil_admission_number = serializers.CharField(source="pupil.admission_number", read_only=True)

    class Meta:
        model = DisciplineRecord
        fields = [
            "id", "pupil", "pupil_name", "pupil_admission_number", "incident_date", "description", "action_taken",
        ]
        read_only_fields = fields


class RecordIncidentSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    incident_date = serializers.DateField()
    description = serializers.CharField(max_length=5000)
    action_taken = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")

    def validate_incident_date(self, value):
        if value > datetime.date.today():
            raise serializers.ValidationError("The incident date cannot be in the future.")
        return value


class AccessGrantSerializer(serializers.Serializer):
    staff = serializers.UUIDField()
    staff_name = serializers.CharField()


class MedicalRecordSerializer(serializers.ModelSerializer):
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    pupil_admission_number = serializers.CharField(source="pupil.admission_number", read_only=True)
    can_manage = serializers.SerializerMethodField()
    access_grants = serializers.SerializerMethodField()

    class Meta:
        model = MedicalRecord
        fields = [
            "id", "pupil", "pupil_name", "pupil_admission_number", "condition_notes", "allergies",
            "emergency_contact_name", "emergency_contact_phone", "can_manage", "access_grants",
        ]
        read_only_fields = fields

    def _can_manage(self, obj) -> bool:
        from apps.welfare.permissions import can_manage_medical_record

        request = self.context.get("request")
        return bool(request and can_manage_medical_record(request.user, obj.pupil))

    @extend_schema_field(serializers.BooleanField())
    def get_can_manage(self, obj) -> bool:
        return self._can_manage(obj)

    @extend_schema_field(AccessGrantSerializer(many=True))
    def get_access_grants(self, obj):
        """Who has been explicitly added to this record. Only people who can manage it are told."""
        if not self._can_manage(obj):
            return []
        return [
            {"staff": g.staff_id, "staff_name": g.staff.full_name}
            for g in obj.access_grants.select_related("staff").order_by("created_at")
        ]


class UpsertMedicalSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    condition_notes = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")
    allergies = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    emergency_contact_name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    emergency_contact_phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if not any(str(attrs.get(k, "")).strip() for k in ("condition_notes", "allergies", "emergency_contact_name", "emergency_contact_phone")):
            raise serializers.ValidationError("Enter at least one detail before saving.")
        return attrs


class GrantMedicalAccessSerializer(serializers.Serializer):
    staff = serializers.UUIDField()
