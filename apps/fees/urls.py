from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.fees.views import BursaryViewSet, DiscountWaiverViewSet, FeeStatementPdfView, FeeStructureViewSet, InvoiceViewSet

router = DefaultRouter()
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("bursaries", BursaryViewSet, basename="bursary")
router.register("waivers", DiscountWaiverViewSet, basename="discount-waiver")
router.register("fee-structures", FeeStructureViewSet, basename="fee-structure")

urlpatterns = [path("statement/<uuid:pupil_id>/pdf/", FeeStatementPdfView.as_view(), name="fee-statement-pdf")] + router.urls
