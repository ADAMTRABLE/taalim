from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.types import OpenApiTypes

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers as drf_serializers
from apps.guardians.models import Guardian, ParentRequest, PupilGuardian
from apps.parent_portal import requests as preq
from apps.guardians.serializers import (
    GuardianSerializer, LinkGuardianSerializer, ParentRequestSerializer, PupilGuardianSerializer, ResolveRequestSerializer, TemporaryPasswordSerializer,
)
from apps.guardians.services import link_guardian_to_pupil
from apps.parent_portal.serializers import CreatePortalAccountSerializer, PortalAccountCreatedSerializer
from apps.parent_portal.services import create_portal_account
from apps.pupils.models import Pupil


class GuardianViewSet(viewsets.ModelViewSet):
    module = "guardians"
    serializer_class = GuardianSerializer

    def get_queryset(self):
        return Guardian.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
            "link_to_pupil": "edit", "create_portal_account": "edit", "reset_portal_password": "edit",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    @extend_schema(request=CreatePortalAccountSerializer, responses={201: PortalAccountCreatedSerializer})
    @action(detail=True, methods=["post"], url_path="create-portal-account", pagination_class=None)
    def create_portal_account(self, request, pk=None):
        guardian = self.get_object()
        serializer = CreatePortalAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account, password = create_portal_account(
            guardian=guardian, actor=request.user, password=serializer.validated_data.get("password") or None
        )
        return Response({"username": account.username_or_phone, "password": password}, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=TemporaryPasswordSerializer)
    @action(detail=True, methods=["post"], url_path="reset-portal-password", pagination_class=None)
    def reset_portal_password(self, request, pk=None):
        """Staff hand the parent a one-time temporary password; the parent must change it at first sign-in."""
        try:
            username, password = preq.issue_temporary_password(actor=request.user, guardian=self.get_object())
        except DjangoValidationError as e:
            raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})
        return Response({"username": username, "password": password, "status": "done"})

    @extend_schema(request=LinkGuardianSerializer)
    @action(detail=True, methods=["post"], url_path="link-to-pupil")
    def link_to_pupil(self, request, pk=None):
        guardian = self.get_object()
        serializer = LinkGuardianSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        pupil = get_object_or_404(Pupil, id=data.pop("pupil"))

        link = link_guardian_to_pupil(pupil=pupil, guardian=guardian, actor=request.user, **data)
        return Response(PupilGuardianSerializer(link).data, status=status.HTTP_201_CREATED)


class PupilGuardianViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Read/unlink only — creation always goes through
    GuardianViewSet.link_to_pupil (the service function), which
    enforces the same-tenant invariant. A bare POST here would bypass
    that check.
    """

    module = "guardians"
    serializer_class = PupilGuardianSerializer
    filterset_fields = ["pupil", "guardian"]

    def get_queryset(self):
        return PupilGuardian.objects.all()

    def get_permissions(self):
        action_map = {"list": "view", "retrieve": "view", "destroy": "delete"}
        module_action = action_map.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]


class ParentRequestViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Things parents have asked the school to do (reset a password, change a phone number)."""
    module = "guardians"
    serializer_class = ParentRequestSerializer
    filterset_fields = ["status", "kind"]

    def get_queryset(self):
        return ParentRequest.objects.select_related("guardian").order_by("-created_at")

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "view" if self.action in ("list", "retrieve") else "edit")()]

    @extend_schema(request=ResolveRequestSerializer, responses=TemporaryPasswordSerializer)
    @action(detail=True, methods=["post"], pagination_class=None)
    def resolve(self, request, pk=None):
        s = ResolveRequestSerializer(data=request.data); s.is_valid(raise_exception=True)
        try:
            req, out = preq.resolve_request(actor=request.user, req=self.get_object(), approve=s.validated_data["approve"], note=s.validated_data["note"])
        except DjangoValidationError as e:
            raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})
        return Response({"username": out.get("username", ""), "password": out.get("password", ""), "status": req.status})


class FeedbackReplySerializer(drf_serializers.Serializer):
    reply = drf_serializers.CharField()


class FeedbackListView(APIView):
    """Staff inbox of parent comments; each role sees only the topics it handles."""
    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(responses=OpenApiTypes.OBJECT, operation_id="parent_feedback_inbox")
    def get(self, request):
        from apps.guardians import feedback as fbk
        qs = fbk.visible_to(request.user)
        if request.query_params.get("unanswered") == "1":
            qs = qs.filter(reply="")
        return Response([fbk.row(f) for f in qs[:200]])


class FeedbackReplyView(APIView):
    permission_classes = [IsAuthenticatedWithSchool]

    @extend_schema(request=FeedbackReplySerializer, responses=OpenApiTypes.OBJECT, operation_id="parent_feedback_reply")
    def post(self, request, pk):
        from django.core.exceptions import ValidationError as DV
        from apps.guardians import feedback as fbk
        from apps.guardians.models import ParentFeedback
        s = FeedbackReplySerializer(data=request.data); s.is_valid(raise_exception=True)
        fb = get_object_or_404(fbk.visible_to(request.user), pk=pk)
        try:
            fbk.reply(actor=request.user, fb=fb, text=s.validated_data["reply"])
        except DV as e:
            raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})
        return Response(fbk.row(ParentFeedback.objects.select_related("pupil", "guardian", "replied_by").get(pk=fb.pk)))
