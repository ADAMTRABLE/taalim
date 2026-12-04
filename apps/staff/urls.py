from rest_framework.routers import DefaultRouter

from apps.staff.views import StaffViewSet, TeacherAssignmentViewSet

router = DefaultRouter()
router.register("teacher-assignments", TeacherAssignmentViewSet, basename="teacher-assignment")
router.register("", StaffViewSet, basename="staff")

urlpatterns = router.urls
