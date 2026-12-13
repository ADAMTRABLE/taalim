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


class FirstSchoolAdminSerializer(serializers.Serializer):
    """The first School Administrator created together with a new school (platform administrator only)."""

    username_or_phone = serializers.CharField(max_length=32)
    password = serializers.CharField(required=False, allow_blank=True, write_only=True, trim_whitespace=False,
                                     help_text="Leave empty to have one generated; it is shown once.")
    email = serializers.EmailField(required=False, allow_blank=True)


class SchoolSerializer(serializers.ModelSerializer):
    config = SchoolConfigSerializer(read_only=True)
    admin = FirstSchoolAdminSerializer(write_only=True, required=False)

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
            "config",
            "admin",
        ]
        read_only_fields = ["id", "status"]

    def create(self, validated_data):
        validated_data.pop("admin", None)  # the view creates the account, inside the new school's own context
        return super().create(validated_data)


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
