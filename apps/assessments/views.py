from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import ClassLevel, Stream, Term
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.parsers import FormParser, MultiPartParser

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter
from rest_framework.views import APIView

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream, Term
from apps.assessments import analysis
from apps.assessments import remarks as remarks_svc
from apps.assessments import annual, marks_import, moderation
from apps.pupils.models import Pupil
from apps.assessments.models import Assessment, AssessmentScore, AssessmentType, CommentPhrase, ExamSession, ReportCard, ScoreHistory, TermResult
from apps.assessments.serializers import (
    AdvanceSessionSerializer,
    CommentPhraseSerializer,
    RemarkSaveSerializer,
    AnnualScopeSerializer,
    PromotionDecisionSerializer,
    ResultPolicySerializer,
    AssessmentTypeSerializer,
    ExamSessionSerializer,
    ImportMarksSerializer,
    ScoreHistorySerializer,
    AssessmentScoreSerializer,
    AssessmentSerializer,
    ComputeTermResultsSerializer,
    EnterScoreSerializer,
    PublishReportCardsSerializer,
    ReportCardSerializer,
    TermResultSerializer,
)
from apps.assessments.pdf import render_report_card
from apps.assessments.services import advance_session, compute_term_results_for_group, enter_scores, publish_report_cards
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.pupils.models import Pupil


class AssessmentViewSet(viewsets.ModelViewSet):
    module = "assessments"
    serializer_class = AssessmentSerializer
    filterset_fields = ["term", "subject", "class_level", "stream", "assessment_type"]

    def get_queryset(self):
        return Assessment.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
            "enter_score": "edit", "scores": "view", "marks_template": "edit", "import_marks": "edit",
            "moderation": "approve", "history": "view",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    @extend_schema(responses=AssessmentScoreSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=None)
    def scores(self, request, pk=None):
        """All scores entered so far for this assessment (one per pupil, so unpaginated)."""
        assessment = self.get_object()
        queryset = AssessmentScore.objects.filter(assessment=assessment)
        return Response(AssessmentScoreSerializer(queryset, many=True).data)

    @extend_schema(request=EnterScoreSerializer, responses=AssessmentScoreSerializer)
    @action(detail=True, methods=["post"], url_path="enter-score")
    def enter_score(self, request, pk=None):
        assessment = self.get_object()
        serializer = EnterScoreSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pupil = get_object_or_404(Pupil, id=serializer.validated_data["pupil"])

        d = serializer.validated_data
        assessment_score = enter_scores(
            assessment=assessment, pupil=pupil, score=d.get("score"), status=d.get("status", "present"),
            reason=d.get("reason", ""), actor=request.user,
        )
        return Response(AssessmentScoreSerializer(assessment_score).data, status=status.HTTP_200_OK)

    @extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="marks-template", pagination_class=None)
    def marks_template(self, request, pk=None):
        """An Excel sheet listing the class, with any marks already entered, ready to fill in."""
        a = self.get_object()
        data = marks_import.build_template(a)
        r = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = 'attachment; filename="marks-template.xlsx"'
        r["Cache-Control"] = "private, no-store"
        return r

    @extend_schema(request={"multipart/form-data": ImportMarksSerializer}, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="import-marks", parser_classes=[MultiPartParser, FormParser], pagination_class=None)
    def import_marks(self, request, pk=None):
        """Upload a marks sheet. Without `confirm` it only checks the file; with `confirm` and no errors it saves."""
        a = self.get_object()
        ser = ImportMarksSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        f = ser.validated_data["file"]
        run = marks_import.apply if ser.validated_data["confirm"] else marks_import.preview
        result = run(assessment=a, filename=f.name, data=f.read(), actor=request.user, reason=ser.validated_data.get("reason", ""))
        result.setdefault("applied", False)
        return Response(result)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], pagination_class=None)
    def moderation(self, request, pk=None):
        """Checks to look at before signing off this assessment's marks."""
        return Response(moderation.assessment_report(self.get_object()))

    @extend_schema(responses=ScoreHistorySerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request, pk=None):
        """Every change made to this assessment's marks."""
        qs = ScoreHistory.objects.filter(assessment=self.get_object()).select_related("pupil", "changed_by")[:500]
        return Response(ScoreHistorySerializer(qs, many=True).data)


class TermResultViewSet(viewsets.ReadOnlyModelViewSet):
    module = "assessments"
    serializer_class = TermResultSerializer
    filterset_fields = ["term", "subject", "pupil", "is_locked"]

    def get_queryset(self):
        return TermResult.objects.all()

    def get_permissions(self):
        # Recomputing/ranking results is a Head-Teacher/Admin-level
        # action (Stage 1 §17); plain viewing is broader (teachers,
        # bursars, etc. per the default role grants).
        action_permission = "approve" if self.action == "compute" else "view"
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, action_permission)()]

    @extend_schema(request=ComputeTermResultsSerializer, responses=TermResultSerializer(many=True))
    @action(detail=False, methods=["post"], url_path="compute", pagination_class=None)
    def compute(self, request):
        serializer = ComputeTermResultsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        term = get_object_or_404(Term, id=data["term"])
        stream = get_object_or_404(Stream, id=data["stream"]) if data.get("stream") else None
        class_level = get_object_or_404(ClassLevel, id=data["class_level"]) if data.get("class_level") else None

        results = compute_term_results_for_group(
            term=term, subject_id=str(data["subject"]), stream=stream, class_level=class_level
        )
        return Response(TermResultSerializer(results, many=True).data)


