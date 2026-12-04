from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import UserAccount
from apps.core.permissions import IsAuthenticatedWithSchool
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import Staff, TeacherAssignment
from apps.welfare.models import DisciplineRecord, MedicalRecord, MedicalRecordAccess
from apps.welfare.permissions import can_view_discipline_record, can_view_medical_record
from apps.welfare.serializers import (
    DisciplineRecordSerializer,
    GrantMedicalAccessSerializer,
    MedicalRecordSerializer,
    RecordIncidentSerializer,
    UpsertMedicalSerializer,
)
from apps.welfare.services import (
    create_or_update_medical_record,
    grant_medical_access,
    record_incident,
    revoke_medical_access,
)


def _visible_pupil_ids_for(actor: UserAccount):
    """
    Need-to-know at the LIST level: Admin/Head Teacher/Platform Admin
    see every pupil's records; a class teacher's list is restricted to
    pupils in classes they're the current class teacher for; anyone
    else sees nothing through the generic list endpoint (they were
    never going to pass the per-object check either).
    """
    if actor.is_platform_super_admin or actor.role in (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER):
        return None  # sentinel: no filter, see everyone

    staff_profile = getattr(actor, "staff_profile", None)
    if not staff_profile:
        return []

    assignments = TeacherAssignment.objects.filter(staff=staff_profile, is_class_teacher=True)
    stream_ids = [a.stream_id for a in assignments if a.stream_id]
    class_level_ids = [a.class_level_id for a in assignments if a.class_level_id and not a.stream_id]

    enrollment_filter = Enrollment.objects.filter(status=Enrollment.Status.ACTIVE)
    enrollments = enrollment_filter.filter(Q(stream_id__in=stream_ids) | Q(class_level_id__in=class_level_ids))
    return list(enrollments.values_list("pupil_id", flat=True))


def _pupil_filter(request, qs):
    pupil = request.query_params.get("pupil")
    return qs.filter(pupil_id=pupil) if pupil else qs


class DisciplineRecordViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet,
):
    serializer_class = DisciplineRecordSerializer
    permission_classes = [IsAuthenticatedWithSchool]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DisciplineRecord.objects.none()
        pupil_ids = _visible_pupil_ids_for(self.request.user)
        qs = DisciplineRecord.objects.select_related("pupil").order_by("-incident_date", "-created_at")
        qs = qs if pupil_ids is None else qs.filter(pupil_id__in=pupil_ids)
        return _pupil_filter(self.request, qs)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if not can_view_discipline_record(request.user, instance.pupil):
            raise DjangoPermissionDenied("You do not have access to this pupil's discipline record.")
        return Response(self.get_serializer(instance).data)

    @extend_schema(request=RecordIncidentSerializer, responses={201: DisciplineRecordSerializer})
    @action(detail=False, methods=["post"], url_path="record-incident")
    def record_incident_action(self, request):
        data = RecordIncidentSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        pupil = get_object_or_404(Pupil, id=data.validated_data["pupil"])
        record = record_incident(
            pupil=pupil, actor=request.user, incident_date=data.validated_data["incident_date"],
            description=data.validated_data["description"], action_taken=data.validated_data["action_taken"],
        )
        return Response(DisciplineRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class MedicalRecordViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet,
):
    serializer_class = MedicalRecordSerializer
    permission_classes = [IsAuthenticatedWithSchool]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MedicalRecord.objects.none()
        actor = self.request.user
        pupil_ids = _visible_pupil_ids_for(actor)
        qs = MedicalRecord.objects.select_related("pupil").order_by("pupil__last_name", "pupil__first_name")
        if pupil_ids is not None:
            # Default visibility (their own class) PLUS records they were explicitly
            # named on, e.g. the school nurse, who is nobody's class teacher.
            staff_profile = getattr(actor, "staff_profile", None)
            granted = Q(access_grants__staff=staff_profile) if staff_profile else Q(pk__in=[])
            qs = qs.filter(Q(pupil_id__in=pupil_ids) | granted).distinct()
        return _pupil_filter(self.request, qs)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if not can_view_medical_record(request.user, instance.pupil):
            raise DjangoPermissionDenied("You do not have access to this pupil's medical record.")
        return Response(self.get_serializer(instance).data)

    @extend_schema(request=UpsertMedicalSerializer, responses={200: MedicalRecordSerializer})
    @action(detail=False, methods=["post"], url_path="upsert")
    def upsert(self, request):
        data = UpsertMedicalSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        pupil = get_object_or_404(Pupil, id=v["pupil"])
        record = create_or_update_medical_record(
            pupil=pupil, actor=request.user, condition_notes=v["condition_notes"], allergies=v["allergies"],
            emergency_contact_name=v["emergency_contact_name"], emergency_contact_phone=v["emergency_contact_phone"],
        )
        return Response(MedicalRecordSerializer(record, context=self.get_serializer_context()).data)

    @extend_schema(request=GrantMedicalAccessSerializer, responses={201: None})
    @action(detail=True, methods=["post"], url_path="grant-access")
    def grant_access(self, request, pk=None):
        medical_record = self.get_object()
        serializer = GrantMedicalAccessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        staff = get_object_or_404(Staff, id=serializer.validated_data["staff"])

        grant_medical_access(medical_record=medical_record, staff=staff, actor=request.user)
        return Response(status=status.HTTP_201_CREATED)

    @extend_schema(request=GrantMedicalAccessSerializer, responses={204: None})
    @action(detail=True, methods=["post"], url_path="revoke-access")
    def revoke_access(self, request, pk=None):
        medical_record = self.get_object()
        serializer = GrantMedicalAccessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        staff = get_object_or_404(Staff, id=serializer.validated_data["staff"])

        revoke_medical_access(medical_record=medical_record, staff=staff, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
