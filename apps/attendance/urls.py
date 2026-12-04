from rest_framework.routers import DefaultRouter

from apps.attendance.views import PupilAttendanceViewSet

router = DefaultRouter()
router.register("", PupilAttendanceViewSet, basename="attendance")

urlpatterns = router.urls
