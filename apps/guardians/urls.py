from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.guardians.views import FeedbackListView, FeedbackReplyView, GuardianViewSet, ParentRequestViewSet, PupilGuardianViewSet

router = DefaultRouter()
router.register("pupil-links", PupilGuardianViewSet, basename="pupil-guardian")
router.register("requests", ParentRequestViewSet, basename="parent-request")
router.register("", GuardianViewSet, basename="guardian")

urlpatterns = [
    path("feedback/", FeedbackListView.as_view()),
    path("feedback/<uuid:pk>/reply/", FeedbackReplyView.as_view()),
] + router.urls
