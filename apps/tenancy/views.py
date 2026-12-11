from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import log_change
from apps.core.permissions import IsAuthenticatedWithSchool, IsPlatformSuperAdmin, IsSchoolAdmin
from apps.tenancy.models import Campus, GradingBand, GradingScale, School, SchoolConfig
from apps.tenancy.serializers import (
    OPTIONAL_MODULES,
    FeatureTogglesSerializer,
    CampusSerializer,
    GradingBandSerializer,
    GradingScaleSerializer,
    SchoolOverviewSerializer,
    SchoolProvisionSerializer,
    SchoolSerializer,
    SchoolSessionSerializer,
    SchoolStatusSerializer,
    scale_is_frozen,
)
from apps.tenancy.services import issue_school_session, platform_overview, set_school_status


class SchoolViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    The schools list. For a Platform Super Administrator this is the home screen: every school on the
    platform, searchable, with create, edit, suspend/reactivate/archive and "open" (`POST /schools/{id}/enter/`).
    Every school is its own independent tenant — this view is the only place the platform administrator sees
    them side by side, and it only exposes the school's own details and headline counts, never what is inside it.

    Everyone else only ever sees their own school. `School` rows are not tenant-scoped by definition (it IS
    the tenant) so this view restricts the queryset itself instead of relying on TenantScopedManager.
    """

    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        return SchoolProvisionSerializer if self.action == "create" else SchoolSerializer

    def get_permissions(self):
        if self.action in ("create", "partial_update", "enter", "set_status", "platform_overview"):
            return [IsPlatformSuperAdmin()]
        return [IsAuthenticated()]

    @extend_schema(
        parameters=[
            OpenApiParameter("search", str, description="Part of a school's name or code."),
            OpenApiParameter("status", str, description="active, suspended or archived."),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        user = self.request.user
        if not user.is_platform_super_admin:
            # Ordinary users only ever see their own school.
            return School.objects.filter(id=user.school_id).select_related("config")

        queryset = School.objects.all().select_related("config")
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(short_code__icontains=search))
        status_filter = self.request.query_params.get("status")
        if status_filter in School.Status.values:
            queryset = queryset.filter(status=status_filter)
        return queryset

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    @extend_schema(request=None, responses=SchoolOverviewSerializer)
    @action(detail=False, methods=["get"], url_path="platform-overview")
    def platform_overview(self, request):
        """Headline numbers across the whole platform, and one row of counts per school."""
        return Response(platform_overview())

    @extend_schema(request=SchoolStatusSerializer, responses=SchoolSerializer)
    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        """Suspend, reactivate or archive a school. Takes effect on the school's very next request."""
        school = self.get_object()
        serializer = SchoolStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        set_school_status(actor=request.user, school=school, new_status=serializer.validated_data["status"])
        return Response(SchoolSerializer(school).data)

    @extend_schema(request=None, responses=SchoolSessionSerializer)
    @action(detail=True, methods=["post"], url_path="enter")
    def enter(self, request, pk=None):
        """
        Opens this school for the platform administrator. Returns a token pair that works like the school
        administrator's own sign-in, but only for this one school — set up its academic years, classes, staff
        and so on from the normal screens. The platform token is untouched, so the app can go back to the list.
        """
        school = self.get_object()
        if school.status == School.Status.ARCHIVED:
            return Response({"detail": "This school is archived and cannot be opened."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(issue_school_session(actor=request.user, school=school))


class MySchoolView(APIView):
    """Convenience endpoint: `GET /api/v1/schools/me/` for the logged-in user's own school."""

    permission_classes = [IsAuthenticatedWithSchool]

    def get(self, request):
        if not request.user.school_id:
            return Response({"detail": "Platform admins are not scoped to a single school."}, status=400)
        school = School.objects.get(id=request.user.school_id)
        return Response(SchoolSerializer(school).data)


class MyFeaturesView(APIView):
    """
    `GET /schools/me/features/` — which optional modules are switched on (anyone signed in;
    the app uses it to decide what to show). `PATCH` — School Admin only. Modules not yet
    mentioned in the school's settings read as OFF, matching what the module endpoints enforce.
    """

    def get_permissions(self):
        return [IsSchoolAdmin()] if self.request.method == "PATCH" else [IsAuthenticatedWithSchool()]

    @staticmethod
    def _state(config) -> dict:
        enabled = (config.features_enabled if config else None) or {}
        return {key: enabled.get(key) is True for key in OPTIONAL_MODULES}

    @extend_schema(responses=FeatureTogglesSerializer)
    def get(self, request):
        config = SchoolConfig.objects.filter(school_id=request.user.school_id).first()
        return Response(self._state(config))

    @extend_schema(request=FeatureTogglesSerializer, responses=FeatureTogglesSerializer)
    def patch(self, request):
        if not request.user.school_id:
            return Response({"detail": "Platform admins are not scoped to a single school."}, status=400)
        serializer = FeatureTogglesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        config, _ = SchoolConfig.objects.get_or_create(school_id=request.user.school_id)
        before = self._state(config)
        # Keep any other keys already stored; only the three known switches change.
        merged = dict(config.features_enabled or {})
        merged.update(serializer.validated_data)
        config.features_enabled = merged
        config.save(update_fields=["features_enabled", "updated_at"])
        after = self._state(config)
        if after != before:
            log_change(
                actor=request.user, action="update", table_name="school_config", record_id=str(config.id),
                previous_value=before, new_value=after, school_id=str(request.user.school_id),
            )
        return Response(after)


class CampusViewSet(viewsets.ModelViewSet):
    serializer_class = CampusSerializer
    permission_classes = [IsAuthenticatedWithSchool]

    def get_queryset(self):
        # Must be a method, not a class-level `queryset = Campus.objects.all()`
        # attribute — the latter is evaluated once at import time, before
        # any request (and therefore any tenant context) exists, which
        # would permanently bake in an empty queryset. See core/managers.py.
        return Campus.objects.all()

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)


class GradingScaleViewSet(viewsets.ModelViewSet):
    serializer_class = GradingScaleSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticatedWithSchool()]
        return [IsSchoolAdmin()]

    def get_queryset(self):
        return GradingScale.objects.select_related("class_level", "subject").prefetch_related("bands").order_by("name")

    def perform_create(self, serializer):
        scale = serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)
        log_change(actor=self.request.user, action="create", table_name="tenancy_gradingscale", record_id=str(scale.id), new_value={"name": scale.name}, school_id=scale.school_id)

    def perform_update(self, serializer):
        scale = serializer.save()
        log_change(actor=self.request.user, action="update", table_name="tenancy_gradingscale", record_id=str(scale.id), new_value={"name": scale.name}, school_id=scale.school_id)

    def destroy(self, request, *args, **kwargs):
        scale = self.get_object()
        if scale.term_results.exists():
            raise DRFValidationError("This scale produced results, so it cannot be deleted. Stop using it by adding a newer version.")
        log_change(actor=request.user, action="delete", table_name="tenancy_gradingscale", record_id=str(scale.id), new_value={"name": scale.name}, school_id=scale.school_id)
        return super().destroy(request, *args, **kwargs)

    @extend_schema(request=None, responses=GradingScaleSerializer)
    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request, pk=None):
        """Copy this scale and its bands as a new, editable version."""
        src = self.get_object()
        with transaction.atomic():
            copy = GradingScale.objects.create(
                school_id=src.school_id, created_by=request.user, name=f"{src.name} (new version)",
                is_default=src.is_default, class_level=src.class_level, subject=src.subject, effective_from=None,
            )
            for b in src.bands.all():
                GradingBand.objects.create(
                    school_id=src.school_id, created_by=request.user, grading_scale=copy, min_score=b.min_score,
                    max_score=b.max_score, grade_label=b.grade_label, points=b.points, comment_template=b.comment_template,
                )
        log_change(actor=request.user, action="create", table_name="tenancy_gradingscale", record_id=str(copy.id), new_value={"copied_from": str(src.id)}, school_id=copy.school_id)
        return Response(GradingScaleSerializer(copy).data, status=201)


class GradingBandViewSet(viewsets.ModelViewSet):
    serializer_class = GradingBandSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticatedWithSchool()]
        return [IsSchoolAdmin()]

    def get_queryset(self):
        qs = GradingBand.objects.all()
        scale = self.request.query_params.get("grading_scale")
        return qs.filter(grading_scale_id=scale) if scale else qs

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        band = self.get_object()
        if scale_is_frozen(band.grading_scale):
            raise DRFValidationError("This scale was used for published results, so it cannot be changed. Make a new version instead.")
        return super().destroy(request, *args, **kwargs)
