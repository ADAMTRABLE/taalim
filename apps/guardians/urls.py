from rest_framework.routers import DefaultRouter

from apps.guardians.views import GuardianViewSet, ParentRequestViewSet, PupilGuardianViewSet

router = DefaultRouter()
router.register("pupil-links", PupilGuardianViewSet, basename="pupil-guardian")
router.register("requests", ParentRequestViewSet, basename="parent-request")
router.register("", GuardianViewSet, basename="guardian")

urlpatterns = router.urls
