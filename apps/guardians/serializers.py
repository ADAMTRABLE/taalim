from rest_framework import serializers

from apps.guardians.models import Guardian, PupilGuardian


class GuardianSerializer(serializers.ModelSerializer):
    has_portal_account = serializers.SerializerMethodField()

    class Meta:
        model = Guardian
        fields = ["id", "first_name", "last_name", "phone", "email", "national_id", "has_portal_account"]
        read_only_fields = ["id", "has_portal_account"]

    def get_has_portal_account(self, obj) -> bool:
        return obj.user_account_id is not None


class PupilGuardianSerializer(serializers.ModelSerializer):
    class Meta:
        model = PupilGuardian
        fields = [
            "id", "pupil", "guardian", "relationship_type",
            "is_primary_contact", "permission_level", "priority_order",
        ]
        read_only_fields = ["id"]


class LinkGuardianSerializer(serializers.Serializer):
    # `guardian` intentionally NOT included here — it comes from the
    # URL (/guardians/{pk}/link-to-pupil/), not the request body.
    # `pupil` DOES belong in the body (there's no other way to supply
    # it) — previously read via raw request.data, which meant it was
    # invisible to serializer validation and to the generated OpenAPI
    # schema. Declared explicitly now for both.
    pupil = serializers.UUIDField()
    relationship_type = serializers.ChoiceField(choices=PupilGuardian.RelationshipType.choices)
    is_primary_contact = serializers.BooleanField(required=False, default=False)
    permission_level = serializers.ChoiceField(
        choices=PupilGuardian.PermissionLevel.choices, required=False, default=PupilGuardian.PermissionLevel.FULL
    )
    priority_order = serializers.IntegerField(required=False, default=1)


class ParentRequestSerializer(serializers.ModelSerializer):
    guardian_name = serializers.SerializerMethodField()
    guardian_phone = serializers.CharField(source="guardian.phone", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    children = serializers.SerializerMethodField()

    class Meta:
        from apps.guardians.models import ParentRequest
        model = ParentRequest
        fields = ["id", "guardian", "guardian_name", "guardian_phone", "kind", "kind_label", "status", "status_label", "new_phone",
                  "handled_at", "handled_note", "created_at", "children"]
        read_only_fields = fields

    def get_guardian_name(self, obj) -> str:
        return f"{obj.guardian.first_name} {obj.guardian.last_name}"

    def get_children(self, obj) -> str:
        return ", ".join(pg.pupil.full_name for pg in obj.guardian.pupil_guardians.select_related("pupil")[:4])


class ResolveRequestSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    note = serializers.CharField(required=False, allow_blank=True, default="")


class TemporaryPasswordSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(allow_blank=True, required=False)
    status = serializers.CharField()