class ReportCardViewSet(viewsets.ReadOnlyModelViewSet):
    module = "assessments"
    serializer_class = ReportCardSerializer
    filterset_fields = ["term", "pupil"]

    def get_queryset(self):
        return ReportCard.objects.all()

    def get_permissions(self):
        if self.action == "publish":
            return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "approve")()]
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "view")()]

    @extend_schema(request=PublishReportCardsSerializer, responses=ReportCardSerializer(many=True))
    @action(detail=False, methods=["post"], pagination_class=None)
    def publish(self, request):
        serializer = PublishReportCardsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        term = get_object_or_404(Term, id=data["term"])
        stream = get_object_or_404(Stream, id=data["stream"]) if data.get("stream") else None
        class_level = get_object_or_404(ClassLevel, id=data["class_level"]) if data.get("class_level") else None

        report_cards = publish_report_cards(term=term, actor=request.user, stream=stream, class_level=class_level, allow_incomplete=data.get("allow_incomplete", False))
        return Response(ReportCardSerializer(report_cards, many=True).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="pdf", pagination_class=None)
    def pdf(self, request, pk=None):
        """This published report card as a printable PDF."""
        filename, data = render_report_card(self.get_object())
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        response["Cache-Control"] = "private, no-store"
        return response


class _ApproveWrites:
    """Reads for anyone allowed to view assessments; changes for the head teacher / admin (assessments.approve)."""

    module = "assessments"

    def get_permissions(self):
        level = "view" if self.action in ("list", "retrieve") else "approve"
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, level)()]


class AssessmentTypeViewSet(_ApproveWrites, viewsets.ModelViewSet):
    serializer_class = AssessmentTypeSerializer
    pagination_class = None

    def get_queryset(self):
        return AssessmentType.objects.all()

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        if "category" in serializer.validated_data and serializer.instance.assessments.exists():
            raise DjangoValidationError("This type is already used by assessments, so its category cannot change. Add a new type instead.")
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        if self.get_object().assessments.exists():
            raise DjangoValidationError("This type is used by assessments. Mark it inactive instead of deleting it.")
        return super().destroy(request, *args, **kwargs)


class ExamSessionViewSet(_ApproveWrites, viewsets.ModelViewSet):
    serializer_class = ExamSessionSerializer
    filterset_fields = ["term", "status"]

    def get_queryset(self):
        return ExamSession.objects.select_related("term")

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        if self.get_object().assessments.exists():
            raise DjangoValidationError("This session has assessments. Move or remove them first.")
        return super().destroy(request, *args, **kwargs)

    @extend_schema(request=AdvanceSessionSerializer, responses=ExamSessionSerializer)
    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        ser = AdvanceSessionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        session = advance_session(session=self.get_object(), to=ser.validated_data["to"], actor=request.user, reason=ser.validated_data.get("reason", ""))
        return Response(ExamSessionSerializer(session).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], pagination_class=None)
    def moderation(self, request, pk=None):
        """Every assessment in the session with its checks."""
        return Response(moderation.session_report(self.get_object()))


class ResultPolicyView(APIView):
    """The school's year-end rules: how terms combine, and what promotion needs."""

    def get_permissions(self):
        level = "view" if self.request.method == "GET" else "approve"
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("assessments", level)()]

    @extend_schema(responses=ResultPolicySerializer)
    def get(self, request):
        return Response(ResultPolicySerializer(annual.get_policy(request.user.school_id)).data)

    @extend_schema(request=ResultPolicySerializer, responses=ResultPolicySerializer)
    def patch(self, request):
        ser = ResultPolicySerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        policy = annual.update_policy(policy=annual.get_policy(request.user.school_id), actor=request.user, data=data)
        return Response(ResultPolicySerializer(policy).data)


class _AnnualBase(APIView):
    level = "view"

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("assessments", self.level)()]

    def scope(self, data):
        year = get_object_or_404(AcademicYear, pk=data["academic_year"])
        level = get_object_or_404(ClassLevel, pk=data["class_level"])
        return year, level


