from rest_framework import serializers as drf_serializers
from django.db.models import Q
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
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.views import APIView

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.assessments import analysis
from apps.assessments import remarks as remarks_svc
from apps.assessments import annual, flow, marks_import, moderation, report_layouts, reports, reports_render, schemes
from apps.assessments.entry_rules import EntryScope, OWN, ON_BEHALF
from apps.pupils.models import Pupil
from apps.assessments.models import Assessment, AssessmentScore, AssessmentType, CommentPhrase, ExamSession, ExamSetType, ReportCard, ReportLayout, ResultScheme, ScoreHistory, TermResult
from apps.assessments.serializers import (
    AdvanceSessionSerializer,
    ApplyGradingPresetSerializer,
    GeneratePapersSerializer,
    ReportLayoutSerializer,
    ReportRequestSerializer,
    SheetActionSerializer,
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
    ExamSetTypeSerializer,
    ResultSchemeSerializer,
    scheme_row,
)
from apps.assessments.pdf import render_report_card
from apps.approvals import services as approvals
from apps.assessments.services import _REOPENS, advance_session, compute_term_results_for_group, enter_scores, publish_report_cards
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.pupils.models import Pupil


class AssessmentViewSet(viewsets.ModelViewSet):
    module = "assessments"
    serializer_class = AssessmentSerializer
    filterset_fields = ["term", "subject", "class_level", "stream", "assessment_type"]

    def _entry_scope(self):
        if not hasattr(self, "_scope_cache"):
            self._scope_cache = EntryScope(self.request.user)
        return self._scope_cache

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if getattr(self, "request", None) is not None and self.request.user.is_authenticated:
            context["entry_scope"] = self._entry_scope()
        return context

    def get_queryset(self):
        qs = Assessment.objects.all()
        if self.request.user.is_authenticated:
            scope = self._entry_scope()
            if scope.restricted:
                # A subject teacher sees only their own subjects; a class teacher also every subject of their class.
                qs = scope.visible(qs)
        stream_id = self.request.query_params.get("for_stream")
        if stream_id:
            # A paper made for the whole class applies to each of its streams, so a stream sees both kinds.
            qs = qs.filter(Q(stream_id=stream_id) | Q(stream__isnull=True, class_level_id__in=Stream.objects.filter(id=stream_id).values("class_level_id")))
        return qs

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
            "enter_score": "edit", "scores": "view", "marks_template": "edit", "import_marks": "edit",
            "moderation": "approve", "history": "view", "submit": "edit", "unsubmit": "edit",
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

    @extend_schema(request=SheetActionSerializer, responses=AssessmentSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        """Hand in this mark sheet. Every pupil needs a mark, or to be marked absent or excused."""
        ser = SheetActionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sheet = flow.submit_sheet(assessment=self.get_object(), actor=request.user, reason=ser.validated_data.get("reason", ""))
        return Response(AssessmentSerializer(sheet, context=self.get_serializer_context()).data)

    @extend_schema(request=SheetActionSerializer, responses=AssessmentSerializer)
    @action(detail=True, methods=["post"])
    def unsubmit(self, request, pk=None):
        """Take a handed-in sheet back to correct it."""
        ser = SheetActionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sheet = flow.unsubmit_sheet(assessment=self.get_object(), actor=request.user, reason=ser.validated_data.get("reason", ""))
        return Response(AssessmentSerializer(sheet, context=self.get_serializer_context()).data)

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

        outcome = _dj(lambda: approvals.submit(
            actor=request.user, key="assessments.publish_report_cards",
            payload={"term": str(term.id), "stream": str(stream.id) if stream else None, "class_level": str(class_level.id) if class_level else None,
                     "allow_incomplete": bool(data.get("allow_incomplete", False)), "layout": str(data["layout"]) if data.get("layout") else None},
            summary=f"Publish report cards: {term.name}, {stream.name if stream else class_level.name}"))
        if not outcome.executed and outcome.request is not None and outcome.request.status == "pending":
            return Response(outcome.payload(), status=status.HTTP_202_ACCEPTED)  # waiting for the chain
        return Response(ReportCardSerializer(outcome.result, many=True).data, status=status.HTTP_201_CREATED)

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
        session = self.get_object()
        to, reason = ser.validated_data["to"], ser.validated_data.get("reason", "")
        if (session.status, to) in _REOPENS:  # going backwards is the sensitive move: it may need approval
            outcome = _dj(lambda: approvals.submit(
                actor=request.user, key="assessments.reopen_session", payload={"session": str(session.id), "to": to, "reason": reason},
                summary=f"Reopen “{session.name}” ({session.term.name}): {reason[:120]}"))
            if outcome.request is not None and outcome.request.status == "pending":
                return Response(outcome.payload(), status=status.HTTP_202_ACCEPTED)
            session.refresh_from_db()
            return Response(ExamSessionSerializer(session).data)
        session = advance_session(session=session, to=to, actor=request.user, reason=reason, allow_incomplete=ser.validated_data.get("allow_incomplete", False))
        return Response(ExamSessionSerializer(session).data)

    @extend_schema(request=GeneratePapersSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="generate-papers")
    def generate_papers(self, request, pk=None):
        """Create one paper per subject for each chosen class level, so teachers do not create exam papers one by one."""
        session = self.get_object()
        ser = GeneratePapersSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        levels = list(ClassLevel.objects.filter(id__in=ser.validated_data["class_levels"]))
        if len(levels) != len(set(ser.validated_data["class_levels"])):
            return Response({"class_levels": "One of the class levels does not exist."}, status=400)
        subjects = list(Subject.objects.filter(id__in=ser.validated_data.get("subjects", []))) or None
        return Response(flow.generate_papers(session=session, class_levels=levels, subjects=subjects,
                                             max_score=ser.validated_data["max_score"], actor=request.user), status=status.HTTP_201_CREATED)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], pagination_class=None)
    def readiness(self, request, pk=None):
        """Which mark sheets of this exam event are handed in, and which are still waiting."""
        return Response(flow.session_readiness(self.get_object()))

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
        outcome = _dj(lambda: approvals.submit(
            actor=request.user, key="assessments.promotion_decision",
            payload={"pupil": str(pupil.id), "academic_year": str(year.id), "decision": d["decision"], "reason": d.get("reason", "")},
            summary=f"{pupil.full_name}: {d['decision']} ({year.name})"))
        if outcome.request is not None and outcome.request.status == "pending":
            return Response(outcome.payload(), status=status.HTTP_202_ACCEPTED)
        obj = outcome.result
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


