from rest_framework.routers import DefaultRouter

from apps.transport.views import PupilTransportAssignmentViewSet, TransportRouteViewSet

router = DefaultRouter()
router.register("assignments", PupilTransportAssignmentViewSet, basename="transport-assignment")
router.register("routes", TransportRouteViewSet, basename="transport-route")

urlpatterns = router.urls
