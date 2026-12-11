"""
Part 9, layers 3+4: "the tenant context is resolved once per request
... and attached to the request object" / "a JWT issued to a user is
scoped to that one school's context."

This subclass is the ONLY place `school_id` is read from a JWT and
turned into live tenant context (both the request-local contextvar and
the PostgreSQL session variable RLS policies check). It deliberately
ignores any school/tenant identifier that might appear elsewhere in the
request (headers, query params, body) — trusting only the token's own
`school_id` claim, itself set at login from the authenticated user's
own account (see serializers.TenantScopedTokenObtainPairSerializer).

IMPORTANT ordering detail: tenant context must be set BEFORE the user
row is fetched from the database, not after — `JWTAuthentication`
fetches the user via `get_user(validated_token)`, and that fetch is
itself subject to Row-Level Security on `accounts_useraccount` (Part 9
applies RLS uniformly, including to the user table). So this overrides
`get_user()` specifically, rather than wrapping `authenticate()`, to
guarantee the RLS session variable is live before that query runs.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import mark_platform_admin_context, set_current_school_id


class TenantScopedJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        acting_school_id = validated_token.get("acting_school_id")
        if acting_school_id:
            return self._get_acting_platform_admin(validated_token, acting_school_id)

        school_id = validated_token.get("school_id")
        set_current_school_id(school_id)
        sync_db_session_tenant(school_id)
        user = super().get_user(validated_token)
        if school_id and not user.is_platform_super_admin:
            self._require_school_open(school_id)
        return user

    @staticmethod
    def _require_school_open(school_id):
        """A school the platform has suspended or archived stops working at once, not when tokens expire."""
        from apps.tenancy.models import School

        school_status = School.objects.filter(id=school_id).values_list("status", flat=True).first()
        if school_status and school_status != School.Status.ACTIVE:
            raise AuthenticationFailed("This school's account is not active. Please contact the platform administrator.", code="school_inactive")

    def _get_acting_platform_admin(self, validated_token, acting_school_id):
        # Imported here: apps.tenancy imports from apps.accounts, so a module-level import would be circular.
        from apps.tenancy.models import School

        # Platform-admin rows are only visible while no tenant is set.
        set_current_school_id(None)
        sync_db_session_tenant(None)
        user = super().get_user(validated_token)

        if not user.is_platform_super_admin:
            raise AuthenticationFailed("This token may only be used by a platform administrator.", code="not_platform_admin")

        try:
            school = School.objects.exclude(status=School.Status.ARCHIVED).filter(id=acting_school_id).first()
        except (ValidationError, ValueError):
            school = None
        if school is None:
            raise AuthenticationFailed("That school is not available.", code="school_unavailable")

        set_current_school_id(str(school.id))
        sync_db_session_tenant(str(school.id))
        mark_platform_admin_context()

        # In-memory only (UserAccount.save refuses to persist it): views throughout the API read
        # `request.user.school_id` to know which school they are serving.
        user.school_id = school.id
        user._acting_school_id = str(school.id)
        return user
