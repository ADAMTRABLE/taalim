from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework import serializers as drf_serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.pupils import admissions as adm
from apps.pupils import profile as prof
from rest_framework.parsers import MultiPartParser, JSONParser, FormParser
from apps.pupils.letter import render_letter
from apps.staff.assignments import teacher_scope_pupil_ids
from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer
from apps.pupils.serializers import (
    AdmissionApplicationSerializer,
    AdmitFromApplicationSerializer,
    AdmitPupilSerializer,
    DuplicateCheckSerializer,
    MoveApplicationSerializer,
    PhotoUploadSerializer,
    PupilProfileReadSerializer,
    PupilProfileSerializer,
    EnrollmentSerializer,
    PromoteEnrollmentSerializer,
    PupilSerializer,
    TransferOutSerializer,
    TransferSerializer,
)
from apps.pupils.services import admit_pupil, promote_enrollment, transfer_pupil_out


class _ModuleScopedViewSet(viewsets.ModelViewSet):
    """Shared get_queryset()/permission pattern — see academics_structure/views.py for why."""

    model = None
    module = "pupils"

    def get_queryset(self):
        return self.model.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


class PupilViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Deliberately NO plain `create` — a Pupil can't exist without an
    Enrollment (Stage 1 §10), so the only entry point is `/admit/`,
    which runs the admit_pupil() service. Direct POST /pupils/ would
    let a caller create a pupil with no class placement at all.
    """

    module = "pupils"
    serializer_class = PupilSerializer

    def get_queryset(self):
        qs = Pupil.objects.all()
        ids = teacher_scope_pupil_ids(self.request.user)
        return qs if ids is None else qs.filter(pk__in=ids)

    def get_permissions(self):
        action_map = {"list": "view", "retrieve": "view", "update": "edit", "partial_update": "edit", "admit": "create", "bio_data": "view",
                      "next_admission_number": "view"}
        module_action = action_map.get(self.action, "edit")
        if self.action in ("profile", "photo") and self.request.method == "GET":
            module_action = "view"
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    def _present_profile(self, pupil):
        p = prof.get_profile(pupil)
        d = {k: getattr(pupil, k) or "" for k in prof.CORE_FIELDS}
        d["date_of_birth"] = pupil.date_of_birth
        d.update({k: (getattr(p, k) if p else ("day" if k == "residence" else "")) for k in prof.PROFILE_FIELDS})
        d.update(admission_number=pupil.admission_number, current_class=prof.active_class(pupil),
                 has_photo=bool(prof.get_photo(pupil)), missing=prof.missing_items(pupil))
        return PupilProfileReadSerializer(d).data

    @extend_schema(request=PupilProfileSerializer, responses=PupilProfileReadSerializer, methods=["GET", "PATCH"])
    @action(detail=True, methods=["get", "patch"], url_path="profile", pagination_class=None, parser_classes=[JSONParser])
    def profile(self, request, pk=None):
        pupil = self.get_object()
        if request.method == "PATCH":
            ser = PupilProfileSerializer(data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            try:
                prof.update_profile(actor=request.user, pupil=pupil, data=dict(ser.validated_data))
            except DjangoValidationError as e:
                raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})
            pupil.refresh_from_db()
        return Response(self._present_profile(pupil))

    @extend_schema(methods=["GET"], responses={(200, "image/*"): OpenApiTypes.BINARY, 404: None})
    @extend_schema(methods=["POST"], request={"multipart/form-data": PhotoUploadSerializer}, responses=PupilProfileReadSerializer)
    @extend_schema(methods=["DELETE"], request=None, responses=PupilProfileReadSerializer)
    @action(detail=True, methods=["get", "post", "delete"], url_path="photo", pagination_class=None, parser_classes=[MultiPartParser, FormParser])
    def photo(self, request, pk=None):
        pupil = self.get_object()
        if request.method == "GET":
            row = prof.get_photo(pupil)
            if not row:
                from rest_framework.exceptions import NotFound
                raise NotFound("No photo.")
            r = HttpResponse(bytes(row.data), content_type=row.content_type)
            r["Cache-Control"] = "private, no-store"
            r["X-Content-Type-Options"] = "nosniff"
            return r
        try:
            if request.method == "POST":
                ser = PhotoUploadSerializer(data=request.data)
                ser.is_valid(raise_exception=True)
                from apps.branding.images import MAX_UPLOAD_BYTES
                prof.set_photo(actor=request.user, pupil=pupil, raw=ser.validated_data["file"].read(MAX_UPLOAD_BYTES + 1))
            else:
                prof.clear_photo(actor=request.user, pupil=pupil)
        except DjangoValidationError as e:
            raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})
        return Response(self._present_profile(pupil))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="bio-data", pagination_class=None)
    def bio_data(self, request, pk=None):
        name, data = prof.render_bio_data(self.get_object())
        r = HttpResponse(data, content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="{name}"'
        r["Cache-Control"] = "private, no-store"
        return r

    @extend_schema(request=AdmitPupilSerializer)
    @action(detail=False, methods=["post"])
    def admit(self, request):
        serializer = AdmitPupilSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        academic_year = get_object_or_404(AcademicYear, id=data.pop("academic_year"))
        class_level_id = data.pop("class_level", None)
        stream_id = data.pop("stream", None)
        application_id = data.pop("application", None)
        confirm = data.pop("confirm_duplicate", False)
        dupes = adm.find_duplicates(first_name=data["first_name"], last_name=data["last_name"], other_names=data.get("other_names", ""),
                                    date_of_birth=data.get("date_of_birth"))
        dupes = [d for d in dupes if d["kind"] == "pupil"]
        if dupes and not confirm:
            raise drf_serializers.ValidationError({"detail": "An existing pupil looks the same: " + "; ".join(f"{d['name']} ({d['ref']}) — {d['why']}" for d in dupes[:3]) + ". If this is a different child, confirm and admit again.", "duplicates": dupes})

        pupil = admit_pupil(
            school_id=request.user.school_id,
            actor=request.user,
            academic_year=academic_year,
            class_level=get_object_or_404(ClassLevel, id=class_level_id) if class_level_id else None,
            stream=get_object_or_404(Stream, id=stream_id) if stream_id else None,
            application=get_object_or_404(AdmissionApplication, id=application_id) if application_id else None,
            **data,
        )
        return Response(PupilSerializer(pupil).data, status=status.HTTP_201_CREATED)

    @extend_schema(parameters=[OpenApiParameter("academic_year", str, required=True)], responses={200: drf_serializers.DictField()})
    @action(detail=False, methods=["get"], url_path="next-admission-number", pagination_class=None)
    def next_admission_number(self, request):
        year = get_object_or_404(AcademicYear, id=request.query_params.get("academic_year"))
        return Response({"admission_number": adm.suggest_admission_number(request.user.school, year)})

    @extend_schema(request=PromoteEnrollmentSerializer)
    @action(detail=True, methods=["post"], url_path="promote")
    def promote(self, request, pk=None):
        pupil = self.get_object()
        serializer = PromoteEnrollmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        academic_year = get_object_or_404(AcademicYear, id=data.pop("academic_year"))
        class_level_id = data.pop("class_level", None)
        stream_id = data.pop("stream", None)

        enrollment = promote_enrollment(
            pupil=pupil,
            actor=request.user,
            academic_year=academic_year,
            class_level=get_object_or_404(ClassLevel, id=class_level_id) if class_level_id else None,
            stream=get_object_or_404(Stream, id=stream_id) if stream_id else None,
            **data,
        )
        return Response(EnrollmentSerializer(enrollment).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=TransferOutSerializer)
    @action(detail=True, methods=["post"], url_path="transfer-out")
    def transfer_out(self, request, pk=None):
        pupil = self.get_object()
        serializer = TransferOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        transfer = transfer_pupil_out(pupil=pupil, actor=request.user, **serializer.validated_data)
        return Response(TransferSerializer(transfer).data, status=status.HTTP_201_CREATED)


class EnrollmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Read-only — enrollments are only ever created via admit/promote/transfer services, never direct POST."""

    module = "pupils"
    serializer_class = EnrollmentSerializer
    filterset_fields = ["pupil", "stream", "class_level", "academic_year", "status"]

    def get_queryset(self):
        qs = Enrollment.objects.all()
        ids = teacher_scope_pupil_ids(self.request.user)
        return qs if ids is None else qs.filter(pupil_id__in=ids)

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "view")()]


