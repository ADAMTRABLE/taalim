from rest_framework.routers import DefaultRouter

from apps.pupils.views import AdmissionApplicationViewSet, EnrollmentViewSet, PupilViewSet, TransferViewSet

router = DefaultRouter()
router.register("admissions", AdmissionApplicationViewSet, basename="admission-application")
router.register("enrollments", EnrollmentViewSet, basename="enrollment")
router.register("transfers", TransferViewSet, basename="transfer")
router.register("", PupilViewSet, basename="pupil")

urlpatterns = router.urls
