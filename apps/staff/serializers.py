from rest_framework import serializers

from apps.accounts.models import UserAccount
from apps.staff.models import Staff, TeacherAssignment


class StaffSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="user_account.role", read_only=True)
    username_or_phone = serializers.CharField(source="user_account.username_or_phone", read_only=True)

    class Meta:
        model = Staff
        fields = [
            "id",
            "staff_number",
            "first_name",
            "last_name",
            "phone",
            "email",
            "job_title",
            "employment_status",
            "hire_date",
            "role",
            "username_or_phone",
            "gender",
            "date_of_birth",
            "address",
            "qualification",
            "qualification_details",
            "specialisation",
            "teacher_registration_number",
            "national_id",
            "emergency_contact_name",
            "emergency_contact_phone",
            "emergency_contact_relationship",
        ]
        read_only_fields = ["id"]

    def validate_staff_number(self, value):
        qs = Staff.objects.filter(staff_number=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Another staff member already has this staff number.")
        return value

    SENSITIVE = ("national_id", "emergency_contact_name", "emergency_contact_phone", "emergency_contact_relationship")
    PRIVILEGED_ROLES = ("school_admin", "head_teacher", "deputy_head_teacher")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = getattr(self.context.get("request"), "user", None)
        allowed = bool(user) and (
            getattr(user, "role", None) in self.PRIVILEGED_ROLES or instance.user_account_id == getattr(user, "id", None)
        )
        if not allowed:
            for f in self.SENSITIVE:
                data.pop(f, None)
        return data


class CreateStaffSerializer(serializers.Serializer):
    """
    Write-only input shape for the create_staff_member service —
    deliberately separate from StaffSerializer since account
    provisioning fields (username_or_phone, password, role) aren't
    part of the Staff model itself.
    """

    username_or_phone = serializers.CharField(max_length=32)
    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(choices=UserAccount.Role.choices)
    staff_number = serializers.CharField(max_length=32)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    job_title = serializers.CharField(max_length=100, required=False, allow_blank=True)
    hire_date = serializers.DateField(required=False, allow_null=True)
    gender = serializers.ChoiceField(choices=Staff.Gender.choices, required=False, allow_blank=True)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    qualification = serializers.ChoiceField(choices=Staff.Qualification.choices, required=False, allow_blank=True)
    qualification_details = serializers.CharField(max_length=255, required=False, allow_blank=True)
    specialisation = serializers.CharField(max_length=255, required=False, allow_blank=True)
    teacher_registration_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    national_id = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency_contact_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    emergency_contact_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency_contact_relationship = serializers.CharField(max_length=64, required=False, allow_blank=True)

    def validate_role(self, value):
        if value == UserAccount.Role.PLATFORM_SUPER_ADMIN:
            raise serializers.ValidationError("Cannot create a platform admin as a school staff member.")
        return value


class SelfStaffSerializer(serializers.ModelSerializer):
    """What a staff member may change about themselves."""

    class Meta:
        model = Staff
        fields = ["phone", "email", "address", "emergency_contact_name", "emergency_contact_phone",
                  "emergency_contact_relationship"]


class TeacherAssignmentSerializer(serializers.ModelSerializer):
    staff_name = serializers.CharField(source="staff.full_name", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    class_label = serializers.SerializerMethodField()

    class Meta:
        model = TeacherAssignment
        fields = ["id", "staff", "subject", "class_level", "stream", "term", "is_class_teacher",
                  "staff_name", "subject_name", "class_label"]
        read_only_fields = ["id"]

    def get_class_label(self, obj) -> str:
        return obj.stream.display_name if obj.stream_id else obj.class_level.name


class CopyAssignmentsSerializer(serializers.Serializer):
    from_term = serializers.UUIDField()
    to_term = serializers.UUIDField()
