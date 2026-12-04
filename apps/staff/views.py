from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.academics_structure.models import Term
from apps.staff import assignments as asg
from apps.staff.services import update_staff_member

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.staff.models import Staff, TeacherAssignment
from apps.staff.serializers import (
    CopyAssignmentsSerializer, CreateStaffSerializer, SelfStaffSerializer, StaffSerializer, TeacherAssignmentSerializer,
)
from apps.staff.services import create_staff_member


class StaffViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    module = "staff"

    def get_queryset(self):
        # Method, not a class attribute — see Phase 1 lesson in
        # apps/tenancy/views.py for why this matters under RLS.
        return Staff.objects.select_related("user_account").all()

    def get_serializer_class(self):
        return CreateStaffSerializer if self.action == "create" else StaffSerializer

    def get_permissions(self):
        action_map = {
            "list": "view",
            "retrieve": "view",
            "create": "create",
            "update": "edit",
            "partial_update": "edit",
        }
        if self.action == "me":
            return [IsAuthenticatedWithSchool()]
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_update(self, serializer):
        update_staff_member(actor=self.request.user, staff=serializer.instance, changes=dict(serializer.validated_data))

    @extend_schema(request=SelfStaffSerializer, responses=StaffSerializer)
    @action(detail=False, methods=["get", "patch"], url_path="me")
    def me(self, request):
        """Own profile; staff may correct their contact and emergency details."""
        staff = getattr(request.user, "staff_profile", None)
        if staff is None:
            return Response({"detail": "This account has no staff profile."}, status=status.HTTP_404_NOT_FOUND)
        if request.method == "PATCH":
            ser = SelfStaffSerializer(staff, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            update_staff_member(actor=request.user, staff=staff, changes=dict(ser.validated_data))
        return Response(StaffSerializer(staff, context={"request": request}).data)

    def create(self, request, *args, **kwargs):
        serializer = CreateStaffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        staff = create_staff_member(
            school_id=request.user.school_id,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(StaffSerializer(staff, context={"request": request}).data, status=status.HTTP_201_CREATED)


TERM_PARAM = OpenApiParameter("term", str, required=False, description="Term id; defaults to the current term.")


def _term_from(request) -> Term:
    tid = request.query_params.get("term")
    qs = Term.objects.select_related("academic_year")
    term = qs.filter(id=tid).first() if tid else (qs.filter(is_current=True).first() or qs.order_by("-start_date").first())
    if term is None:
        raise serializers.ValidationError("No term found.")
    return term


class TeacherAssignmentViewSet(viewsets.ModelViewSet):
    module = "staff"
    serializer_class = TeacherAssignmentSerializer
    filterset_fields = ["term", "staff", "subject", "stream", "class_level"]

    def get_queryset(self):
        return TeacherAssignment.objects.select_related("staff", "subject", "stream__class_level", "class_level", "term")

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "edit",  # no role holds staff.delete
            "matrix": "view", "workload": "view", "copy": "create",
        }
        if self.action == "mine":
            return [IsAuthenticatedWithSchool()]
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    @staticmethod
    def _fields(d):
        return dict(staff=d["staff"], subject=d["subject"], term=d["term"], stream=d.get("stream"),
                    class_level=d.get("class_level"), is_class_teacher=d.get("is_class_teacher", False))

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        a = asg.create_assignment(actor=request.user, **self._fields(ser.validated_data))
        return Response(self.get_serializer(a).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        inst = self.get_object()
        ser = self.get_serializer(inst, data=request.data, partial=kwargs.get("partial", False))
        ser.is_valid(raise_exception=True)
        merged = {"staff": inst.staff, "subject": inst.subject, "term": inst.term, "stream": inst.stream,
                  "class_level": inst.class_level, "is_class_teacher": inst.is_class_teacher, **ser.validated_data}
        # Switching placement kind: an explicit stream clears class_level and vice versa.
        if "stream" in ser.validated_data and ser.validated_data["stream"]:
            merged["class_level"] = ser.validated_data.get("class_level")
        if "class_level" in ser.validated_data and ser.validated_data["class_level"]:
            merged["stream"] = ser.validated_data.get("stream")
        a = asg.update_assignment(actor=request.user, assignment=inst, **self._fields(merged))
        return Response(self.get_serializer(a).data)

    def perform_destroy(self, instance):
        asg.delete_assignment(actor=self.request.user, assignment=instance)

    @extend_schema(parameters=[TERM_PARAM], responses={200: serializers.DictField()})
    @action(detail=False, methods=["get"])
    def matrix(self, request):
        return Response(asg.matrix(term=_term_from(request)))

    @extend_schema(parameters=[TERM_PARAM], responses={200: serializers.ListField(child=serializers.DictField())})
    @action(detail=False, methods=["get"])
    def workload(self, request):
        return Response(asg.workload(term=_term_from(request)))

    @extend_schema(request=CopyAssignmentsSerializer, responses={200: serializers.DictField()})
    @action(detail=False, methods=["post"])
    def copy(self, request):
        ser = CopyAssignmentsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        terms = {str(t.id): t for t in Term.objects.select_related("academic_year").filter(
            id__in=[ser.validated_data["from_term"], ser.validated_data["to_term"]])}
        try:
            f, t = terms[str(ser.validated_data["from_term"])], terms[str(ser.validated_data["to_term"])]
        except KeyError:
            raise serializers.ValidationError("Term not found.")
        return Response(asg.copy_assignments(actor=request.user, from_term=f, to_term=t))

    @extend_schema(parameters=[TERM_PARAM], responses={200: serializers.DictField()})
    @action(detail=False, methods=["get"])
    def mine(self, request):
        """The signed-in teacher's own classes and subjects for a term."""
        staff = getattr(request.user, "staff_profile", None)
        term = _term_from(request)
        if staff is None:
            return Response({"term": str(term.id), "term_name": term.name, "staff_id": None, "assignments": []})
        rows = asg.workload(term=term, staff_id=staff.id)
        e = rows[0] if rows else {"assignments": [], "classes": 0, "subjects": 0, "pupils": 0,
                                   "periods_per_week": 0, "class_teacher_of": []}
        return Response({"term": str(term.id), "term_name": term.name, "staff_id": str(staff.id),
                         "staff_name": staff.full_name, **{k: e[k] for k in
                         ("assignments", "classes", "subjects", "pupils", "periods_per_week", "class_teacher_of")}})
