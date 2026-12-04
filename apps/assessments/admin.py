from django.contrib import admin

from apps.assessments.models import Assessment, AssessmentScore, ReportCard, TermResult


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("name", "subject", "term", "assessment_type", "max_score", "weight_percent")
    list_filter = ("assessment_type",)


@admin.register(AssessmentScore)
class AssessmentScoreAdmin(admin.ModelAdmin):
    list_display = ("pupil", "assessment", "score", "entered_by")


@admin.register(TermResult)
class TermResultAdmin(admin.ModelAdmin):
    list_display = ("pupil", "subject", "term", "final_score", "grade_label", "class_position", "is_locked")
    list_filter = ("is_locked",)
    readonly_fields = [f.name for f in TermResult._meta.fields]

    def has_add_permission(self, request):
        return False  # computed only, via services.compute_term_results_for_group


@admin.register(ReportCard)
class ReportCardAdmin(admin.ModelAdmin):
    list_display = ("pupil", "term", "version", "generated_at")
    readonly_fields = [f.name for f in ReportCard._meta.fields]

    def has_add_permission(self, request):
        return False  # snapshot only, via services.publish_report_cards
