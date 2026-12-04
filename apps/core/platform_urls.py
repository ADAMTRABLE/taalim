from django.urls import path

from apps.core.platform_views import BuiltinRoleView, PermissionCatalogView, PlatformRoleDetailView, PlatformRoleListView, OpenSchoolView

urlpatterns = [
    path("permissions/", PermissionCatalogView.as_view(), name="platform-permissions"),
    path("roles/builtin/<str:role>/", BuiltinRoleView.as_view(), name="platform-builtin-role"),
    path("roles/", PlatformRoleListView.as_view(), name="platform-roles"),
    path("roles/<uuid:pk>/", PlatformRoleDetailView.as_view(), name="platform-role-detail"),
    path("schools/<uuid:school_id>/open/", OpenSchoolView.as_view(), name="platform-open-school"),
]
