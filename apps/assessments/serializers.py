from rest_framework import serializers

from apps.academics_structure.models import Subject

from apps.assessments.models import CONDUCT_CHOICES, CommentPhrase, Assessment, AssessmentScore, AssessmentType, ExamSession, PromotionDecision, ReportCard, ResultPolicy, ScoreHistory, TermResult


class AssessmentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssessmentType
        fields = ["id", "name", "category", "is_active"]
        read_only_fields = ["id"]

    def validate_name(self, value):
        value = value.strip()
        clash = AssessmentType.objects.filter(name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("You already have an assessment type with this name.")
        return value


class ExamSessionSerializer(serializers.ModelSerializer):
    assessment_count = serializers.IntegerField(source="assessments.count", read_only=True)

    class Meta:
        model = ExamSession
        fields = ["id", "term", "name", "status", "status_changed_at", "assessment_count"]
        read_only_fields = ["id", "status", "status_changed_at"]


class AdvanceSessionSerializer(serializers.Serializer):
    to = serializers.ChoiceField(choices=ExamSession.Status.choices)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class AssessmentSerializer(serializers.ModelSerializer):
    type_name = serializers.CharField(source="type_ref.name", read_only=True, default=None)
    session_name = serializers.CharField(source="session.name", read_only=True, default=None)
    session_status = serializers.CharField(source="session.status", read_only=True, default=None)
    assessment_type = serializers.ChoiceField(choices=Assessment.AssessmentType.choices, required=False)

    class Meta:
        model = Assessment
        fields = [
            "id", "term", "subject", "class_level", "stream",
            "name", "assessment_type", "max_score", "weight_percent", "date",
            "type_ref", "type_name", "session", "session_name", "session_status",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        ref = attrs.get("type_ref")
        if ref:
            attrs["assessment_type"] = ref.category
        elif not self.instance and not attrs.get("assessment_type"):
            raise serializers.ValidationError({"type_ref": "Choose the kind of assessment."})
        session = attrs.get("session", getattr(self.instance, "session", None))
        term = attrs.get("term", getattr(self.instance, "term", None))
        if session and session.term_id != term.id:
            raise serializers.ValidationError({"session": "This exam session belongs to a different term."})
        if session and session.status in (ExamSession.Status.CLOSED, ExamSession.Status.MODERATED):
            raise serializers.ValidationError({"session": "This exam session is closed. Reopen it before adding or changing assessments."})
        if self.instance and self.instance.session and self.instance.session.status in (ExamSession.Status.CLOSED, ExamSession.Status.MODERATED):
            raise serializers.ValidationError("This assessment belongs to a closed exam session. Reopen the session before changing it.")
        if self.instance and TermResult.objects.filter(subject=self.instance.subject, term=self.instance.term, is_locked=True).exists():
            raise serializers.ValidationError("Report cards were already published for this subject and term, so its assessments cannot be changed.")
        # Weights for one subject in one term and class must never add up to more than 100%.
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        peers = Assessment.objects.filter(term=get("term"), subject=get("subject"), stream=get("stream"), class_level=get("class_level"))
        if self.instance:
            peers = peers.exclude(pk=self.instance.pk)
        total = sum(peers.values_list("weight_percent", flat=True)) + (get("weight_percent") or 0)
        if total > 100:
            raise serializers.ValidationError({"weight_percent": f"The weights for this subject in this term would add up to {total}%. They must not exceed 100%."})
        return attrs


class AssessmentScoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssessmentScore
        fields = ["id", "assessment", "pupil", "score", "status", "entered_at"]
        read_only_fields = ["id", "entered_at"]


class EnterScoreSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    score = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True)
    status = serializers.ChoiceField(choices=AssessmentScore.Status.choices, required=False, default="present")
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class TermResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = TermResult
        fields = [
            "id", "pupil", "subject", "term", "continuous_score", "exam_score",
            "final_score", "grade_label", "points", "class_position", "is_locked",
        ]
        read_only_fields = fields


class ReportCardSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportCard
        fields = [
            "id", "pupil", "term", "generated_at", "pdf_url",
            "attendance_percent_snapshot", "fee_balance_snapshot", "version",
        ]
        read_only_fields = fields


class ComputeTermResultsSerializer(serializers.Serializer):
    term = serializers.UUIDField()
    subject = serializers.UUIDField()
    stream = serializers.UUIDField(required=False, allow_null=True)
    class_level = serializers.UUIDField(required=False, allow_null=True)


class PublishReportCardsSerializer(serializers.Serializer):
    term = serializers.UUIDField()
    stream = serializers.UUIDField(required=False, allow_null=True)
    class_level = serializers.UUIDField(required=False, allow_null=True)
    allow_incomplete = serializers.BooleanField(required=False, default=False, help_text="Publish even though some pupils have missing marks (for example, absent pupils).")


class ScoreHistorySerializer(serializers.ModelSerializer):
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ScoreHistory
        fields = ["id", "pupil", "pupil_name", "old_score", "old_status", "new_score", "new_status", "reason", "changed_by_name", "changed_at"]
        read_only_fields = fields

    def get_changed_by_name(self, obj) -> str:
        u = obj.changed_by
        if not u:
            return ""
        staff = getattr(u, "staff_profile", None)
        return f"{staff.first_name} {staff.last_name}".strip() if staff else u.username_or_phone


class ImportMarksSerializer(serializers.Serializer):
    file = serializers.FileField()
    confirm = serializers.BooleanField(required=False, default=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class ResultPolicySerializer(serializers.ModelSerializer):
    promotion_required_subjects = serializers.PrimaryKeyRelatedField(many=True, queryset=Subject.objects.none(), required=False)

    class Meta:
        model = ResultPolicy
        fields = ["annual_method", "term_weights", "promotion_min_average", "promotion_subject_min", "promotion_required_subjects"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Resolved per request so it is limited to the signed-in school (a class-level queryset is built before any school is known).
        self.fields["promotion_required_subjects"].child_relation.queryset = Subject.objects.all()


class AnnualScopeSerializer(serializers.Serializer):
    academic_year = serializers.UUIDField()
    class_level = serializers.UUIDField()


class PromotionDecisionSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    academic_year = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=PromotionDecision.Decision.choices)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class RemarkSaveSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    term = serializers.UUIDField()
    class_teacher_comment = serializers.CharField(required=False, allow_blank=True, max_length=400)
    head_teacher_comment = serializers.CharField(required=False, allow_blank=True, max_length=400)
    conduct = serializers.ChoiceField(choices=CONDUCT_CHOICES, required=False, allow_blank=True)


class CommentPhraseSerializer(serializers.ModelSerializer):
    class Meta:
        model = CommentPhrase
        fields = ["id", "role", "min_average", "max_average", "text"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        lo = attrs.get("min_average", getattr(self.instance, "min_average", 0))
        hi = attrs.get("max_average", getattr(self.instance, "max_average", 100))
        if not (0 <= lo <= hi <= 100):
            raise serializers.ValidationError("The average range must be between 0 and 100, lowest first.")
        return attrs
