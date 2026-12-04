"""`/api/v1/admin/` — user accounts, roles, audit log, school settings. School Administrator only (audit log: head teacher too)."""
from __future__ import annotations

import datetime
import io

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers as S
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import admin_services as svc
from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.core.models import AuditLog, CustomRole
from apps.core.permissions import IsAuthenticatedWithSchool, IsSchoolAdmin
from apps.staff.models import Staff
from apps.tenancy.models import School, SchoolConfig


def _wrap(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise S.ValidationError({"detail": " ".join(e.messages)})


class IsAdminOrHead(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.school_id and u.role in ("school_admin", "head_teacher"))


class _Admin(APIView):
    permission_classes = [IsAuthenticatedWithSchool, IsSchoolAdmin]


def _user_row(u, names):
    return {
        "id": str(u.id), "username": u.username_or_phone, "name": names.get(u.id, ""),
        "role": u.role, "custom_role": str(u.custom_role_id) if u.custom_role_id else None,
        "custom_role_name": u.custom_role.name if u.custom_role_id else "",
        "platform_role": str(u.platform_role_id) if u.platform_role_id else None,
        "platform_role_name": u.platform_role.name if u.platform_role_id else "",
        "is_active": u.is_active, "last_login_at": u.last_login_at,
    }


class UserListView(_Admin):
    @extend_schema(responses={200: dict})
    def get(self, request):
        users = list(svc.staff_accounts(request.user.school_id))
        names = {s.user_account_id: f"{s.first_name} {s.last_name}".strip()
                 for s in Staff.objects.filter(user_account_id__in=[u.id for u in users])}
        return Response([_user_row(u, names) for u in users])


class UserUpdateSerializer(S.Serializer):
    role = S.CharField(required=False)
    custom_role = S.UUIDField(required=False, allow_null=True)
    platform_role = S.UUIDField(required=False, allow_null=True)
    is_active = S.BooleanField(required=False)


class UserDetailView(_Admin):
    @extend_schema(request=UserUpdateSerializer, responses={200: dict})
    def patch(self, request, pk):
        target = get_object_or_404(UserAccount.objects.filter(school_id=request.user.school_id), pk=pk)
        s = UserUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        kw = {"role": d.get("role"), "is_active": d.get("is_active")}
        if "custom_role" in d:
            kw["custom_role_id"] = d["custom_role"]
        if "platform_role" in d:
            kw["platform_role_id"] = d["platform_role"]
        _wrap(lambda: svc.update_account(actor=request.user, target=target, **kw))
        names = {st.user_account_id: f"{st.first_name} {st.last_name}".strip() for st in Staff.objects.filter(user_account_id=target.id)}
        target.refresh_from_db()
        return Response(_user_row(target, names))


class UserResetPasswordView(_Admin):
    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        target = get_object_or_404(UserAccount.objects.filter(school_id=request.user.school_id), pk=pk)
        temp = _wrap(lambda: svc.reset_password(actor=request.user, target=target))
        return Response({"temporary_password": temp})


class ChangeOwnPasswordSerializer(S.Serializer):
    old_password = S.CharField()
    new_password = S.CharField()


class ChangeOwnPasswordView(APIView):
    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(request=ChangeOwnPasswordSerializer, responses={200: dict})
    def post(self, request):
        s = ChangeOwnPasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        _wrap(lambda: svc.change_own_password(user=request.user, old=s.validated_data["old_password"], new=s.validated_data["new_password"]))
        return Response({"detail": "Password changed."})


class RoleCatalogView(_Admin):
    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response({**svc.catalog(request.user.school_id), "custom_roles": svc.list_custom_roles(request.user.school_id)})


class CustomRoleSerializer(S.Serializer):
    name = S.CharField(max_length=100)
    permissions = S.ListField(child=S.CharField(), allow_empty=True)


class CustomRoleListView(_Admin):
    @extend_schema(request=CustomRoleSerializer, responses={201: dict})
    def post(self, request):
        s = CustomRoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        role = _wrap(lambda: svc.save_custom_role(actor=request.user, role=None, **s.validated_data))
        return Response(svc._role_dict(role), status=201)


class CustomRoleDetailView(_Admin):
    def _get(self, request, pk):
        return get_object_or_404(CustomRole.objects.filter(school_id=request.user.school_id), pk=pk)

    @extend_schema(request=CustomRoleSerializer, responses={200: dict})
    def put(self, request, pk):
        s = CustomRoleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        role = _wrap(lambda: svc.save_custom_role(actor=request.user, role=self._get(request, pk), **s.validated_data))
        return Response(svc._role_dict(role))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        _wrap(lambda: svc.delete_custom_role(actor=request.user, role=self._get(request, pk)))
        return Response(status=204)


# ---- audit log ----

def _audit_qs(request):
    q = request.query_params
    qs = AuditLog.objects.filter(school_id=request.user.school_id).select_related("actor")
    if q.get("table"):
        qs = qs.filter(table_name=q["table"])
    if q.get("action"):
        qs = qs.filter(action=q["action"])
    if q.get("actor"):
        qs = qs.filter(actor_id=q["actor"])
    if q.get("record"):
        qs = qs.filter(record_id=q["record"])
    try:
        if q.get("from"):
            qs = qs.filter(occurred_at__date__gte=datetime.date.fromisoformat(q["from"]))
        if q.get("to"):
            qs = qs.filter(occurred_at__date__lte=datetime.date.fromisoformat(q["to"]))
    except ValueError:
        raise S.ValidationError({"detail": "Dates must look like 2026-11-21."})
    return qs.order_by("-occurred_at")


def _audit_row(a):
    return {
        "id": str(a.id), "when": a.occurred_at, "actor": a.actor.username_or_phone if a.actor_id else "system",
        "actor_id": str(a.actor_id) if a.actor_id else None,
        "action": a.action, "table": a.table_name, "record_id": a.record_id,
        "before": a.previous_value, "after": a.new_value,
    }


class AuditLogView(APIView):
    permission_classes = [IsAuthenticatedWithSchool, IsAdminOrHead]

    @extend_schema(responses={200: dict})
    def get(self, request):
        qs = _audit_qs(request)
        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except ValueError:
            page = 1
        size = 50
        total = qs.count()
        rows = [_audit_row(a) for a in qs[(page - 1) * size: page * size]]
        base = AuditLog.objects.filter(school_id=request.user.school_id)
        tables = sorted(base.values_list("table_name", flat=True).distinct())
        actors = [{"id": str(u.id), "username": u.username_or_phone}
                  for u in UserAccount.objects.filter(id__in=base.exclude(actor_id=None).values_list("actor_id", flat=True).distinct())]
        return Response({"total": total, "page": page, "page_size": size, "results": rows, "tables": tables, "actors": actors})


class AuditLogXlsxView(APIView):
    permission_classes = [IsAuthenticatedWithSchool, IsAdminOrHead]

    @extend_schema(responses={200: bytes})
    def get(self, request):
        from openpyxl import Workbook
        import json
        wb = Workbook()
        ws = wb.active
        ws.title = "Audit log"
        ws.append(["When", "Who", "Action", "Table", "Record", "Before", "After"])
        for a in _audit_qs(request)[:20000]:
            ws.append([a.occurred_at.replace(tzinfo=None).isoformat(sep=" ", timespec="seconds"),
                       a.actor.username_or_phone if a.actor_id else "system", a.action, a.table_name, a.record_id,
                       json.dumps(a.previous_value, default=str) if a.previous_value is not None else "",
                       json.dumps(a.new_value, default=str) if a.new_value is not None else ""])
        buf = io.BytesIO()
        wb.save(buf)
        r = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = 'attachment; filename="audit-log.xlsx"'
        r["Cache-Control"] = "private, no-store"
        return r


# ---- school settings ----

class SettingsSerializer(S.Serializer):
    name = S.CharField(max_length=255)
    motto = S.CharField(max_length=255, allow_blank=True)
    registration_number = S.CharField(max_length=100, allow_blank=True)
    address = S.CharField(allow_blank=True)
    phone = S.CharField(max_length=32, allow_blank=True)
    email = S.EmailField(allow_blank=True)
    term_count_per_year = S.IntegerField(min_value=1, max_value=4)
    default_communication_channel = S.ChoiceField(choices=SchoolConfig.CommunicationChannel.choices)
    data_retention_years = S.IntegerField(min_value=1, max_value=50)


SCHOOL_FIELDS = ["name", "motto", "registration_number", "address", "phone", "email"]
CONFIG_FIELDS = ["term_count_per_year", "default_communication_channel", "data_retention_years"]


def _settings(school, config):
    d = {f: getattr(school, f) for f in SCHOOL_FIELDS}
    d.update({f: getattr(config, f) for f in CONFIG_FIELDS})
    return d


class SettingsView(_Admin):
    @extend_schema(responses=SettingsSerializer)
    def get(self, request):
        school = School.objects.get(id=request.user.school_id)
        config, _ = SchoolConfig.objects.get_or_create(school=school)
        return Response(_settings(school, config))

    @extend_schema(request=SettingsSerializer, responses=SettingsSerializer)
    def put(self, request):
        s = SettingsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        school = School.objects.get(id=request.user.school_id)
        config, _ = SchoolConfig.objects.get_or_create(school=school)
        before = _settings(school, config)
        for f in SCHOOL_FIELDS:
            setattr(school, f, s.validated_data[f])
        for f in CONFIG_FIELDS:
            setattr(config, f, s.validated_data[f])
        school.save()
        config.save()
        after = _settings(school, config)
        if after != before:
            log_change(actor=request.user, action="update", table_name="school_settings", record_id=school.id,
                       previous_value=before, new_value=after, school_id=str(school.id))
        return Response(after)
