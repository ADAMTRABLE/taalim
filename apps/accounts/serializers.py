from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import lockout
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.accounts.models import UserAccount
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import set_current_school_id
from apps.tenancy.models import School


class TenantScopedTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Login is the one place a client-supplied tenant identifier IS
    trusted — there is no way around it, since before authentication
    succeeds there's no token to read a school_id claim from. This is
    the same trust boundary as e.g. a Slack workspace URL: supplying
    the wrong school just means "no such account" for that tenant, not
    a cross-tenant leak, because the password still has to match a row
    RLS actually exposes under that specific tenant context.

    `school` is the School's short_code. Omit it for a Platform Super
    Administrator login (those accounts have no school).
    """

    school = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        school_code = attrs.pop("school", "") or ""
        username = attrs.get("username_or_phone", "")
        lockout.check_not_locked(school_code, username)

        if school_code:
            try:
                school = School.objects.get(short_code=school_code)
            except School.DoesNotExist as exc:
                raise serializers.ValidationError({"school": "No such school."}) from exc
            if school.status != School.Status.ACTIVE:
                raise serializers.ValidationError({"school": f"This school's account is {school.status}. Please contact the platform administrator."})
            set_current_school_id(str(school.id))
            sync_db_session_tenant(str(school.id))
        else:
            # Platform Super Admin path — no tenant context, matching
            # the RLS policy's "school IS NULL, no session tenant" case.
            set_current_school_id(None)
            sync_db_session_tenant(None)

        try:
            data = super().validate(attrs)
        except AuthenticationFailed:
            lockout.record_failure(school_code, username)
            raise
        lockout.clear(school_code, username)
        return data

    @classmethod
    def get_token(cls, user: UserAccount):
        token = super().get_token(user)
        token["school_id"] = str(user.school_id) if user.school_id else None
        token["role"] = user.role
        return token


class TenantScopedTokenObtainPairView(TokenObtainPairView):
    serializer_class = TenantScopedTokenObtainPairSerializer
