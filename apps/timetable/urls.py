from rest_framework.routers import DefaultRouter

from apps.timetable.views import PeriodViewSet, TimetableSlotViewSet

router = DefaultRouter()
router.register("periods", PeriodViewSet, basename="period")
router.register("", TimetableSlotViewSet, basename="timetable-slot")

urlpatterns = router.urls
