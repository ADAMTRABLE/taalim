from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.academics_structure.models import ClassLevel, Stream, Subject, Term
from apps.communication.models import Announcement, Homework, Message
from apps.communication.serializers import (
    AnnouncementSerializer,
    HomeworkSerializer,
    CommunicationStatusSerializer,
    MessageDetailSerializer,
    MessageSerializer,
    SendFeeReminderSerializer,
    SendMessageSerializer,
)
from apps.communication.services import broadcast_announcement, post_homework, send_fee_reminder, send_message
from apps.communication.providers import get_sms_provider
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.pupils.models import Pupil


class AnnouncementViewSet(viewsets.ModelViewSet):
    module = "communication"
    serializer_class = AnnouncementSerializer

    def get_queryset(self):
        return Announcement.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def create(self, request, *args, **kwargs):
        serializer = AnnouncementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        announcement = broadcast_announcement(actor=request.user, **data)
        return Response(AnnouncementSerializer(announcement).data, status=status.HTTP_201_CREATED)


class HomeworkViewSet(viewsets.ModelViewSet):
    module = "communication"
    serializer_class = HomeworkSerializer

    def get_queryset(self):
        return Homework.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def create(self, request, *args, **kwargs):
        serializer = HomeworkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        homework = post_homework(actor=request.user, **serializer.validated_data)
        return Response(HomeworkSerializer(homework).data, status=status.HTTP_201_CREATED)


class MessageViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only for direct CRUD — every send goes through `send` or `send-fee-reminder`."""

    module = "communication"
    serializer_class = MessageSerializer

    def get_queryset(self):
        return Message.objects.prefetch_related("recipients", "recipients__guardian").order_by("-sent_at", "-created_at")

    def get_serializer_class(self):
        return MessageDetailSerializer if self.action == "retrieve" else MessageSerializer

    def get_permissions(self):
        action_map = {"send": "create", "send_fee_reminder": "create"}
        module_action = action_map.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    @extend_schema(request=SendMessageSerializer, responses={201: MessageDetailSerializer})
    @action(detail=False, methods=["post"], pagination_class=None)
    def send(self, request):
        serializer = SendMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        pupil_id = data.pop("pupil", None)
        stream_id = data.pop("stream", None)
        class_level_id = data.pop("class_level", None)

        message = send_message(
            actor=request.user,
            pupil=get_object_or_404(Pupil, id=pupil_id) if pupil_id else None,
            stream=get_object_or_404(Stream, id=stream_id) if stream_id else None,
            class_level=get_object_or_404(ClassLevel, id=class_level_id) if class_level_id else None,
            **data,
        )
        return Response(MessageDetailSerializer(message).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=SendFeeReminderSerializer, responses={201: MessageSerializer(many=True)})
    @action(detail=False, methods=["post"], url_path="send-fee-reminder", pagination_class=None)
    def send_fee_reminder(self, request):
        serializer = SendFeeReminderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        term = get_object_or_404(Term, id=serializer.validated_data["term"])

        messages = send_fee_reminder(term=term, actor=request.user)
        return Response(MessageSerializer(messages, many=True).data, status=status.HTTP_201_CREATED)


class CommunicationStatusView(APIView):
    """Lets the UI say honestly whether messages are actually being sent."""

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("communication", "view")()]

    @extend_schema(responses=CommunicationStatusSerializer, operation_id="communication_status")
    def get(self, request):
        return Response({"sms_configured": get_sms_provider() is not None})
