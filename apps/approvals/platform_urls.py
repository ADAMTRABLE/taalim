from django.urls import path

from apps.approvals.views import SchoolSwitchesView

urlpatterns = [path("schools/<uuid:school_id>/switches/", SchoolSwitchesView.as_view(), name="platform-approval-switches")]
