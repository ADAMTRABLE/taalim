from rest_framework.routers import DefaultRouter

from apps.academics_structure.views import (
    AcademicYearViewSet,
    ClassLevelViewSet,
    ClassSubjectViewSet,
    StreamViewSet,
    SubjectViewSet,
    TermViewSet,
)

router = DefaultRouter()
router.register("academic-years", AcademicYearViewSet, basename="academic-year")
router.register("terms", TermViewSet, basename="term")
router.register("class-levels", ClassLevelViewSet, basename="class-level")
router.register("streams", StreamViewSet, basename="stream")
router.register("subjects", SubjectViewSet, basename="subject")
router.register("class-subjects", ClassSubjectViewSet, basename="class-subject")

urlpatterns = router.urls