class AdmissionApplicationViewSet(viewsets.ModelViewSet):
    """Applications to the school: the pipeline from first enquiry to an enrolled pupil."""
    module = "pupils"
    serializer_class = AdmissionApplicationSerializer
    filterset_fields = ["status", "desired_class_level", "desired_academic_year"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return AdmissionApplication.objects.select_related("desired_class_level", "desired_academic_year").order_by("-applied_on", "-created_at")

    def get_permissions(self):
        action_map = {"list": "view", "retrieve": "view", "check_duplicates": "view", "letter": "view", "create": "create",
                      "move": "create", "admit": "create", "partial_update": "edit", "update": "edit"}
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, action_map.get(self.action, "edit"))()]

    @staticmethod
    def _wrap(fn):
        """Turn a service ValidationError into a 400 that also carries the list of look-alikes."""
        try:
            return fn()
        except DjangoValidationError as e:
            body = {"detail": " ".join(e.messages)}
            if getattr(e, "duplicates", None):
                body["duplicates"] = e.duplicates
            raise drf_serializers.ValidationError(body)

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        confirm = d.pop("confirm_duplicate", False)
        a = self._wrap(lambda: adm.create_application(actor=request.user, confirm_duplicate=confirm, **d))
        return Response(self.get_serializer(a).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        if serializer.instance.status not in adm.OPEN:
            raise drf_serializers.ValidationError({"detail": "Only open applications can be edited."})
        d = dict(serializer.validated_data)
        d.pop("confirm_duplicate", None)
        for k in ("first_name", "last_name"):
            if k in d and not d[k].strip():
                raise drf_serializers.ValidationError({k: "This cannot be empty."})
        extra = {}
        if "first_name" in d or "last_name" in d:
            extra["prospective_pupil_name"] = f"{d.get('first_name', serializer.instance.first_name)} {d.get('last_name', serializer.instance.last_name)}"
        serializer.save(updated_by=self.request.user, **extra)

    @extend_schema(request=MoveApplicationSerializer, responses=AdmissionApplicationSerializer)
    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        ser = MoveApplicationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        a = self._wrap(lambda: adm.move(actor=request.user, application=self.get_object(), to=ser.validated_data["to"], reason=ser.validated_data["reason"]))
        return Response(self.get_serializer(a).data)

    @extend_schema(request=AdmitFromApplicationSerializer, responses=PupilSerializer)
    @action(detail=True, methods=["post"])
    def admit(self, request, pk=None):
        ser = AdmitFromApplicationSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        pupil = self._wrap(lambda: adm.admit_from_application(
            actor=request.user, application=self.get_object(), admission_number=d["admission_number"],
            academic_year=get_object_or_404(AcademicYear, id=d["academic_year"]),
            class_level=get_object_or_404(ClassLevel, id=d["class_level"]) if d.get("class_level") else None,
            stream=get_object_or_404(Stream, id=d["stream"]) if d.get("stream") else None,
            admission_date=d.get("admission_date"), confirm_duplicate=d["confirm_duplicate"]))
        return Response(PupilSerializer(pupil).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=DuplicateCheckSerializer, responses={200: drf_serializers.ListField(child=drf_serializers.DictField())})
    @action(detail=False, methods=["post"], url_path="check-duplicates")
    def check_duplicates(self, request):
        ser = DuplicateCheckSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        return Response(adm.find_duplicates(first_name=d["first_name"], last_name=d["last_name"], other_names=d["other_names"],
                                            date_of_birth=d.get("date_of_birth"), guardian_phone=d["guardian_contact"]))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], pagination_class=None)
    def letter(self, request, pk=None):
        name, data = self._wrap(lambda: render_letter(self.get_object()))
        r = HttpResponse(data, content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="{name}"'
        r["Cache-Control"] = "private, no-store"
        return r


class TransferViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Read-only — transfers are only ever created via the transfer-out service."""

    module = "pupils"
    serializer_class = TransferSerializer
    filterset_fields = ["pupil"]

    def get_queryset(self):
        return Transfer.objects.all()

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "view")()]
