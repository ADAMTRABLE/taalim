import datetime

from django.http import HttpResponse
from django.shortcuts import get_object_or_404  # noqa: F401  (kept for symmetry with other apps)
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers as drf_serializers
from rest_framework.permissions import AllowAny
from apps.guardians.models import Guardian, ParentRequest
from apps.parent_portal import requests as preq, selectors, services
from apps.parent_portal.permissions import IsParentAccount
from apps.parent_portal.serializers import (
    ChangePasswordSerializer,
    EmergencySerializer,
    ForgotPasswordSerializer,
    ParentEmailSerializer,
    ParentMeSerializer,
    PhoneChangeSerializer,
    ChildDetailSerializer,
    ChildSummarySerializer,
    HomeworkItemSerializer,
    NoticeSerializer,
    PayRequestSerializer,
    PayResponseSerializer,
)
from apps.assessments.models import ReportCard
from apps.assessments.pdf import render_report_card
from apps.payments.models import Payment
from apps.payments.pdf import render_receipt
from apps.payments.services import initiate_mobile_money_payment


def _link_or_404(request, pupil_id):
    # 404 (not 403) for someone else's child, so ids can't be probed.
    link = services.linked_pupil_or_none(request.user, pupil_id)
    if link is None:
        raise NotFound("No such child on your account.")
    return link


class ChildrenListView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses=ChildSummarySerializer(many=True), operation_id="parent_children_list")
    def get(self, request):
        links = list(services.links_for(request.user).order_by("pupil__first_name"))
        return Response([selectors.child_summary(l) for l in links])


class ChildDetailView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses=ChildDetailSerializer, operation_id="parent_child_detail")
    def get(self, request, pupil_id):
        link = _link_or_404(request, pupil_id)
        today = timezone.localdate()
        return Response(selectors.child_detail(link, today))


class ChildPayView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(request=PayRequestSerializer, responses={201: PayResponseSerializer}, operation_id="parent_child_pay")
    def post(self, request, pupil_id):
        link = _link_or_404(request, pupil_id)
        if not selectors.can_pay(link):
            raise PermissionDenied("Your account is not allowed to make payments for this child. Please contact the school.")
        serializer = PayRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = initiate_mobile_money_payment(
            pupil=link.pupil, amount_minor_units=serializer.validated_data["amount"], actor=request.user
        )
        return Response(
            {"payment_id": payment.id, "status": payment.status, "amount": payment.amount_minor_units, "checkout_url": None},
            status=status.HTTP_201_CREATED,
        )


class ChangePasswordView(APIView):
    permission_classes = [IsParentAccount]
    allow_when_must_change = True

    @extend_schema(request=ChangePasswordSerializer, responses={204: None}, operation_id="parent_change_password")
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_own_password(user=request.user, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class NoticesView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses=NoticeSerializer(many=True), operation_id="parent_notices")
    def get(self, request):
        links = list(services.links_for(request.user))
        return Response(selectors.notices_for_parent(links, timezone.localdate()))


class ChildHomeworkView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses=HomeworkItemSerializer(many=True), operation_id="parent_child_homework")
    def get(self, request, pupil_id):
        link = _link_or_404(request, pupil_id)
        return Response(selectors.homework_for_child(link, timezone.localdate()))


def _pdf_response(filename: str, data: bytes) -> HttpResponse:
    response = HttpResponse(data, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    return response


class ChildReceiptPdfView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, operation_id="parent_child_receipt_pdf")
    def get(self, request, pupil_id, payment_id):
        link = _link_or_404(request, pupil_id)
        payment = Payment.objects.filter(id=payment_id, pupil=link.pupil, status=Payment.Status.CONFIRMED).select_related("receipt").first()
        if payment is None or getattr(payment, "receipt", None) is None:
            raise NotFound("No receipt for that payment.")
        return _pdf_response(*render_receipt(payment))


class ChildReportCardPdfView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, operation_id="parent_child_report_card_pdf")
    def get(self, request, pupil_id, term_id):
        link = _link_or_404(request, pupil_id)
        # Only a PUBLISHED card exists as a ReportCard row, so a parent can never print unreleased marks.
        card = ReportCard.objects.filter(pupil=link.pupil, term_id=term_id).order_by("-version").select_related("term", "term__academic_year", "pupil").first()
        if card is None:
            raise NotFound("No published report card for that term.")
        return _pdf_response(*render_report_card(card))


def _guardian(request) -> Guardian:
    return Guardian.objects.get(user_account_id=request.user.id)


