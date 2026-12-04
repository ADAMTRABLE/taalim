from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.imports.views import ImportBatchViewSet, ImportTemplateView

router = DefaultRouter()
router.register("", ImportBatchViewSet, basename="import-batch")

urlpatterns = [
    path("templates/<str:entity_type>/", ImportTemplateView.as_view(), name="import-template"),
] + router.urls
