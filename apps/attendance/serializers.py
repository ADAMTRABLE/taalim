from rest_framework import serializers

from apps.attendance.models import PupilAttendance


class PupilAttendanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = PupilAttendance
        fields = [
            "id", "pupil", "enrollment", "date", "status", "reason_code",
            "marked_by", "is_offline_captured", "synced_at",
        ]
        read_only_fields = fields


class BulkMarkEntrySerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    status = serializers.ChoiceField(choices=PupilAttendance.Status.choices)
    reason_code = serializers.CharField(required=False, allow_blank=True, default="")


class BulkMarkAttendanceSerializer(serializers.Serializer):
    date = serializers.DateField()
    term = serializers.UUIDField()
    stream = serializers.UUIDField(required=False, allow_null=True)
    class_level = serializers.UUIDField(required=False, allow_null=True)
    entries = BulkMarkEntrySerializer(many=True)


class OfflineSyncEntrySerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    date = serializers.DateField()
    status = serializers.ChoiceField(choices=PupilAttendance.Status.choices)
    reason_code = serializers.CharField(required=False, allow_blank=True, default="")
    client_timestamp = serializers.DateTimeField()
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="")


class OfflineSyncAttendanceSerializer(serializers.Serializer):
    term = serializers.UUIDField()
    stream = serializers.UUIDField(required=False, allow_null=True)
    class_level = serializers.UUIDField(required=False, allow_null=True)
    entries = OfflineSyncEntrySerializer(many=True)


class OfflineSyncConflictSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    date = serializers.DateField()
    reason = serializers.CharField()
    server_status = serializers.CharField()
    attempted_status = serializers.CharField()


class OfflineSyncResultSerializer(serializers.Serializer):
    applied = PupilAttendanceSerializer(many=True)
    conflicts = OfflineSyncConflictSerializer(many=True)
