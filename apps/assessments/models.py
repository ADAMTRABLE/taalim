"""
Stage 2 §4.6 — Assessments, Exams, Report Cards.

`TermResult` is intentionally denormalized/cached, computed from
`AssessmentScore` rather than aggregated live on every read (Stage 2's
normalization note: recomputing class positions and grades on every
report-card view would be expensive at real scale). It's recalculated
by apps.assessments.services.compute_term_results_for_group() whenever
scores change, and locked once report cards are published.
"""

from django.db import models

from apps.core.models import TenantScopedModel


class AssessmentType(TenantScopedModel):
    """A school's own kinds of assessment (Activity, Test, Project, End of term exam...). `category` says how it counts."""

    class Category(models.TextChoices):
        CONTINUOUS = "continuous", "Continuous assessment"
        EXAM = "exam", "Exam"

    name = models.CharField(max_length=80)
    category = models.CharField(max_length=16, choices=Category.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_assessment_type_name_per_school")]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ExamSession(TenantScopedModel):
    """A named group of assessments in a term, moved through: draft, marks open, closed, moderated."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        MARKS_OPEN = "marks_open", "Marks open"
        CLOSED = "closed", "Marking closed"
        MODERATED = "moderated", "Moderated"

    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="exam_sessions")
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    status_changed_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["term", "name"], name="uniq_exam_session_name_per_term")]
        ordering = ["term", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.term.name})"


class Assessment(TenantScopedModel):
    class AssessmentType(models.TextChoices):
        CONTINUOUS = "continuous", "Continuous Assessment"
        EXAM = "exam", "Exam"

    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="assessments")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="assessments")
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="assessments"
    )
    stream = models.ForeignKey(
        "academics_structure.Stream", null=True, blank=True, on_delete=models.CASCADE, related_name="assessments"
    )
    name = models.CharField(max_length=150)
    assessment_type = models.CharField(max_length=16, choices=AssessmentType.choices)
    max_score = models.PositiveSmallIntegerField()
    weight_percent = models.PositiveSmallIntegerField(help_text="This assessment's weight toward the final term mark")
    date = models.DateField(null=True, blank=True)
    type_ref = models.ForeignKey("assessments.AssessmentType", null=True, blank=True, on_delete=models.PROTECT, related_name="assessments")
    session = models.ForeignKey(ExamSession, null=True, blank=True, on_delete=models.PROTECT, related_name="assessments")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(class_level__isnull=False) | models.Q(stream__isnull=False),
                name="assessment_requires_class_level_or_stream",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} — {self.subject.name} ({self.term.name})"


class AssessmentScore(TenantScopedModel):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="scores")
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="assessment_scores")
    class Status(models.TextChoices):
        PRESENT = "present", "Mark entered"
        ABSENT = "absent", "Absent (counts as 0)"
        EXCUSED = "excused", "Excused (left out of the result)"

    score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PRESENT)
    entered_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    entered_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assessment", "pupil"], name="uniq_assessment_score_per_pupil")]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.assessment.name}: {self.score if self.status == 'present' else self.status}"


class ScoreHistory(TenantScopedModel):
    """Every change to an entered mark: who, when, from what, to what, and why."""

    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="score_history")
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="+")
    old_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    old_status = models.CharField(max_length=8, blank=True)
    new_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    new_status = models.CharField(max_length=8)
    reason = models.CharField(max_length=300, blank=True)
    changed_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]


class TermResult(TenantScopedModel):
    """Computed/cached — see module docstring. Never write to this directly; use the services module."""

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="term_results")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="term_results")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="term_results")
    continuous_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    exam_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    final_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    grade_label = models.CharField(max_length=16, blank=True)
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    class_position = models.PositiveIntegerField(null=True, blank=True)
    is_locked = models.BooleanField(default=False)
    # How many of the subject's assessments this pupil has no mark for (0 = complete). Absent pupils are
    # legitimate, so this is a flag for a person to review, not an automatic block.
    missing_marks = models.PositiveSmallIntegerField(default=0)
    grading_scale = models.ForeignKey(
        "tenancy.GradingScale", null=True, blank=True, on_delete=models.PROTECT, related_name="term_results",
        help_text="The scale that produced this grade (history: scales used by results cannot be deleted)",
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "subject", "term"], name="uniq_term_result")]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.subject.name} ({self.term.name}): {self.final_score}"


class ReportCard(TenantScopedModel):
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="report_cards")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="report_cards")
    generated_at = models.DateTimeField(auto_now_add=True)
    generated_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Actual PDF rendering is a later-phase concern (Stage 2 notes PDFs
    # are stored by reference to object storage, not as DB blobs) —
    # this field holds that reference once a rendering pipeline exists.
    pdf_url = models.URLField(blank=True)
    attendance_percent_snapshot = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    fee_balance_snapshot = models.BigIntegerField(null=True, blank=True, help_text="Minor currency units")
    version = models.PositiveSmallIntegerField(default=1)
    # Copied from the remarks and rules at publication, so a printed card never changes afterwards.
    class_teacher_comment = models.CharField(max_length=400, blank=True)
    head_teacher_comment = models.CharField(max_length=400, blank=True)
    conduct = models.CharField(max_length=20, blank=True)
    next_term_begins = models.DateField(null=True, blank=True)
    promotion_decision = models.CharField(max_length=12, blank=True)
    promotion_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "term", "version"], name="uniq_report_card_version")]
        ordering = ["-generated_at"]

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.term.name} (v{self.version})"


class ResultPolicy(TenantScopedModel):
    """How a school combines terms into a year and decides promotion. One row per school."""

    class AnnualMethod(models.TextChoices):
        AVERAGE = "average", "Average of the terms"
        WEIGHTED = "weighted", "Weighted terms"
        TOTAL = "total", "Total of the terms"
        NONE = "none", "No annual result"

    annual_method = models.CharField(max_length=10, choices=AnnualMethod.choices, default=AnnualMethod.AVERAGE)
    # Only used for "weighted": {"1": 30, "2": 30, "3": 40}, keyed by term sequence. Must add up to 100.
    term_weights = models.JSONField(default=dict, blank=True)
    promotion_min_average = models.DecimalField(max_digits=5, decimal_places=2, default=50)
    promotion_subject_min = models.DecimalField(max_digits=5, decimal_places=2, default=40, help_text="Minimum annual mark in each required subject")
    promotion_required_subjects = models.ManyToManyField("academics_structure.Subject", blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="uniq_result_policy_per_school")]


class AnnualResult(TenantScopedModel):
    """A pupil's subject result for a whole academic year, built from the term results. Recomputable until promotion is decided."""

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="annual_results")
    academic_year = models.ForeignKey("academics_structure.AcademicYear", on_delete=models.CASCADE, related_name="annual_results")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="annual_results")
    term_scores = models.JSONField(default=dict)  # {"1": 62.5, "2": 70}: what went into it
    terms_counted = models.PositiveSmallIntegerField(default=0)
    method = models.CharField(max_length=10)
    final_score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    average_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)  # always 0-100; graded on this
    grade_label = models.CharField(max_length=16, blank=True)
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    grading_scale = models.ForeignKey("tenancy.GradingScale", null=True, blank=True, on_delete=models.PROTECT, related_name="annual_results")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "academic_year", "subject"], name="uniq_annual_result")]


