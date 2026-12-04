from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.payments import finance_views as v

router = DefaultRouter()
router.register("refunds", v.RefundViewSet, basename="refund")

urlpatterns = [
    path("cash-up/", v.CashUpSummaryView.as_view()),
    path("cash-up/close/", v.CloseDayView.as_view()),
    path("cash-up/reopen/", v.ReopenDayView.as_view()),
    path("cash-up/history/", v.CashUpHistoryView.as_view()),
    path("cash-up/pdf/", v.CashUpPdfView.as_view()),
    path("cash-up/xlsx/", v.CashUpXlsxView.as_view()),
    path("collections/", v.CollectionsReportView.as_view()),
    path("collections/xlsx/", v.CollectionsXlsxView.as_view()),
    path("collections/pdf/", v.CollectionsPdfView.as_view()),
    path("arrears/", v.ArrearsReportView.as_view()),
    path("arrears/xlsx/", v.ArrearsXlsxView.as_view()),
    path("arrears/pdf/", v.ArrearsPdfView.as_view()),
    path("refundable-payments/", v.RefundablePaymentsView.as_view()),
    path("carry-forward/", v.CarryForwardView.as_view()),
    path("opening-balance/", v.OpeningBalanceView.as_view()),
] + router.urls
