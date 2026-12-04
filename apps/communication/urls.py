from rest_framework.routers import DefaultRouter

from django.urls import path

from apps.communication.views import AnnouncementViewSet, CommunicationStatusView, HomeworkViewSet, MessageViewSet

router = DefaultRouter()
router.register("announcements", AnnouncementViewSet, basename="announcement")
router.register("homework", HomeworkViewSet, basename="homework")
router.register("messages", MessageViewSet, basename="message")

urlpatterns = [path("status/", CommunicationStatusView.as_view(), name="communication-status"), *router.urls]
