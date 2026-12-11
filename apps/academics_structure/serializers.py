from rest_framework import serializers

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.academics_structure.services import validate_term_dates_do_not_overlap


class AcademicYearSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicYear
        fields = ["id", "name", "start_date", "end_date", "is_current", "status"]
        read_only_fields = ["id", "is_current", "status"]


class TermSerializer(serializers.ModelSerializer):
    class Meta:
        model = Term
        fields = ["id", "academic_year", "name", "sequence", "start_date", "end_date", "is_current", "next_term_begins"]
        read_only_fields = ["id", "is_current"]

    def validate(self, attrs):
        # Build a transient instance to run the overlap check against —
        # covers both create and update without duplicating the query.
        instance = self.instance or Term(**{**attrs, "school_id": self.context["request"].user.school_id})
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            validate_term_dates_do_not_overlap(instance)
        except Exception as exc:  # ValidationError from django.core.exceptions
            raise serializers.ValidationError(str(exc)) from exc
        return attrs


class ClassLevelSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClassLevel
        fields = ["id", "name", "sequence", "curriculum_mode", "capacity"]
        read_only_fields = ["id"]


class StreamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Stream
        fields = ["id", "class_level", "academic_year", "name", "capacity"]
        read_only_fields = ["id"]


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
