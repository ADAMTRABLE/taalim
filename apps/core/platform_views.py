from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers as S
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import platform_services as svc
from apps.core.models import PlatformRole
from apps.core.permissions import IsPlatformSuperAdmin
from apps.tenancy.models import School


def _wrap(fn):
    try:
        return fn()
    except DjangoValidationError as exc:
        raise ValidationError(exc.messages)


class _Platform(APIView):
    permission_classes = [IsPlatformSuperAdmin]


class PermissionCatalogView(_Platform):
    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(svc.catalog())


class RoleOverrideSerializer(S.Serializer):
    school = S.UUIDField(required=False, allow_null=True)
    grants = S.ListField(child=S.CharField(), required=False, default=list)
    revokes = S.ListField(child=S.CharField(), required=False, default=list)
    note = S.CharField(required=False, allow_blank=True, default="")


class BuiltinRoleView(_Platform):
    @extend_schema(responses={200: dict})
    def get(self, request, role):
        school = request.query_params.get("school")
        data = svc.school_role_overrides(school) if school else {}
        return Response({"role": role, "school": school, **data.get(role, {"grants": [], "revokes": []})})

    @extend_schema(request=RoleOverrideSerializer, responses={200: dict})
    def put(self, request, role):
        s = RoleOverrideSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        return Response(_wrap(lambda: svc.set_role_overrides(
            actor=request.user, role=role, school_id=d.get("school"), grants=d["grants"], revokes=d["revokes"], note=d["note"])))


class PlatformRoleSerializer(S.Serializer):
    name = S.CharField()
    description = S.CharField(required=False, allow_blank=True, default="")
    permissions = S.ListField(child=S.CharField(), required=False, default=list)
    is_active = S.BooleanField(required=False, default=True)


class PlatformRoleListView(_Platform):
    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(svc.platform_roles_list())

    @extend_schema(request=PlatformRoleSerializer, responses={201: dict})
    def post(self, request):
        s = PlatformRoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        role = _wrap(lambda: svc.save_platform_role(actor=request.user, role=None, **s.validated_data))
        return Response(svc.platform_role_dict(role), status=201)


class PlatformRoleDetailView(_Platform):
    @extend_schema(request=PlatformRoleSerializer, responses={200: dict})
    def put(self, request, pk):
        role = get_object_or_404(PlatformRole, pk=pk)
        s = PlatformRoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        role = _wrap(lambda: svc.save_platform_role(actor=request.user, role=role, **s.validated_data))
        return Response(svc.platform_role_dict(role))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        role = get_object_or_404(PlatformRole, pk=pk)
        _wrap(lambda: svc.delete_platform_role(actor=request.user, role=role))
        return Response(status=204)


class OpenSchoolSerializer(S.Serializer):
    reason = S.CharField(required=False, allow_blank=True, max_length=250)


class OpenSchoolView(_Platform):
    """`POST /platform/schools/<id>/open/` — enter one school as the platform administrator (see svc.open_school)."""

    @extend_schema(request=OpenSchoolSerializer, responses=OpenApiTypes.OBJECT, operation_id="platform_open_school")
    def post(self, request, school_id):
        school = get_object_or_404(School, pk=school_id)
        ser = OpenSchoolSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response(_wrap(lambda: svc.open_school(actor=request.user, school=school, reason=ser.validated_data.get("reason", ""))))
