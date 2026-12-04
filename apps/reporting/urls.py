from django.urls import path

from apps.reporting.views import (
    AdmissionsReportView,
    AttendanceSummaryReportView,
    ClassResultsReportView,
    DailyAttendanceReportView,
    DailyCollectionsReportView,
    FeeCollectionReportView,
    OutstandingFeesReportView,
    PaymentHistoryReportView,
    PaymentMethodBreakdownReportView,
    PupilPerformanceReportView,
    PupilRegisterReportView,
    StaffRegisterReportView,
    SubjectPerformanceReportView,
    TransfersReportView,
)

urlpatterns = [
    # Academic
    path("academic/class-results/", ClassResultsReportView.as_view(), name="report-class-results"),
    path("academic/subject-performance/", SubjectPerformanceReportView.as_view(), name="report-subject-performance"),
    path("academic/pupils/<uuid:pupil_id>/performance/", PupilPerformanceReportView.as_view(), name="report-pupil-performance"),
    # Attendance
    path("attendance/daily/", DailyAttendanceReportView.as_view(), name="report-daily-attendance"),
    path("attendance/summary/", AttendanceSummaryReportView.as_view(), name="report-attendance-summary"),
    # Finance
    path("finance/collection-summary/", FeeCollectionReportView.as_view(), name="report-fee-collection"),
    path("finance/outstanding/", OutstandingFeesReportView.as_view(), name="report-outstanding-fees"),
    path("finance/pupils/<uuid:pupil_id>/payment-history/", PaymentHistoryReportView.as_view(), name="report-payment-history"),
    path("finance/daily-collections/", DailyCollectionsReportView.as_view(), name="report-daily-collections"),
    path("finance/payment-methods/", PaymentMethodBreakdownReportView.as_view(), name="report-payment-methods"),
    # Administration
    path("admin/pupil-register/", PupilRegisterReportView.as_view(), name="report-pupil-register"),
    path("admin/staff-register/", StaffRegisterReportView.as_view(), name="report-staff-register"),
    path("admin/transfers/", TransfersReportView.as_view(), name="report-transfers"),
    path("admin/admissions/", AdmissionsReportView.as_view(), name="report-admissions"),
]
