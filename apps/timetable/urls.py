from rest_framework.routers import DefaultRouter

from apps.timetable.views import TimetableSlotViewSet

router = DefaultRouter()
router.register("", TimetableSlotViewSet, basename="timetable-slot")

urlpatterns = router.urls
