"""
Defensive reset of tenant context at request boundaries.

Note: this middleware does NOT set the tenant context — it can't. DRF's
JWT authentication runs inside APIView.dispatch(), which executes AFTER
regular Django middleware, so `request.user` isn't populated yet at
this point for API requests. Setting tenant context is instead done by
`apps.accounts.authentication.TenantScopedJWTAuthentication`, which
runs as part of DRF's authentication step and sets both the
contextvar and the DB session variable together (Part 9, layers 3+4).

What this middleware DOES do, and why it's still necessary:
  - clears any leftover tenant context at the START of every request
    (defensive — a threaded dev server reuses OS threads, and we never
    want request N+1 to accidentally inherit request N's tenant if
    something upstream throws before authentication runs)
  - clears it again at the END of every request/response, including on
    exceptions, so nothing lingers for the next request on that thread
"""

from __future__ import annotations

from apps.core.db import reset_db_session_tenant
from apps.core.tenant_context import clear_tenant_context


class TenantContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        clear_tenant_context()
        try:
            reset_db_session_tenant()
        except Exception:
            # No DB connection yet / DB unavailable — fine, nothing to reset.
            pass

        response = self.get_response(request)

        clear_tenant_context()
        try:
            reset_db_session_tenant()
        except Exception:
            pass

        return response
