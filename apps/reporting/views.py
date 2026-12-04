import datetime

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics_structure.models import ClassLevel, Stream, Subject, Term
from apps.pupils.models import Pupil
from apps.reporting import selectors
from apps.reporting import serializers as rs
from apps.reporting.permissions import (
    ACADEMIC_REPORT_ROLES,
    ADMIN_REPORT_ROLES,
    ATTENDANCE_REPORT_ROLES,
    FINANCE_REPORT_ROLES,
    HasReportCategoryAccess,
)


def _parse_date(value):
    return datetime.date.fromisoformat(value) if value else None


class _ReportView(APIView):
    allowed_roles: set[str] = set()

    def get_permissions(self):
        return [HasReportCategoryAccess.for_(self.allowed_roles)()]

    def _term(self, request):
        return get_object_or_404(Term, id=request.query_params["term"])

    def _stream_and_class_level(self, request):
        stream = get_object_or_404(Stream, id=request.query_params["stream"]) if request.query_params.get("stream") else None
        class_level = (
            get_object_or_404(ClassLevel, id=request.query_params["class_level"])
            if request.query_params.get("class_level") else None
        )
        return stream, class_level


# ------------------------------------------------------------------
# Academic
# ------------------------------------------------------------------


class ClassResultsReportView(_ReportView):
    allowed_roles = ACADEMIC_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("term", str, required=True, description="term id"), OpenApiParameter("stream", str, required=False, description="stream id"), OpenApiParameter("class_level", str, required=False, description="class level id")], responses=rs.ClassResultRowSerializer(many=True), filters=False)
    def get(self, request):
        term = self._term(request)
        stream, class_level = self._stream_and_class_level(request)
        return Response(selectors.class_results_report(term=term, stream=stream, class_level=class_level))


class SubjectPerformanceReportView(_ReportView):
    allowed_roles = ACADEMIC_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("term", str, required=True, description="term id"), OpenApiParameter("subject", str, required=True, description="subject id")], responses=rs.SubjectPerformanceSerializer, filters=False)
    def get(self, request):
        term = self._term(request)
        subject = get_object_or_404(Subject, id=request.query_params["subject"])
        return Response(selectors.subject_performance_report(term=term, subject=subject))


class PupilPerformanceReportView(_ReportView):
    allowed_roles = ACADEMIC_REPORT_ROLES

    @extend_schema(responses=rs.PupilPerformanceRowSerializer(many=True), filters=False)
    def get(self, request, pupil_id):
        pupil = get_object_or_404(Pupil, id=pupil_id)
        return Response(selectors.individual_pupil_performance_report(pupil=pupil))


# ------------------------------------------------------------------
# Attendance
# ------------------------------------------------------------------


class DailyAttendanceReportView(_ReportView):
    allowed_roles = ATTENDANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("date", str, required=True, description="YYYY-MM-DD"), OpenApiParameter("stream", str, required=False, description="stream id"), OpenApiParameter("class_level", str, required=False, description="class level id")], responses=rs.DailyAttendanceSerializer, filters=False)
    def get(self, request):
        date = _parse_date(request.query_params["date"])
        stream, class_level = self._stream_and_class_level(request)
        return Response(selectors.daily_attendance_report(date=date, stream=stream, class_level=class_level))


class AttendanceSummaryReportView(_ReportView):
    allowed_roles = ATTENDANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("start_date", str, required=True, description="YYYY-MM-DD"), OpenApiParameter("end_date", str, required=True, description="YYYY-MM-DD"), OpenApiParameter("stream", str, required=False, description="stream id"), OpenApiParameter("class_level", str, required=False, description="class level id")], responses=rs.AttendanceSummaryRowSerializer(many=True), filters=False)
    def get(self, request):
        start_date = _parse_date(request.query_params["start_date"])
        end_date = _parse_date(request.query_params["end_date"])
        stream, class_level = self._stream_and_class_level(request)
        return Response(
            selectors.attendance_summary_report(start_date=start_date, end_date=end_date, stream=stream, class_level=class_level)
        )


# ------------------------------------------------------------------
# Finance
# ------------------------------------------------------------------


class FeeCollectionReportView(_ReportView):
    allowed_roles = FINANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("term", str, required=True, description="term id")], responses=rs.FeeCollectionSerializer, filters=False)
    def get(self, request):
        return Response(selectors.fee_collection_report(term=self._term(request)))


class OutstandingFeesReportView(_ReportView):
    allowed_roles = FINANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("term", str, required=False, description="term id (optional)")], responses=rs.OutstandingFeeRowSerializer(many=True), filters=False)
    def get(self, request):
        term = self._term(request) if request.query_params.get("term") else None
        return Response(selectors.outstanding_fees_report(term=term))


class PaymentHistoryReportView(_ReportView):
    allowed_roles = FINANCE_REPORT_ROLES

    @extend_schema(responses=rs.PaymentHistoryRowSerializer(many=True), filters=False)
    def get(self, request, pupil_id):
        pupil = get_object_or_404(Pupil, id=pupil_id)
        return Response(selectors.payment_history_report(pupil=pupil))


class DailyCollectionsReportView(_ReportView):
    allowed_roles = FINANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("date", str, required=True, description="YYYY-MM-DD")], responses=rs.DailyCollectionsSerializer, filters=False)
    def get(self, request):
        date = _parse_date(request.query_params["date"])
        return Response(selectors.daily_collections_report(date=date))


class PaymentMethodBreakdownReportView(_ReportView):
    allowed_roles = FINANCE_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("term", str, required=True, description="term id")], responses=rs.PaymentMethodRowSerializer(many=True), filters=False)
    def get(self, request):
        return Response(selectors.payment_method_breakdown_report(term=self._term(request)))


# ------------------------------------------------------------------
# Administration
# ------------------------------------------------------------------


class PupilRegisterReportView(_ReportView):
    allowed_roles = ADMIN_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("stream", str, required=False, description="stream id"), OpenApiParameter("class_level", str, required=False, description="class level id")], responses=rs.PupilRegisterRowSerializer(many=True), filters=False)
    def get(self, request):
        stream, class_level = self._stream_and_class_level(request)
        return Response(selectors.pupil_register_report(class_level=class_level, stream=stream))


class StaffRegisterReportView(_ReportView):
    allowed_roles = ADMIN_REPORT_ROLES

    @extend_schema(responses=rs.StaffRegisterRowSerializer(many=True), filters=False)
    def get(self, request):
        return Response(selectors.staff_register_report())


class TransfersReportView(_ReportView):
    allowed_roles = ADMIN_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("start_date", str, required=False, description="YYYY-MM-DD"), OpenApiParameter("end_date", str, required=False, description="YYYY-MM-DD")], responses=rs.TransferRowSerializer(many=True), filters=False)
    def get(self, request):
        return Response(
            selectors.transfers_report(
                start_date=_parse_date(request.query_params.get("start_date")),
                end_date=_parse_date(request.query_params.get("end_date")),
            )
        )


class AdmissionsReportView(_ReportView):
    allowed_roles = ADMIN_REPORT_ROLES

    @extend_schema(parameters=[OpenApiParameter("status", str, required=False, description="application status")], responses=rs.AdmissionRowSerializer(many=True), filters=False)
    def get(self, request):
        return Response(selectors.admissions_report(status=request.query_params.get("status")))
