from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.assessments.views import (
    AnnualComputeView, AnnualOverviewView, AssessmentTypeViewSet, AssessmentViewSet, ExamSessionViewSet,
    AnalysisExportView, ClassSheetView, TranscriptPdfView, CommentPhraseViewSet, PromotionDecisionView, RemarksView, ReportCardViewSet, ResultPolicyView, TermResultViewSet,
)

router = DefaultRouter()
router.register("types", AssessmentTypeViewSet, basename="assessment-type")
router.register("sessions", ExamSessionViewSet, basename="exam-session")
router.register("phrases", CommentPhraseViewSet, basename="comment-phrase")
router.register("report-cards", ReportCardViewSet, basename="report-card")
router.register("results", TermResultViewSet, basename="term-result")
router.register("", AssessmentViewSet, basename="assessment")

# Registered before the router so "policy/" and "annual/..." are not read as assessment ids.
urlpatterns = [
    path("policy/", ResultPolicyView.as_view(), name="result-policy"),
    path("analysis/", ClassSheetView.as_view(), name="analysis"),
    path("analysis/export/", AnalysisExportView.as_view(), name="analysis-export"),
    path("analysis/transcript/<uuid:pupil_id>/", TranscriptPdfView.as_view(), name="transcript"),
    path("remarks/", RemarksView.as_view(), name="remarks"),
    path("annual/", AnnualOverviewView.as_view(), name="annual-overview"),
    path("annual/compute/", AnnualComputeView.as_view(), name="annual-compute"),
    path("annual/decision/", PromotionDecisionView.as_view(), name="annual-decision"),
] + router.urls
