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

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import set_current_school_id


class TenantScopedJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        school_id = validated_token.get("school_id")
        if validated_token.get("support_session"):
            return self._support_user(validated_token, school_id)
        set_current_school_id(school_id)
        sync_db_session_tenant(school_id)
        return super().get_user(validated_token)

    def _support_user(self, validated_token, school_id):
        """
        A platform administrator who has OPENED a school (`POST /platform/schools/<id>/open/`).

        The platform administrator's own account row belongs to no school, and row-level security shows such a
        row only while no school is bound. So the account is read tenant-less first (and must really be a
        platform administrator in the database right now, whatever the token says), and only then is the
        school bound for everything else in the request. The school comes from the signed token the server
        issued in `open_school`; nothing in the request can choose it.
        """
        from apps.tenancy.models import School

        set_current_school_id(None)
        sync_db_session_tenant(None)
        user = super().get_user(validated_token)
        if not user.is_platform_super_admin or user.school_id is not None or not school_id:
            raise AuthenticationFailed("This is not a valid support session.")
        if not School.objects.filter(id=school_id).exists():
            raise AuthenticationFailed("That school no longer exists.")
        set_current_school_id(school_id)
        sync_db_session_tenant(school_id)
        # In memory only: the rest of the code reads `request.user.school_id`. UserAccount.save() refuses to run
        # on an account in this state, so the borrowed school can never be written to the account row.
        user._support_school_id = str(school_id)
        user.school_id = school_id
        return user
