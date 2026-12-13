from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.views import TenantScopedTokenObtainPairView

def healthz(_request):
    """Render's health check. Deliberately touches nothing (no DB, no auth) so it answers instantly."""
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    # Django Admin is platform-engineering-only per Part 10 — never exposed
    # to schools. Restrict at the infrastructure layer (VPN/IP allowlist)
    # in production; this URL is unauthenticated-reachable in dev only.
      path("django-admin/", admin.site.urls),
       path("api/v1/auth/login/", TenantScopedTokenObtainPairView.as_view(), name="token_obtain_pair"),
       path("api/v1/auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
       path("api/v1/schools/", include("apps.tenancy.urls")),
       path("api/v1/academics/", include("apps.academics_structure.urls")),
       path("api/v1/staff/", include("apps.staff.urls")),
       path("api/v1/pupils/", include("apps.pupils.urls")),
       path("api/v1/guardians/", include("apps.guardians.urls")),
       path("api/v1/parent/", include("apps.parent_portal.urls")),
       path("api/v1/timetable/", include("apps.timetable.urls")),
       path("api/v1/assessments/", include("apps.assessments.urls")),
       path("api/v1/attendance/", include("apps.attendance.urls")),
       path("api/v1/fees/", include("apps.fees.urls")),
       path("api/v1/payments/", include("apps.payments.urls")),
       path("api/v1/reports/", include("apps.reporting.urls")),
       path("api/v1/admin/", include("apps.accounts.admin_urls")),
       path("api/v1/finance/", include("apps.payments.finance_urls")),
       path("api/v1/communication/", include("apps.communication.urls")),
       path("api/v1/imports/", include("apps.imports.urls")),
       path("api/v1/welfare/", include("apps.welfare.urls")),
       path("api/v1/documents/", include("apps.documents.urls")),
       path("api/v1/branding/", include("apps.branding.urls")),
       path("api/v1/transport/", include("apps.transport.urls")),
       path("api/v1/library/", include("apps.library.urls")),
       path("api/v1/inventory/", include("apps.inventory.urls")),
       path("api/v1/platform/", include("apps.core.platform_urls")),
       path("api/v1/platform/approvals/", include("apps.approvals.platform_urls")),
       path("api/v1/approvals/", include("apps.approvals.urls")),
       path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
       path(
           "api/v1/docs/",
           SpectacularSwaggerView.as_view(url_name="schema"),
           name="swagger-ui",
       ),
]
