from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import AcademicYear, ClassLevel, ClassSubject, Stream, Subject, Term
from apps.academics_structure.serializers import (
    AcademicYearSerializer,
    ClassLevelSerializer,
    ClassSubjectSerializer,
    StreamSerializer,
    SubjectSerializer,
    TermSerializer,
)
from apps.academics_structure.services import set_current_academic_year, set_current_term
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
        set_current_term(term)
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
