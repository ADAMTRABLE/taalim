from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.tenancy.views import CampusViewSet, GradingBandViewSet, GradingScaleViewSet, MyFeaturesView, MySchoolView, SetupStatusView, SchoolViewSet

router = DefaultRouter()
router.register("campuses", CampusViewSet, basename="campus")
router.register("grading-scales", GradingScaleViewSet, basename="grading-scale")
router.register("grading-bands", GradingBandViewSet, basename="grading-band")
router.register("", SchoolViewSet, basename="school")

urlpatterns = [
    # Must come before the router's SchoolViewSet detail route
    # (`<pk>/`), otherwise DRF would try to parse "me" as a UUID pk.
    path("me/", MySchoolView.as_view(), name="my-school"),
    path("me/setup-status/", SetupStatusView.as_view(), name="setup-status"),
    path("me/features/", MyFeaturesView.as_view(), name="my-features"),
] + router.urls