def _wrap(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise drf_serializers.ValidationError({"detail": " ".join(e.messages)})


def _me(request) -> dict:
    g = _guardian(request)
    pending = ParentRequest.objects.filter(guardian=g, kind=ParentRequest.Kind.PHONE_CHANGE, status=ParentRequest.Status.OPEN).first()
    return {"full_name": f"{g.first_name} {g.last_name}", "phone": g.phone, "email": g.email,
            "must_change_password": request.user.must_change_password, "pending_phone_change": pending.new_phone if pending else ""}


class ParentMeView(APIView):
    """The signed-in parent's own contact details. Readable even while a temporary password is in force."""
    permission_classes = [IsParentAccount]
    allow_when_must_change = True

    @extend_schema(responses=ParentMeSerializer, operation_id="parent_me")
    def get(self, request):
        return Response(_me(request))

    @extend_schema(request=ParentEmailSerializer, responses=ParentMeSerializer, operation_id="parent_me_update")
    def patch(self, request):
        s = ParentEmailSerializer(data=request.data); s.is_valid(raise_exception=True)
        _wrap(lambda: preq.update_own_email(user=request.user, guardian=_guardian(request), email=s.validated_data["email"]))
        return Response(_me(request))


class ParentPhoneChangeView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(request=PhoneChangeSerializer, responses=ParentMeSerializer, operation_id="parent_phone_change")
    def post(self, request):
        s = PhoneChangeSerializer(data=request.data); s.is_valid(raise_exception=True)
        _wrap(lambda: preq.request_phone_change(user=request.user, guardian=_guardian(request), new_phone=s.validated_data["new_phone"]))
        return Response(_me(request), status=status.HTTP_201_CREATED)


class ForgotPasswordView(APIView):
    """Public. Always answers the same way so it cannot be used to discover who has an account."""
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(request=ForgotPasswordSerializer, responses={202: None}, operation_id="parent_forgot_password")
    def post(self, request):
        s = ForgotPasswordSerializer(data=request.data); s.is_valid(raise_exception=True)
        preq.submit_forgot_password(s.validated_data["school"], s.validated_data["phone"])
        return Response({"detail": "If that number has a portal account, the school has been told and will give you a temporary password."}, status=status.HTTP_202_ACCEPTED)


class ChildEmergencyView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(request=EmergencySerializer, responses=ChildDetailSerializer, operation_id="parent_child_emergency")
    def patch(self, request, pupil_id):
        link = _link_or_404(request, pupil_id)
        if not selectors.can_pay(link):
            raise PermissionDenied("Your account is not allowed to change details for this child. Please contact the school.")
        s = EmergencySerializer(data=request.data, partial=True); s.is_valid(raise_exception=True)
        _wrap(lambda: preq.update_child_emergency(user=request.user, pupil=link.pupil, data=dict(s.validated_data)))
        return Response(selectors.child_detail(link, timezone.localdate()))


class ChildStatementPdfView(APIView):
    permission_classes = [IsParentAccount]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, operation_id="parent_child_statement_pdf")
    def get(self, request, pupil_id):
        from apps.fees.statement import render_statement
        link = _link_or_404(request, pupil_id)
        return _pdf_response(*render_statement(link.pupil))


class ChildFeedbackSerializer(drf_serializers.Serializer):
    topic = drf_serializers.CharField()
    message = drf_serializers.CharField()


class ChildFeedbackView(APIView):
    """A parent's comments about one of their own children, and any replies."""
    permission_classes = [IsParentAccount]

    @extend_schema(responses=OpenApiTypes.OBJECT, operation_id="parent_child_feedback_list")
    def get(self, request, pupil_id):
        from apps.guardians import feedback as fbk
        from apps.guardians.models import ParentFeedback
        _link_or_404(request, pupil_id)
        qs = ParentFeedback.objects.select_related("pupil", "guardian", "replied_by").filter(guardian=_guardian(request), pupil_id=pupil_id)
        return Response([fbk.row(f) for f in qs[:50]])

    @extend_schema(request=ChildFeedbackSerializer, responses=OpenApiTypes.OBJECT, operation_id="parent_child_feedback_send")
    def post(self, request, pupil_id):
        from apps.guardians import feedback as fbk
        link = _link_or_404(request, pupil_id)
        s = ChildFeedbackSerializer(data=request.data); s.is_valid(raise_exception=True)
        f = _wrap(lambda: fbk.send(user=request.user, guardian=_guardian(request), pupil=link.pupil, topic=s.validated_data["topic"], message=s.validated_data["message"]))
        return Response(fbk.row(f), status=status.HTTP_201_CREATED)
