from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.assessments.views import (
    AnnualComputeView, AnnualOverviewView, AssessmentTypeViewSet, AssessmentViewSet, ExamSessionViewSet,
    AnalysisExportView, RemarkRequestListView, RemarkRequestDecideView, ClassSheetView, TranscriptPdfView, CommentPhraseViewSet, PromotionDecisionView, RemarksView, ReportCardViewSet, ResultPolicyView, TermResultViewSet,
    ExamSetTypeViewSet, ResultSchemeListView, ResultSchemeDetailView, SetupStatusView, GradingPresetsView, MyScopeView, ReportLayoutViewSet, ResultsReportView,
)

router = DefaultRouter()
router.register("types", AssessmentTypeViewSet, basename="assessment-type")
router.register("sessions", ExamSessionViewSet, basename="exam-session")
router.register("set-types", ExamSetTypeViewSet, basename="exam-set-type")
router.register("phrases", CommentPhraseViewSet, basename="comment-phrase")
router.register("report-layouts", ReportLayoutViewSet, basename="report-layout")
router.register("report-cards", ReportCardViewSet, basename="report-card")
router.register("results", TermResultViewSet, basename="term-result")
router.register("", AssessmentViewSet, basename="assessment")

# Registered before the router so "policy/" and "annual/..." are not read as assessment ids.
urlpatterns = [
    path("remark-requests/", RemarkRequestListView.as_view()),
    path("remark-requests/<uuid:pk>/decide/", RemarkRequestDecideView.as_view()),
    path("setup-status/", SetupStatusView.as_view(), name="assessment-setup-status"),
    path("my-scope/", MyScopeView.as_view(), name="assessment-my-scope"),
    path("reports/", ResultsReportView.as_view(), name="assessment-results-report"),
    path("grading-presets/", GradingPresetsView.as_view(), name="grading-presets"),
    path("schemes/", ResultSchemeListView.as_view(), name="result-schemes"),
    path("schemes/<uuid:pk>/", ResultSchemeDetailView.as_view(), name="result-scheme-detail"),
    path("policy/", ResultPolicyView.as_view(), name="result-policy"),
    path("analysis/", ClassSheetView.as_view(), name="analysis"),
    path("analysis/export/", AnalysisExportView.as_view(), name="analysis-export"),
    path("analysis/transcript/<uuid:pupil_id>/", TranscriptPdfView.as_view(), name="transcript"),
    path("remarks/", RemarksView.as_view(), name="remarks"),
    path("annual/", AnnualOverviewView.as_view(), name="annual-overview"),
    path("annual/compute/", AnnualComputeView.as_view(), name="annual-compute"),
    path("annual/decision/", PromotionDecisionView.as_view(), name="annual-decision"),
] + router.urls