# ---- re-mark requests ----
from apps.assessments import remark_requests as rr  # noqa: E402
from apps.assessments.models import RemarkRequest  # noqa: E402


class RemarkRequestCreateSerializer(drf_serializers.Serializer):
    assessment = drf_serializers.UUIDField()
    pupil = drf_serializers.UUIDField()
    new_score = drf_serializers.DecimalField(max_digits=6, decimal_places=2)
    reason = drf_serializers.CharField()


class RemarkDecisionSerializer(drf_serializers.Serializer):
    approve = drf_serializers.BooleanField()
    note = drf_serializers.CharField(required=False, allow_blank=True, default="")


def _dj(fn):
    from django.core.exceptions import ValidationError as DV
    try:
        return fn()
    except DV as e:
        raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})


class RemarkRequestListView(APIView):
    permission_classes = [IsAuthenticatedWithSchool, HasModulePermission.for_("assessments", "view")]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        qs = RemarkRequest.objects.select_related("assessment__subject", "assessment__term", "pupil", "requested_by", "decided_by")
        if request.user.role not in ("school_admin", "head_teacher"):
            qs = qs.filter(requested_by=request.user)
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return Response([rr.row(r) for r in qs[:300]])

    @extend_schema(request=RemarkRequestCreateSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        s = RemarkRequestCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        a = get_object_or_404(Assessment, id=d["assessment"])
        p = get_object_or_404(Pupil, id=d["pupil"])
        r = _dj(lambda: rr.request_remark(actor=request.user, assessment=a, pupil=p, new_score=d["new_score"], reason=d["reason"]))
        return Response(rr.row(RemarkRequest.objects.select_related("assessment__subject", "assessment__term", "pupil", "requested_by", "decided_by").get(pk=r.pk)), status=201)


class RemarkRequestDecideView(APIView):
    permission_classes = [IsAuthenticatedWithSchool, HasModulePermission.for_("assessments", "approve")]

    @extend_schema(request=RemarkDecisionSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        s = RemarkDecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        req = get_object_or_404(RemarkRequest, pk=pk)
        _dj(lambda: rr.decide(actor=request.user, req=req, approve=s.validated_data["approve"], note=s.validated_data["note"]))
        req = RemarkRequest.objects.select_related("assessment__subject", "assessment__term", "pupil", "requested_by", "decided_by").get(pk=req.pk)
        return Response(rr.row(req))


# ---------- exam sets and result schemes (school setup) ----------

class _SetupWrites:
    """Anyone who can see assessments may read the setup; changing it needs academics_structure.edit (director of studies, administrator)."""

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticatedWithSchool(), HasModulePermission.for_("assessments", "view")()]
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("academics_structure", "edit")()]


class ExamSetTypeViewSet(_SetupWrites, viewsets.ModelViewSet):
    serializer_class = ExamSetTypeSerializer
    pagination_class = None

    def get_queryset(self):
        return ExamSetType.objects.all()

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        if obj.sessions.exists() or obj.scheme_components.exists():
            raise DjangoValidationError("This exam set is used by sessions or a result scheme. Switch it off instead of deleting it.")
        return super().destroy(request, *args, **kwargs)


