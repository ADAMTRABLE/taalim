from rest_framework.routers import DefaultRouter

from apps.welfare.views import DisciplineRecordViewSet, MedicalRecordViewSet

router = DefaultRouter()
router.register("discipline", DisciplineRecordViewSet, basename="discipline-record")
router.register("medical", MedicalRecordViewSet, basename="medical-record")

urlpatterns = router.urls
