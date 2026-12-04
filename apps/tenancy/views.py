from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import log_change
from apps.core.permissions import IsStaffUser, IsAuthenticatedWithSchool, IsPlatformSuperAdmin, IsSchoolAdmin
from apps.tenancy.models import Campus, GradingBand, GradingScale, School, SchoolConfig
from apps.tenancy.serializers import (
    OPTIONAL_MODULES,
    FeatureTogglesSerializer,
    CampusSerializer,
    GradingBandSerializer,
    GradingScaleSerializer,
    SchoolSerializer,
    scale_is_frozen,
)


class SchoolViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    Platform-admin-only provisioning surface (Phase 1 Definition of
    Done: "a school can be provisioned and an admin can log in").
    `School` rows are not tenant-scoped by definition (it IS the
    tenant) so this view manually restricts the queryset instead of
    relying on TenantScopedManager.
    """

    serializer_class = SchoolSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsPlatformSuperAdmin()]
        return [IsStaffUser()]

    def get_queryset(self):
        user = self.request.user
        if user.is_platform_super_admin:
            return School.objects.all()
        # Ordinary users only ever see their own school.
        return School.objects.filter(id=user.school_id)

    def create(self, request, *args, **kwargs):
        """Provision a school and, when `admin` is given, its first School Administrator, in one step."""
        from django.core.exceptions import ValidationError as DjangoValidationError

        from apps.core import platform_services
        from apps.core.audit import log_platform_change

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        admin_data = serializer.validated_data.get("admin")
        try:
            with transaction.atomic():
                school = serializer.save()
                SchoolConfig.objects.create(school=school)
                first_admin, temporary_password = (None, "")
                if admin_data:
                    first_admin, temporary_password = platform_services.create_first_admin(school=school, **admin_data)
                log_platform_change(
                    actor=request.user, action="create_school", subject="school", record_id=school.id, school_id=str(school.id),
                    new_value={"name": school.name, "short_code": school.short_code,
                               "first_admin": first_admin.username_or_phone if first_admin else None},
                    note="School provisioned by the platform administrator",
                )
        except DjangoValidationError as exc:
            raise DRFValidationError({"admin": exc.messages})
        body = dict(SchoolSerializer(school, context=self.get_serializer_context()).data)
        if first_admin:
            body["first_admin"] = {"username_or_phone": first_admin.username_or_phone, "temporary_password": temporary_password or None}
        return Response(body, status=201)


class MySchoolView(APIView):
    """Convenience endpoint: `GET /api/v1/schools/me/` for the logged-in user's own school."""

    permission_classes = [IsAuthenticatedWithSchool]

    def get(self, request):
        if request.user.is_platform_super_admin and not request.user.school_id:
            return Response({"detail": "Platform admins are not scoped to a single school. Open a school first."}, status=400)
        school = School.objects.get(id=request.user.school_id)
        return Response(SchoolSerializer(school).data)


class SetupStatusView(APIView):
    """`GET /schools/me/setup-status/` — what the school still has to set up (warnings shown until done)."""

    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(responses=OpenApiTypes.OBJECT, operation_id="school_setup_status")
    def get(self, request):
        from apps.tenancy import setup_status
        if request.user.is_platform_super_admin and not request.user.school_id:
            return Response({"detail": "Platform admins are not scoped to a single school. Open a school first."}, status=400)
        return Response(setup_status.build(request.user.school_id))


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
        if request.user.is_platform_super_admin and not request.user.school_id:
            return Response({"detail": "Platform admins are not scoped to a single school. Open a school first."}, status=400)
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
