from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.academics_structure.serializers import (
    AcademicYearSerializer,
    ClassLevelSerializer,
    BulkClassSubjectSerializer,
    ClassSubjectSerializer,
    StreamSerializer,
    SubjectSerializer,
    TermSerializer,
)
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework import serializers as drf_serializers

from apps.academics_structure import class_subjects
from apps.academics_structure.services import close_term, reopen_term, set_current_academic_year, set_current_term
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool


class _TenantScopedViewSet(viewsets.ModelViewSet):
    """
    Shared base: every viewset here needs the same
    get_queryset()-not-class-attribute pattern (Phase 1 lesson — a
    class-level `queryset =` bakes in an empty result at import time,
    before any tenant context exists), the same perform_create, and
    the same view/edit permission split (Part 3's granular
    view/create/edit/approve/delete/export flags).
    """

    model = None  # set by subclasses
    module = "academics_structure"

    def get_queryset(self):
        return self.model.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view",
            "retrieve": "view",
            "create": "create",
            "update": "edit",
            "partial_update": "edit",
            "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


class AcademicYearViewSet(_TenantScopedViewSet):
    serializer_class = AcademicYearSerializer
    model = AcademicYear

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="set-current")
    def set_current(self, request, pk=None):
        academic_year = self.get_object()
        set_current_academic_year(academic_year)
        return Response(self.get_serializer(academic_year).data)


class TermViewSet(_TenantScopedViewSet):
    serializer_class = TermSerializer
    model = Term

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="set-current")
    def set_current(self, request, pk=None):
        term = self.get_object()
        try:
            set_current_term(term)
        except DjangoValidationError as e:
            raise ValidationError({"detail": " ".join(e.messages)})
        return Response(self.get_serializer(term).data)

    def _head_or_admin(self, request):
        from apps.assessments.services import is_academic_admin

        if not is_academic_admin(request.user):
            raise PermissionDenied("Only the head teacher, director of studies or school administrator can close or reopen a term.")

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, pk=None):
        self._head_or_admin(request)
        term = self.get_object()
        try:
            close_term(term=term, actor=request.user)
        except DjangoValidationError as e:
            raise ValidationError({"detail": " ".join(e.messages)})
        return Response(self.get_serializer(term).data)

    @extend_schema(request=inline_serializer("ReopenTermRequest", {"reason": drf_serializers.CharField()}))
    @action(detail=True, methods=["post"], url_path="reopen")
    def reopen(self, request, pk=None):
        self._head_or_admin(request)
        term = self.get_object()
        from apps.approvals import services as approvals

        reason = request.data.get("reason", "")
        try:
            outcome = approvals.submit(actor=request.user, key="academics.reopen_term", payload={"term": str(term.id), "reason": reason},
                                       summary=f"Reopen {term.name}: {reason[:120]}")
        except DjangoValidationError as e:
            raise ValidationError({"detail": " ".join(e.messages)})
        if outcome.request is not None and outcome.request.status == "pending":
            return Response(outcome.payload(), status=202)
        term.refresh_from_db()
        return Response(self.get_serializer(term).data)


class ClassLevelViewSet(_TenantScopedViewSet):
    serializer_class = ClassLevelSerializer
    model = ClassLevel


class StreamViewSet(_TenantScopedViewSet):
    serializer_class = StreamSerializer
    model = Stream


class SubjectViewSet(_TenantScopedViewSet):
    serializer_class = SubjectSerializer
    model = Subject


class ClassSubjectViewSet(_TenantScopedViewSet):
    serializer_class = ClassSubjectSerializer
    model = ClassSubject

    def get_permissions(self):
        extra = {"summary": "view", "bulk_assign": "create", "bulk_remove": "delete"}
        if self.action in extra:
            return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, extra[self.action])()]
        return super().get_permissions()

    def _bulk(self, request, fn):
        ser = BulkClassSubjectSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            return Response(fn(actor=request.user, academic_year=d["academic_year"], subjects=d.get("subjects"), class_levels=d.get("class_levels"),
                               all_subjects=d["all_subjects"], all_class_levels=d["all_class_levels"], dry_run=d["dry_run"]))
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages})

    @extend_schema(request=BulkClassSubjectSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path="bulk-assign")
    def bulk_assign(self, request):
        """Give subjects to classes for a year. Adds only what is missing; nothing existing is removed. Safe to repeat."""
        return self._bulk(request, class_subjects.assign)

    @extend_schema(request=BulkClassSubjectSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path="bulk-remove")
    def bulk_remove(self, request):
        """Take subjects off classes for a year. Only the pairs named are removed."""
        return self._bulk(request, class_subjects.remove)

    @extend_schema(parameters=[OpenApiParameter("academic_year", OpenApiTypes.UUID, required=True)], responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], pagination_class=None)
    def summary(self, request):
        """Per class: how many subjects, and which; plus subjects nobody takes and classes with none."""
        year = request.query_params.get("academic_year")
        if not year:
            raise ValidationError({"academic_year": "Choose an academic year."})
        try:
            return Response(class_subjects.summary(academic_year=year))
        except (DjangoValidationError, ValueError) as exc:
            raise ValidationError({"detail": getattr(exc, "messages", [str(exc)])})
