from rest_framework import serializers

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.academics_structure.services import validate_term, validate_year_dates


class AcademicYearSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicYear
        fields = ["id", "name", "start_date", "end_date", "is_current", "status"]
        read_only_fields = ["id", "is_current", "status"]

    def validate(self, attrs):
        instance = self.instance or AcademicYear(**{**attrs, "school_id": self.context["request"].user.school_id})
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            validate_year_dates(instance)
        except Exception as exc:
            raise serializers.ValidationError(" ".join(getattr(exc, "messages", [str(exc)]))) from exc
        return attrs


class TermSerializer(serializers.ModelSerializer):
    class Meta:
        model = Term
        fields = ["id", "academic_year", "name", "sequence", "start_date", "end_date", "is_current", "next_term_begins", "status", "closed_at"]
        read_only_fields = ["id", "is_current", "status", "closed_at"]
        validators = []  # uniqueness is checked in validate_term, with a message people can act on

    def validate(self, attrs):
        # Build a transient instance to run the overlap check against —
        # covers both create and update without duplicating the query.
        instance = self.instance or Term(**{**attrs, "school_id": self.context["request"].user.school_id})
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            validate_term(instance)
        except Exception as exc:  # ValidationError from django.core.exceptions
            raise serializers.ValidationError(" ".join(getattr(exc, "messages", [str(exc)]))) from exc
        return attrs


class ClassLevelSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClassLevel
        fields = ["id", "name", "sequence", "curriculum_mode", "capacity"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        school_id = self.context["request"].user.school_id
        qs = ClassLevel.objects.filter(school_id=school_id)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if "sequence" in attrs and qs.filter(sequence=attrs["sequence"]).exists():
            other = qs.filter(sequence=attrs["sequence"]).first()
            raise serializers.ValidationError(f"{other.name} already uses order number {attrs['sequence']}. Each class needs its own number (P1=1, P2=2 ...).")
        if "name" in attrs and qs.filter(name__iexact=attrs["name"]).exists():
            raise serializers.ValidationError("There is already a class with that name.")
        return attrs


class StreamSerializer(serializers.ModelSerializer):
    label = serializers.CharField(read_only=True)
    class_name = serializers.CharField(source="class_level.name", read_only=True)

    class Meta:
        model = Stream
        fields = ["id", "class_level", "class_name", "academic_year", "name", "label", "capacity"]
        read_only_fields = ["id"]
        validators = []

    def validate(self, attrs):
        inst = self.instance
        level = attrs.get("class_level") or (inst.class_level if inst else None)
        year = attrs.get("academic_year") or (inst.academic_year if inst else None)
        name = Stream.clean_name(level.name, attrs.get("name", inst.name if inst else ""))
        if not name:
            raise serializers.ValidationError({"name": "Give the stream a name, e.g. Blue."})
        attrs["name"] = name
        dup = Stream.objects.filter(class_level=level, academic_year=year, name__iexact=name)
        if inst:
            dup = dup.exclude(pk=inst.pk)
        if dup.exists():
            raise serializers.ValidationError({"name": f"{level.name} - {name} already exists for {year.name}."})
        return attrs


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ["id", "name", "code", "is_thematic_group"]
        read_only_fields = ["id"]


class ClassSubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClassSubject
        fields = ["id", "class_level", "subject", "academic_year"]
        read_only_fields = ["id"]


class BulkClassSubjectSerializer(serializers.Serializer):
    """Subjects x classes for one academic year. Either list them, or say "all" (so new classes and subjects are included)."""

    academic_year = serializers.UUIDField()
    subjects = serializers.ListField(child=serializers.UUIDField(), required=False)
    class_levels = serializers.ListField(child=serializers.UUIDField(), required=False)
    all_subjects = serializers.BooleanField(required=False, default=False)
    all_class_levels = serializers.BooleanField(required=False, default=False)
    dry_run = serializers.BooleanField(required=False, default=False, help_text="Only count what would change; save nothing.")