class AnnualOverviewView(_AnnualBase):
    @extend_schema(parameters=[OpenApiParameter("academic_year", str, required=True), OpenApiParameter("class_level", str, required=True)], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        ser = AnnualScopeSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        year, level = self.scope(ser.validated_data)
        return Response(annual.overview(academic_year=year, class_level=level))


class AnnualComputeView(_AnnualBase):
    level = "approve"

    @extend_schema(request=AnnualScopeSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        ser = AnnualScopeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        year, level = self.scope(ser.validated_data)
        n = annual.compute_annual_results(academic_year=year, class_level=level, actor=request.user)
        return Response({"rows": n, **annual.overview(academic_year=year, class_level=level)})


class PromotionDecisionView(_AnnualBase):
    level = "approve"

    @extend_schema(request=PromotionDecisionSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        ser = PromotionDecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        pupil = get_object_or_404(Pupil, pk=d["pupil"])
        year = get_object_or_404(AcademicYear, pk=d["academic_year"])
        obj = annual.record_decision(pupil=pupil, academic_year=year, decision=d["decision"], reason=d.get("reason", ""), actor=request.user)
        return Response({"decision": obj.decision, "reason": obj.reason})


class RemarksView(APIView):
    """Class teacher / head teacher comments and conduct for a class, one term."""

    def get_permissions(self):
        level = "view" if self.request.method == "GET" else "edit"
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("assessments", level)()]

    @extend_schema(parameters=[OpenApiParameter("term", str, required=True), OpenApiParameter("stream", str), OpenApiParameter("class_level", str)], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        term = get_object_or_404(Term, pk=request.query_params.get("term"))
        stream = get_object_or_404(Stream, pk=request.query_params["stream"]) if request.query_params.get("stream") else None
        level = get_object_or_404(ClassLevel, pk=request.query_params["class_level"]) if request.query_params.get("class_level") else None
        if not (stream or level):
            raise DjangoValidationError("Choose a class.")
        return Response({"next_term_begins": term.next_term_begins, "pupils": remarks_svc.list_remarks(term=term, stream=stream, class_level=level)})

    @extend_schema(request=RemarkSaveSerializer, responses=OpenApiTypes.OBJECT)
    def put(self, request):
        ser = RemarkSaveSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        pupil = get_object_or_404(Pupil, pk=d.pop("pupil"))
        term = get_object_or_404(Term, pk=d.pop("term"))
        r = remarks_svc.save_remark(pupil=pupil, term=term, actor=request.user, data=d)
        return Response({"class_teacher_comment": r.class_teacher_comment, "head_teacher_comment": r.head_teacher_comment, "conduct": r.conduct})


class CommentPhraseViewSet(_ApproveWrites, viewsets.ModelViewSet):
    serializer_class = CommentPhraseSerializer
    pagination_class = None

    def get_queryset(self):
        if self.action == "list":
            remarks_svc.ensure_default_phrases(self.request.user.school_id)
        qs = CommentPhrase.objects.all().order_by("role", "-min_average")
        role = self.request.query_params.get("role")
        return qs.filter(role=role) if role else qs

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)


class _AnalysisBase(APIView):
    """Read-only reports over one term and one class."""

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("assessments", "view")()]

    def scope(self, request):
        term = get_object_or_404(Term, pk=request.query_params.get("term"))
        stream = get_object_or_404(Stream, pk=request.query_params["stream"]) if request.query_params.get("stream") else None
        level = get_object_or_404(ClassLevel, pk=request.query_params["class_level"]) if request.query_params.get("class_level") else None
        if not (stream or level):
            raise DjangoValidationError("Choose a class.")
        label = stream.display_name if stream else level.name
        return term, stream, level, label


_ANALYSIS_PARAMS = [OpenApiParameter("term", str, required=True), OpenApiParameter("stream", str), OpenApiParameter("class_level", str)]


class ClassSheetView(_AnalysisBase):
    @extend_schema(parameters=_ANALYSIS_PARAMS, responses=OpenApiTypes.OBJECT)
    def get(self, request):
        term, stream, level, _ = self.scope(request)
        return Response({
            "sheet": analysis.class_sheet(term=term, stream=stream, class_level=level),
            "subjects": analysis.subject_analysis(term=term, stream=stream, class_level=level),
            "highlights": analysis.highlights(term=term, stream=stream, class_level=level),
        })


class AnalysisExportView(_AnalysisBase):
    @extend_schema(parameters=_ANALYSIS_PARAMS + [OpenApiParameter("fmt", str, enum=["xlsx", "pdf"])],
                   responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request):
        term, stream, level, label = self.scope(request)
        school = request.user.school
        if request.query_params.get("fmt") == "pdf":
            data = analysis.class_sheet_pdf(school=school, term=term, stream=stream, class_level=level, title=label)
            ctype, name = "application/pdf", "mark-sheet.pdf"
        else:
            data = analysis.build_workbook(term=term, stream=stream, class_level=level, title=f"{label} — {term.name}")
            ctype, name = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "results-analysis.xlsx"
        r = HttpResponse(data, content_type=ctype)
        r["Content-Disposition"] = f'attachment; filename="{name}"'
        r["Cache-Control"] = "private, no-store"
        return r


class TranscriptPdfView(_AnalysisBase):
    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, pupil_id):
        pupil = get_object_or_404(Pupil, pk=pupil_id)
        r = HttpResponse(analysis.transcript_pdf(school=request.user.school, pupil=pupil), content_type="application/pdf")
        r["Content-Disposition"] = 'attachment; filename="transcript.pdf"'
        r["Cache-Control"] = "private, no-store"
        return r
