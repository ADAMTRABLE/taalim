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
    # What kind of exam set this is (Beginning, Midterm, End of term...). A result scheme counts sessions by this.
    set_type = models.ForeignKey("assessments.ExamSetType", null=True, blank=True, on_delete=models.PROTECT, related_name="sessions")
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
    # The subject teacher hands the mark sheet in when every pupil has a mark (or is absent / excused). Any later change
    # to a mark takes it back, so "submitted" always means "complete as of now". See apps/assessments/flow.py.
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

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
    # Set when the school's result scheme built this result: which scheme, and each exam set's score that went in.
    scheme = models.ForeignKey("assessments.ResultScheme", null=True, blank=True, on_delete=models.PROTECT, related_name="term_results")
    set_scores = models.JSONField(default=dict, blank=True)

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
    # What this card was built from, copied at publication so it never changes afterwards even if the result scheme, the
    # grading bands or the report layout are edited later: the scheme and its weights, each subject's component results,
    # the grading key and the layout used. Empty on cards published before this existed (they print as they always did).
    results_snapshot = models.JSONField(default=dict, blank=True)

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
    class PromotionBasis(models.TextChoices):
        ANNUAL = "annual", "The year's result (the terms combined as above)"
        LAST_TERM = "last_term", "The last term's result"
        LAST_TERM_SET = "last_term_set", "One exam set in the last term (e.g. End of term)"
        BEST_SET = "best_set", "Each subject's best exam set in the year"

    # What promotion is decided on. The year's marks are still calculated by annual_method; this only
    # picks which marks the minimum average and per-subject minimum are checked against.
    promotion_basis = models.CharField(max_length=14, choices=PromotionBasis.choices, default=PromotionBasis.ANNUAL)
    promotion_set_type = models.ForeignKey("assessments.ExamSetType", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                           help_text="Used when the basis is one exam set in the last term")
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
    # The mark promotion is judged on, per the school's promotion basis (equals average_score when the basis is the year's result).
    promotion_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)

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


class RemarkRequest(TenantScopedModel):
    """A request to change one mark after its term is closed. The only door into a closed term's marks."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="remark_requests")
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="remark_requests")
    old_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    new_score = models.DecimalField(max_digits=6, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class ExamSetType(TenantScopedModel):
    """
    A component of the term result: an exam set the school runs each term (Beginning of term, Midterm, End of term)
    or the term's continuous assessment. A result scheme says how much each component counts.
    """

    class Kind(models.TextChoices):
        EXAM = "exam", "Exam set"
        CONTINUOUS = "continuous", "Continuous assessment"

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.EXAM)
    name = models.CharField(max_length=60)
    sequence = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_exam_set_type_name")]
        ordering = ["sequence", "name"]

    def __str__(self) -> str:
        return self.name


class ResultScheme(TenantScopedModel):
    """
    How a term's result is built from its exam sets. A school can have a default scheme and a different one
    per class level; the one in force is the most specific whose effective date has arrived.
    """

    class Method(models.TextChoices):
        WEIGHTED = "weighted", "Weighted by percentage"
        AVERAGE = "average", "Average of the sets"
        BEST_N = "best_n", "Average of the best N sets"

    class MissingRule(models.TextChoices):
        RESCALE = "rescale", "Ignore a set that was not sat and rescale the rest"
        ZERO = "zero", "Count a set that was not sat as zero"

    name = models.CharField(max_length=100)
    class_level = models.ForeignKey("academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="result_schemes",
                                    help_text="Empty = the school-wide default")
    effective_from = models.DateField(null=True, blank=True)
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.WEIGHTED)
    best_n = models.PositiveSmallIntegerField(null=True, blank=True)
    missing_rule = models.CharField(max_length=10, choices=MissingRule.choices, default=MissingRule.RESCALE)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["class_level_id", "-effective_from", "name"]

    def __str__(self) -> str:
        return self.name


class ResultSchemeComponent(TenantScopedModel):
    scheme = models.ForeignKey(ResultScheme, on_delete=models.CASCADE, related_name="components")
    set_type = models.ForeignKey(ExamSetType, on_delete=models.PROTECT, related_name="scheme_components")
    weight_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    included = models.BooleanField(default=True, help_text="Untick to leave this set out of the result entirely")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["scheme", "set_type"], name="uniq_scheme_component")]


class SetResult(TenantScopedModel):
    """One pupil's score in one subject for one exam set (0-100), the layer between marks and the term result."""

    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="set_results")
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="+")
    session = models.ForeignKey(ExamSession, on_delete=models.CASCADE, related_name="set_results")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="+")
    score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    missing_marks = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pupil", "subject", "session"], name="uniq_set_result")]


class ReportLayout(TenantScopedModel):
    """
    A saved design for a printed results report: which exam sets show, which figures show for each, and in what order.
    A layout only chooses what is displayed. It never changes how a result is calculated: that is the result scheme.
    """

    class Kind(models.TextChoices):
        INDIVIDUAL_EXAM = "individual_exam", "Individual examination report"
        VISITATION = "visitation", "Visitation day report"
        TERM_REPORT = "term_report", "Term report card"
        BROADSHEET = "broadsheet", "Examination broadsheet"
        CUSTOM = "custom", "Custom"

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.CUSTOM)
    set_types = models.JSONField(default=list, blank=True, help_text="Exam sets to show (ids). Empty = every set in the scheme.")
    fields = models.JSONField(default=dict, blank=True, help_text="Which figures and notes appear, e.g. raw, percentage, contribution")
    column_order = models.JSONField(default=list, blank=True, help_text="Order of the column blocks")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_report_layout_name")]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
