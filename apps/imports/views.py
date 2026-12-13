from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics_structure.models import AcademicYear, Term
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.imports.models import ImportBatch
from apps.imports.serializers import (
    CommitImportSerializer,
    ImportBatchDetailSerializer,
    ImportBatchSerializer,
    UploadImportSerializer,
)
from apps.imports.services import CSV_TEMPLATES, commit_import_batch, get_csv_template, parse_and_validate_csv


class ImportTemplateView(APIView):
    """Downloadable CSV header template per entity type — no auth beyond ordinary login needed to see column names."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.BINARY}, operation_id="import_template")
    def get(self, request, entity_type):
        if entity_type not in CSV_TEMPLATES:
            raise Http404
        template = get_csv_template(entity_type)
        response = HttpResponse(template, content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{entity_type}_import_template.csv"'
        return response


class ImportBatchViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet,
):
    """
    Read/upload/commit only — no direct create/update/delete. Every
    write goes through `upload` (parse + validate) or `commit` (write
    to the real domain tables), both of which run through the service
    layer's two-step preview-then-commit shape (Part 16).
    """

    module = "pupils"  # imports are pupil/guardian/finance data — reuse pupils' access tier rather than inventing a new module
    serializer_class = ImportBatchSerializer

    def get_queryset(self):
        return ImportBatch.objects.all()

    def get_serializer_class(self):
        return ImportBatchDetailSerializer if self.action == "retrieve" else ImportBatchSerializer

    def get_permissions(self):
        action_map = {"upload": "create", "commit": "approve"}
        module_action = action_map.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    @extend_schema(request=UploadImportSerializer, responses={201: ImportBatchDetailSerializer})
    @action(detail=False, methods=["post"], pagination_class=None)
    def upload(self, request):
        serializer = UploadImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        batch = parse_and_validate_csv(
            entity_type=data["entity_type"], csv_content=data["csv_content"], school_id=request.user.school_id,
            actor=request.user, original_filename=data.get("original_filename", ""),
            academic_year=get_object_or_404(AcademicYear, id=data["academic_year"]) if data.get("academic_year") else None,
        )
        return Response(ImportBatchDetailSerializer(batch).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=CommitImportSerializer, responses={200: ImportBatchDetailSerializer})
    @action(detail=True, methods=["post"], pagination_class=None)
    def commit(self, request, pk=None):
        batch = self.get_object()
        serializer = CommitImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        academic_year = get_object_or_404(AcademicYear, id=data["academic_year"]) if data.get("academic_year") else None
        term = get_object_or_404(Term, id=data["term"]) if data.get("term") else None

        batch = commit_import_batch(batch=batch, actor=request.user, academic_year=academic_year, term=term)
        return Response(ImportBatchDetailSerializer(batch).data)
