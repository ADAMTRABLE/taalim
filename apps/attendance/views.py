from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import ClassLevel, Stream, Term
from apps.attendance.models import PupilAttendance
from apps.attendance.serializers import (
    BulkMarkAttendanceSerializer,
    OfflineSyncAttendanceSerializer,
    OfflineSyncResultSerializer,
    PupilAttendanceSerializer,
)
from apps.attendance.services import bulk_mark_class_attendance, sync_offline_attendance
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.pupils.models import Pupil


class PupilAttendanceViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only for direct CRUD — every write goes through
    `bulk-mark` or `sync-offline`, since a bare per-row POST/PATCH
    would bypass the class-teacher authorization check and the
    correction-audit logic in services.py.
    """

    module = "attendance"
    serializer_class = PupilAttendanceSerializer
    filterset_fields = ["date", "pupil", "status", "enrollment"]

    def get_queryset(self):
        return PupilAttendance.objects.all()

    def get_permissions(self):
        action_map = {"bulk_mark": "create", "sync_offline": "create"}
        module_action = action_map.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def _resolve_common(self, data):
        term = get_object_or_404(Term, id=data["term"])
        stream = get_object_or_404(Stream, id=data["stream"]) if data.get("stream") else None
        class_level = get_object_or_404(ClassLevel, id=data["class_level"]) if data.get("class_level") else None
        return term, stream, class_level

    @extend_schema(request=BulkMarkAttendanceSerializer, responses=PupilAttendanceSerializer(many=True))
    @action(detail=False, methods=["post"], url_path="bulk-mark", pagination_class=None)
    def bulk_mark(self, request):
        serializer = BulkMarkAttendanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        term, stream, class_level = self._resolve_common(data)

        entries = [
            {
                "pupil": get_object_or_404(Pupil, id=e["pupil"]),
                "status": e["status"],
                "reason_code": e.get("reason_code", ""),
            }
            for e in data["entries"]
        ]

        records = bulk_mark_class_attendance(
            date=data["date"], entries=entries, actor=request.user, term=term, stream=stream, class_level=class_level,
        )
        return Response(PupilAttendanceSerializer(records, many=True).data)

    @extend_schema(request=OfflineSyncAttendanceSerializer, responses=OfflineSyncResultSerializer)
    @action(detail=False, methods=["post"], url_path="sync-offline")
    def sync_offline(self, request):
        serializer = OfflineSyncAttendanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        term, stream, class_level = self._resolve_common(data)

        entries = [
            {
                "pupil": get_object_or_404(Pupil, id=e["pupil"]),
                "date": e["date"],
                "status": e["status"],
                "reason_code": e.get("reason_code", ""),
                "client_timestamp": e["client_timestamp"],
                "idempotency_key": e.get("idempotency_key", ""),
            }
            for e in data["entries"]
        ]

        result = sync_offline_attendance(
            entries=entries, actor=request.user, term=term, stream=stream, class_level=class_level,
        )
        return Response(
            {
                "applied": PupilAttendanceSerializer(result["applied"], many=True).data,
                "conflicts": [
                    {
                        "pupil": str(c["pupil"].id),
                        "date": c["date"],
                        "reason": c["reason"],
                        "server_status": c["server_status"],
                        "attempted_status": c["attempted_status"],
                    }
                    for c in result["conflicts"]
                ],
            }
        )