class ResultSchemeListView(APIView):
    permission_classes = [IsAuthenticatedWithSchool]

    def get_permissions(self):
        return _SetupWrites.get_permissions(self)

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response([scheme_row(s) for s in ResultScheme.objects.select_related("class_level")])

    @extend_schema(request=ResultSchemeSerializer, responses={201: dict})
    def post(self, request):
        ser = ResultSchemeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        scheme = _save_scheme(request, None, ser.validated_data)
        return Response(scheme_row(scheme), status=201)


class ResultSchemeDetailView(APIView):
    permission_classes = [IsAuthenticatedWithSchool]

    def get_permissions(self):
        return _SetupWrites.get_permissions(self)

    @extend_schema(request=ResultSchemeSerializer, responses={200: dict})
    def put(self, request, pk):
        scheme = get_object_or_404(ResultScheme, pk=pk)
        ser = ResultSchemeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(scheme_row(_save_scheme(request, scheme, ser.validated_data)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        scheme = get_object_or_404(ResultScheme, pk=pk)
        if scheme.term_results.exists():
            raise drf_serializers.ValidationError({"detail": "Results were built with this scheme. Switch it off and add a new one instead of deleting it."})
        scheme.delete()
        return Response(status=204)


def _save_scheme(request, scheme, d):
    level = None
    if d.get("class_level"):
        level = get_object_or_404(ClassLevel, pk=d["class_level"])
    return _dj(lambda: schemes.save_scheme(
        actor=request.user, scheme=scheme, name=d["name"], class_level=level, effective_from=d.get("effective_from"), method=d["method"],
        best_n=d.get("best_n"), missing_rule=d["missing_rule"], is_active=d["is_active"], components=d["components"]))


class SetupStatusView(APIView):
    """`GET /assessments/setup-status/` — where the school stands on components, result scheme and grading per class level."""
    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(flow.setup_status(school_id=request.user.school_id))


class GradingPresetsView(_SetupWrites, APIView):
    """`POST /assessments/grading-presets/` — give class levels their own grading scale from a starter preset."""

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response([{"key": k, "label": v["label"], "bands": [{"min": lo, "max": hi, "grade": g, "points": p} for lo, hi, g, p in v["bands"]]}
                         for k, v in flow.GRADING_PRESETS.items()])

    @extend_schema(request=ApplyGradingPresetSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        ser = ApplyGradingPresetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ids = set(ser.validated_data["class_levels"])
        levels = list(ClassLevel.objects.filter(id__in=ids))
        if len(levels) != len(ids):
            return Response({"class_levels": "One of the class levels does not exist."}, status=400)
        return Response(flow.apply_grading_preset(preset=ser.validated_data["preset"], class_levels=levels,
                                                  replace=ser.validated_data["replace"], actor=request.user), status=201)


class MyScopeView(APIView):
    """
    `GET /assessments/my-scope/` — which classes and subjects this person may enter marks for.

    A subject teacher gets only the subjects assigned to them (basis "own"). A class teacher also gets every other
    subject of their own class (basis "on_behalf": a reason is asked for each). Head teachers, administrators and the
    Director of Studies are not restricted: `restricted` is false and they choose freely; each sheet then says how they
    may enter on it (`entry_basis`).
    """
    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        scope = EntryScope(request.user)
        if not scope.restricted:
            return Response({"restricted": False, "rows": []})
        term_id = request.query_params.get("term")
        rows, seen = [], set()

        def add(a, subject, level, stream, basis):
            key = (str(subject.id), str(stream.id if stream else level.id))
            if key in seen:
                return
            seen.add(key)
            rows.append({"term": str(a.term_id), "subject": str(subject.id), "subject_name": subject.name, "class_level": str(level.id),
                         "stream": str(stream.id) if stream else None, "label": stream.label if stream else level.name, "basis": basis})

        own = [a for a in scope.assignments if not term_id or str(a.term_id) == term_id]
        for a in own:
            add(a, a.subject, a.stream.class_level if a.stream_id else a.class_level, a.stream if a.stream_id else None, OWN)
        for a in own:
            if not a.is_class_teacher:
                continue
            level = a.stream.class_level if a.stream_id else a.class_level
            for row in ClassSubject.objects.filter(class_level=level, academic_year=a.term.academic_year).select_related("subject"):
                add(a, row.subject, level, a.stream if a.stream_id else None, ON_BEHALF)
        rows.sort(key=lambda r: (r["label"], r["subject_name"]))
        return Response({"restricted": True, "rows": rows})


class ReportLayoutViewSet(_SetupWrites, viewsets.ModelViewSet):
    """Saved report layouts: which exam sets and figures a printed report shows, and in what order. Deactivate rather than delete."""
    serializer_class = ReportLayoutSerializer
    pagination_class = None
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        return ReportLayout.objects.all()

    def _save(self, serializer, instance=None):
        d = serializer.validated_data
        get = lambda k, default=None: d.get(k, getattr(instance, k, default) if instance else default)
        try:
            return report_layouts.save_layout(actor=self.request.user, layout=instance, name=get("name"), kind=get("kind", "custom"), set_types=get("set_types", []),
                                              fields=get("fields", {}), column_order=get("column_order", []), is_active=get("is_active", True))
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(self.get_serializer(self._save(ser)).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        ser = self.get_serializer(instance, data=request.data, partial=kwargs.get("partial", False))
        ser.is_valid(raise_exception=True)
        return Response(self.get_serializer(self._save(ser, instance)).data)

    @extend_schema(request=None, responses=ReportLayoutSerializer(many=True))
    @action(detail=False, methods=["post"])
    def starters(self, request):
        """Make the four starter layouts (Individual Examination Report, Visitation Day Report, Term Report Card, Examination Broadsheet). Existing ones are left alone."""
        made = report_layouts.create_starters(actor=request.user)
        return Response(ReportLayoutSerializer(made, many=True).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], pagination_class=None)
    def options(self, request):
        """The figures and column blocks a layout can use, and the exam sets of the school."""
        return Response({"fields": [{"key": k, "label": v} for k, v in report_layouts.FIELDS.items()],
                         "blocks": [{"key": k, "label": v} for k, v in report_layouts.BLOCKS.items()],
                         "kinds": [{"key": k, "label": v} for k, v in ReportLayout.Kind.choices],
                         "set_types": [{"id": str(t.id), "name": t.name, "kind": t.kind} for t in ExamSetType.objects.filter(is_active=True).order_by("sequence", "name")]})


class ResultsReportView(APIView):
    """
    `GET /assessments/reports/` — one results report as JSON (the preview), PDF or Excel. All three come from the same table, built from
    the same results engine as the term result and the report card.
    """
    permission_classes = [IsAuthenticatedWithSchool, HasModulePermission.for_("assessments", "view")]

    @extend_schema(parameters=[OpenApiParameter(n, OpenApiTypes.STR) for n in ("view", "scope", "term", "pupil", "stream", "class_level", "set_type", "subject", "layout", "output")], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        ser = ReportRequestSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        term = get_object_or_404(Term, id=d["term"])
        pupil = get_object_or_404(Pupil, id=d["pupil"]) if d.get("pupil") else None
        stream = get_object_or_404(Stream, id=d["stream"]) if d.get("stream") else None
        level = get_object_or_404(ClassLevel, id=d["class_level"]) if d.get("class_level") else (stream.class_level if stream else None)
        set_type = get_object_or_404(ExamSetType, id=d["set_type"]) if d.get("set_type") else None
        subject = get_object_or_404(Subject, id=d["subject"]) if d.get("subject") else None
        layout = get_object_or_404(ReportLayout, id=d["layout"]) if d.get("layout") else None
        self._authorise(request.user, d["scope"], term, pupil, stream, level)
        try:
            table = reports.build(view=d["view"], scope=d["scope"], term=term, pupil=pupil, stream=stream, class_level=level, set_type=set_type, subject=subject, layout=layout)
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})
        fmt = d["output"]
        if fmt == "json":
            return Response(table)
        school = request.user.school
        name = "".join(c if c.isalnum() else "-" for c in table["title"]).strip("-").lower()[:60]
        if fmt == "pdf":
            resp = HttpResponse(reports_render.build_pdf(school=school, table=table), content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
            return resp
        resp = HttpResponse(reports_render.build_xlsx(school=school, table=table), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
        return resp

    @staticmethod
    def _authorise(user, scope, term, pupil, stream, level):
        """The whole class stream by stream is for academic administrators. A class teacher prints their own class or stream."""
        from apps.assessments.entry_rules import EntryScope

        scope_rules = EntryScope(user)
        if scope_rules.is_admin or not scope_rules.restricted:
            if scope == "consolidated" and not scope_rules.is_admin:
                raise PermissionDenied("The consolidated class report is for the head teacher, the Director of Studies and administrators.")
            return
        if scope == "consolidated":
            raise PermissionDenied("The consolidated class report is for the head teacher, the Director of Studies and administrators.")
        if pupil is not None:
            from apps.pupils.models import Enrollment

            e = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).first()
            stream, level = (e.stream if e else None), (e.class_level if e else None)
        mine = [a for a in scope_rules.assignments if a.is_class_teacher and a.term_id == term.id]
        if not any((stream and a.stream_id == stream.id) or (a.stream_id is None and level and a.class_level_id == level.id) or (a.stream_id and level and a.stream.class_level_id == level.id and not stream) for a in mine):
            raise PermissionDenied("You can print results for the class or stream you are class teacher of.")
