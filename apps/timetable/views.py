from rest_framework import viewsets

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.timetable.models import Period, TimetableSlot
from apps.timetable.serializers import PeriodSerializer, TimetableSlotSerializer


class TimetableSlotViewSet(viewsets.ModelViewSet):
    # Timetable doesn't have its own PermissionFlag module in the
    # catalog (Part 1 groups it under academic structure rather than
    # as a standalone module) — reusing "academics_structure" here
    # rather than adding a new catalog entry for one model.
    module = "academics_structure"
    serializer_class = TimetableSlotSerializer
    filterset_fields = ["term", "class_level", "stream", "staff", "day_of_week"]

    def get_queryset(self):
        return TimetableSlot.objects.all()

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


class PeriodViewSet(TimetableSlotViewSet):
    serializer_class = PeriodSerializer
    filterset_fields = ["class_level"]

    def get_queryset(self):
        return Period.objects.all()
