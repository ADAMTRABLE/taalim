from django.urls import path

from apps.accounts import admin_views as v

urlpatterns = [
    path("users/", v.UserListView.as_view()),
    path("users/<uuid:pk>/", v.UserDetailView.as_view()),
    path("users/<uuid:pk>/reset-password/", v.UserResetPasswordView.as_view()),
    path("me/change-password/", v.ChangeOwnPasswordView.as_view()),
    path("roles/", v.RoleCatalogView.as_view()),
    path("custom-roles/", v.CustomRoleListView.as_view()),
    path("custom-roles/<uuid:pk>/", v.CustomRoleDetailView.as_view()),
    path("audit-log/", v.AuditLogView.as_view()),
    path("audit-log/xlsx/", v.AuditLogXlsxView.as_view()),
    path("settings/", v.SettingsView.as_view()),
]
