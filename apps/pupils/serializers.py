from rest_framework import serializers

from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer


class PupilSerializer(serializers.ModelSerializer):
    class Meta:
        model = Pupil
        fields = [
            "id", "admission_number", "first_name", "last_name", "other_names",
            "date_of_birth", "sex", "photo_url", "status", "admission_date",
        ]
        read_only_fields = ["id", "status"]

    def update(self, instance, validated_data):
        # admission_number is immutable once assigned (Stage 1 §8) —
        # enforced here rather than at the DB, since Postgres has no
        # first-class "write-once" column constraint.
        validated_data.pop("admission_number", None)
        return super().update(instance, validated_data)


class EnrollmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enrollment
        fields = [
            "id", "pupil", "academic_year", "class_level", "stream",
            "enrollment_type", "start_date", "end_date", "status",
        ]
        read_only_fields = ["id", "status", "enrollment_type", "end_date"]


class AdmissionApplicationSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    class_name = serializers.CharField(source="desired_class_level.name", read_only=True, default="")
    year_name = serializers.CharField(source="desired_academic_year.name", read_only=True, default="")
    waiting_position = serializers.SerializerMethodField()
    confirm_duplicate = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = AdmissionApplication
        fields = [
            "id", "reference", "prospective_pupil_name", "first_name", "last_name", "other_names", "date_of_birth", "sex",
            "previous_school", "previous_class", "guardian_name", "guardian_relationship", "guardian_contact", "guardian_email",
            "address", "desired_class_level", "desired_academic_year", "applied_on", "status", "status_label", "class_name",
            "year_name", "waiting_position", "decision_date", "decision_reason", "resulting_pupil", "notes", "confirm_duplicate",
        ]
        read_only_fields = ["id", "reference", "prospective_pupil_name", "status", "decision_date", "decision_reason", "resulting_pupil"]

    def get_waiting_position(self, obj) -> int | None:
        from apps.pupils.admissions import waiting_list
        return waiting_list(obj)


class MoveApplicationSerializer(serializers.Serializer):
    to = serializers.ChoiceField(choices=AdmissionApplication.Status.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class AdmitFromApplicationSerializer(serializers.Serializer):
    admission_number = serializers.CharField(max_length=32)
    academic_year = serializers.UUIDField()
    class_level = serializers.UUIDField(required=False, allow_null=True)
    stream = serializers.UUIDField(required=False, allow_null=True)
    admission_date = serializers.DateField(required=False, allow_null=True)
    confirm_duplicate = serializers.BooleanField(required=False, default=False)


class DuplicateCheckSerializer(serializers.Serializer):
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    other_names = serializers.CharField(required=False, allow_blank=True, default="")
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    guardian_contact = serializers.CharField(required=False, allow_blank=True, default="")


class AdmitPupilSerializer(serializers.Serializer):
    """Write-only input for the admit_pupil service — see PupilSerializer for the read shape."""

    admission_number = serializers.CharField(max_length=32)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    other_names = serializers.CharField(max_length=200, required=False, allow_blank=True)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    sex = serializers.ChoiceField(choices=Pupil.Sex.choices, required=False, allow_blank=True)
    admission_date = serializers.DateField(required=False, allow_null=True)
    academic_year = serializers.UUIDField()
    class_level = serializers.UUIDField(required=False, allow_null=True)
    stream = serializers.UUIDField(required=False, allow_null=True)
    application = serializers.UUIDField(required=False, allow_null=True)
    confirm_duplicate = serializers.BooleanField(required=False, default=False)


class PromoteEnrollmentSerializer(serializers.Serializer):
    academic_year = serializers.UUIDField()
    class_level = serializers.UUIDField(required=False, allow_null=True)
    stream = serializers.UUIDField(required=False, allow_null=True)
    enrollment_type = serializers.ChoiceField(
        choices=Enrollment.EnrollmentType.choices, required=False, default=Enrollment.EnrollmentType.PROMOTED
    )


class TransferOutSerializer(serializers.Serializer):
    destination_school_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    reason = serializers.CharField(required=False, allow_blank=True)
    transfer_date = serializers.DateField(required=False, allow_null=True)


class TransferSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transfer
        fields = [
            "id", "pupil", "transfer_type", "origin_school_name", "destination_school_name",
            "reason", "transfer_date", "related_enrollment",
        ]
        read_only_fields = ["id"]


class PupilProfileSerializer(serializers.Serializer):
    """Read: the whole bio sheet. Write (PATCH): any subset of the identity and profile fields."""
    first_name = serializers.CharField(max_length=100, required=False)
    last_name = serializers.CharField(max_length=100, required=False)
    other_names = serializers.CharField(max_length=200, required=False, allow_blank=True)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    sex = serializers.ChoiceField(choices=Pupil.Sex.choices, required=False, allow_blank=True)
    nationality = serializers.CharField(max_length=60, required=False, allow_blank=True)
    religion = serializers.CharField(max_length=60, required=False, allow_blank=True)
    place_of_birth = serializers.CharField(max_length=100, required=False, allow_blank=True)
    home_address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    village = serializers.CharField(max_length=100, required=False, allow_blank=True)
    district = serializers.CharField(max_length=100, required=False, allow_blank=True)
    residence = serializers.ChoiceField(choices=[("day", "Day scholar"), ("boarding", "Boarder")], required=False)
    house = serializers.CharField(max_length=60, required=False, allow_blank=True)
    previous_school = serializers.CharField(max_length=150, required=False, allow_blank=True)
    previous_class = serializers.CharField(max_length=60, required=False, allow_blank=True)
    learning_support_note = serializers.CharField(required=False, allow_blank=True)
    emergency_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    emergency_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency_relationship = serializers.CharField(max_length=60, required=False, allow_blank=True)
    emergency2_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    emergency2_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    emergency2_relationship = serializers.CharField(max_length=60, required=False, allow_blank=True)


class PupilProfileReadSerializer(PupilProfileSerializer):
    admission_number = serializers.CharField(read_only=True)
    current_class = serializers.CharField(read_only=True)
    has_photo = serializers.BooleanField(read_only=True)
    missing = serializers.ListField(child=serializers.CharField(), read_only=True)


class PhotoUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
