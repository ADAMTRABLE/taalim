from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.tenancy.models import Campus, GradingBand, GradingScale, School, SchoolConfig


class SchoolConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolConfig
        fields = [
            "term_count_per_year",
            "default_communication_channel",
            "features_enabled",
            "data_retention_years",
        ]


class SchoolSerializer(serializers.ModelSerializer):
    config = SchoolConfigSerializer(read_only=True)

    class Meta:
        model = School
        fields = [
            "id",
            "name",
            "short_code",
            "motto",
            "logo_url",
            "registration_number",
            "address",
            "phone",
            "email",
            "status",
            "subscription_tier",
            "created_at",
            "config",
        ]
        read_only_fields = ["id", "status", "created_at"]

    def validate_short_code(self, value):
        # The short code is what staff type at sign-in, so once a school exists it stays put.
        value = value.lower()
        if self.instance is not None and value != self.instance.short_code:
            raise serializers.ValidationError("A school's code cannot be changed after it is created.")
        # Codes are stored lower-case; "KJS" must not slip past the uniqueness check as a different value.
        clash = School.objects.filter(short_code=value)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("A school with this code already exists.")
        return value


class SchoolProvisionSerializer(SchoolSerializer):
    """
    Platform administrator creating a school. The three `admin_*` fields are optional and create the school's
    first School Administrator in the same step, so the school can sign in straight away.
    """

    admin_username = serializers.CharField(max_length=32, required=False, write_only=True)
    admin_password = serializers.CharField(required=False, write_only=True, style={"input_type": "password"})
    admin_email = serializers.EmailField(required=False, allow_blank=True, write_only=True)

    class Meta(SchoolSerializer.Meta):
        fields = SchoolSerializer.Meta.fields + ["admin_username", "admin_password", "admin_email"]

    def validate(self, attrs):
        username = attrs.get("admin_username")
        password = attrs.get("admin_password")
        if bool(username) != bool(password):
            raise serializers.ValidationError("Give both an administrator username and password, or neither.")
        if password:
            try:
                validate_password(password)
            except Exception as exc:  # django ValidationError carrying a list of messages
                raise serializers.ValidationError({"admin_password": list(getattr(exc, "messages", [str(exc)]))}) from exc
        return attrs

    def create(self, validated_data):
        from apps.tenancy.services import provision_school

        username = validated_data.pop("admin_username", None)
        password = validated_data.pop("admin_password", None)
        email = validated_data.pop("admin_email", "")
        admin = {"username_or_phone": username, "password": password, "email": email} if username else None
        return provision_school(actor=self.context["request"].user, school_data=validated_data, admin=admin)


class SchoolSessionSerializer(serializers.Serializer):
    """Token pair that opens one school for the platform administrator."""

    access = serializers.CharField()
    refresh = serializers.CharField()


class SchoolStatusSerializer(serializers.Serializer):
    """Platform administrator suspending, reactivating or archiving a school."""

    status = serializers.ChoiceField(choices=School.Status.choices)


class SchoolOverviewSerializer(serializers.Serializer):
    """Shape of GET /schools/platform-overview/ — counts only, never records from inside a school."""

    totals = serializers.DictField(child=serializers.IntegerField())
    tiers = serializers.ListField(child=serializers.DictField())
    schools = serializers.ListField(child=serializers.DictField())


class CampusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Campus
        fields = ["id", "name", "address", "is_main_campus"]
        read_only_fields = ["id"]


def scale_is_frozen(scale) -> bool:
    """A scale that produced published results is history: it is versioned, not edited."""
    return scale.term_results.filter(is_locked=True).exists()


class GradingBandSerializer(serializers.ModelSerializer):
    class Meta:
        model = GradingBand
        fields = ["id", "grading_scale", "min_score", "max_score", "grade_label", "points", "comment_template"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        scale = attrs.get("grading_scale") or self.instance.grading_scale
        lo = attrs.get("min_score", getattr(self.instance, "min_score", None))
        hi = attrs.get("max_score", getattr(self.instance, "max_score", None))
        if hi > 100:
            raise serializers.ValidationError("A band cannot go above 100.")
        if lo > hi:
            raise serializers.ValidationError("The lowest mark of a band cannot be higher than its highest mark.")
        others = GradingBand.objects.filter(grading_scale=scale)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        clash = others.filter(min_score__lte=hi, max_score__gte=lo).first()
        if clash:
            raise serializers.ValidationError(f"This overlaps the band {clash.grade_label} ({clash.min_score}-{clash.max_score}).")
        if scale_is_frozen(scale):
            raise serializers.ValidationError(
                "This scale was used for published results, so it cannot be changed. Make a new version of it instead."
            )
        return attrs


class GradingScaleSerializer(serializers.ModelSerializer):
    bands = GradingBandSerializer(many=True, read_only=True)
    class_level_name = serializers.CharField(source="class_level.name", read_only=True, default=None)
    subject_name = serializers.CharField(source="subject.name", read_only=True, default=None)
    in_use = serializers.SerializerMethodField()
    gaps = serializers.SerializerMethodField()

    class Meta:
        model = GradingScale
        fields = ["id", "name", "is_default", "class_level", "class_level_name", "subject", "subject_name",
                  "effective_from", "in_use", "gaps", "bands"]
        read_only_fields = ["id"]

    def get_in_use(self, obj) -> bool:
        return obj.term_results.exists()

    def get_gaps(self, obj) -> list[str]:
        """Mark ranges between 0 and 100 that no band covers (such marks would get no grade)."""
        gaps, nxt = [], 0
        for b in sorted(obj.bands.all(), key=lambda b: b.min_score):
            if b.min_score > nxt:
                gaps.append(f"{nxt}-{b.min_score - 1}")
            nxt = max(nxt, b.max_score + 1)
        if nxt <= 100:
            gaps.append(f"{nxt}-100")
        return gaps if obj.bands.exists() else []

    def validate(self, attrs):
        if self.instance and scale_is_frozen(self.instance):
            changed = {k for k in ("class_level", "subject", "effective_from") if k in attrs and attrs[k] != getattr(self.instance, k)}
            if changed:
                raise serializers.ValidationError("This scale was used for published results. Make a new version instead of changing where it applies.")
        return attrs


OPTIONAL_MODULES = ("transport", "library", "inventory")


class FeatureTogglesSerializer(serializers.Serializer):
    """The optional modules a School Admin can switch on or off. All default to off."""

    transport = serializers.BooleanField(required=False)
    library = serializers.BooleanField(required=False)
    inventory = serializers.BooleanField(required=False)
