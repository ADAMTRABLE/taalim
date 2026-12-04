from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.payments.views import MobileMoneyWebhookView, PaymentViewSet

router = DefaultRouter()
router.register("", PaymentViewSet, basename="payment")

urlpatterns = [
    path("webhooks/mobile-money/<str:school_short_code>/", MobileMoneyWebhookView.as_view(), name="mobile-money-webhook"),
] + router.urls
