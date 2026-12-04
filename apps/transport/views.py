from django.db.models import Count
from rest_framework import viewsets

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool, RequiresFeatureEnabled
from apps.transport.models import PupilTransportAssignment, TransportRoute
from apps.transport.serializers import PupilTransportAssignmentSerializer, TransportRouteSerializer


class _ToggleGatedViewSet(viewsets.ModelViewSet):
    module = "transport"
    feature_key = "transport"

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [
            IsAuthenticatedWithSchool(),
            RequiresFeatureEnabled.for_(self.feature_key)(),
            HasModulePermission.for_(self.module, module_action)(),
        ]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)


class TransportRouteViewSet(_ToggleGatedViewSet):
    serializer_class = TransportRouteSerializer

    def get_queryset(self):
        return TransportRoute.objects.annotate(pupil_count=Count("pupil_assignments")).order_by("name")


class PupilTransportAssignmentViewSet(_ToggleGatedViewSet):
    serializer_class = PupilTransportAssignmentSerializer

    def get_queryset(self):
        qs = PupilTransportAssignment.objects.select_related("pupil", "route")
        for param in ("route", "pupil"):
            value = self.request.query_params.get(param)
            if value:
                qs = qs.filter(**{f"{param}_id": value})
        return qs