class PromotionDecision(TenantScopedModel):
    """The school's decision for a pupil at year end, with the reason. Shown on the report card."""

    class Decision(models.TextChoices):
        PROMOTE = "promote", "Promoted"
        REPEAT = "repeat", "To repeat the class"
        CONDITIONAL = "conditional", "Promoted on trial"

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="promotion_decisions")
    academic_year = models.ForeignKey("academics_structure.AcademicYear", on_delete=models.CASCADE, related_name="promotion_decisions")
    decision = models.CharField(max_length=12, choices=Decision.choices)
    reason = models.CharField(max_length=300, blank=True)
    decided_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "academic_year"], name="uniq_promotion_decision")]


CONDUCT_CHOICES = [("excellent", "Excellent"), ("very_good", "Very good"), ("good", "Good"), ("fair", "Fair"), ("needs_improvement", "Needs improvement")]


class TermRemark(TenantScopedModel):
    """The class teacher's and head teacher's words and the conduct grade for one pupil in one term (before publication)."""

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="term_remarks")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="remarks")
    class_teacher_comment = models.CharField(max_length=400, blank=True)
    head_teacher_comment = models.CharField(max_length=400, blank=True)
    conduct = models.CharField(max_length=20, blank=True, choices=CONDUCT_CHOICES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "term"], name="uniq_term_remark")]


class CommentPhrase(TenantScopedModel):
    """A ready-made sentence a teacher can pick, matched to how the pupil did (average band)."""

    class Role(models.TextChoices):
        CLASS_TEACHER = "class_teacher", "Class teacher"
        HEAD_TEACHER = "head_teacher", "Head teacher"

    role = models.CharField(max_length=14, choices=Role.choices)
    min_average = models.PositiveSmallIntegerField(default=0)
    max_average = models.PositiveSmallIntegerField(default=100)
    text = models.CharField(max_length=300)
