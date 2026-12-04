from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.db import sync_db_session_tenant
from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.core.tenant_context import set_current_school_id
from apps.payments.models import Payment
from apps.payments.pdf import render_receipt
from apps.payments.serializers import (
    ApplyCreditResultSerializer,
    ApplyCreditSerializer,
    InitiateMobileMoneyPaymentSerializer,
    PaymentReversalSerializer,
    PaymentSerializer,
    RecordPaymentSerializer,
    ReversePaymentSerializer,
)
from apps.fees.services import get_outstanding_balance
from apps.payments.services import apply_credit, credit_available, confirm_mobile_money_webhook, initiate_mobile_money_payment, record_payment, reverse_payment
from apps.pupils.models import Pupil
from apps.tenancy.models import School


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only for direct CRUD — same pattern as attendance/pupils: a
    bare POST would bypass allocation logic entirely. Every write goes
    through `record`, `initiate-mobile-money`, or `reverse`.
    """

    module = "payments"
    serializer_class = PaymentSerializer
    filterset_fields = ["pupil", "status", "method"]

    def get_queryset(self):
        return Payment.objects.all()

    def get_permissions(self):
        action_map = {"record": "create", "initiate_mobile_money": "create", "apply_credit": "create", "reverse": "approve"}
        module_action = action_map.get(self.action, "view")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    @extend_schema(request=RecordPaymentSerializer, responses={201: PaymentSerializer, 200: PaymentSerializer})
    @action(detail=False, methods=["post"])
    def record(self, request):
        serializer = RecordPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pupil = get_object_or_404(Pupil, id=data["pupil"])

        payment = record_payment(
            pupil=pupil, amount_minor_units=data["amount_minor_units"], method=data["method"],
            actor=request.user, target_line_ids=[str(i) for i in data.get("target_line_ids") or []],
            client_reference=data.get("client_reference", ""),
        )
        replay = getattr(payment, "was_replay", False)
        return Response(PaymentSerializer(payment).data, status=status.HTTP_200_OK if replay else status.HTTP_201_CREATED)

    @extend_schema(request=InitiateMobileMoneyPaymentSerializer, responses={201: PaymentSerializer})
    @action(detail=False, methods=["post"], url_path="initiate-mobile-money")
    def initiate_mobile_money(self, request):
        serializer = InitiateMobileMoneyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pupil = get_object_or_404(Pupil, id=data["pupil"])

        payment = initiate_mobile_money_payment(pupil=pupil, amount_minor_units=data["amount_minor_units"], actor=request.user)
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ApplyCreditSerializer, responses={200: ApplyCreditResultSerializer})
    @action(detail=False, methods=["post"], url_path="apply-credit")
    def apply_credit(self, request):
        """Spend a pupil's credit (money paid beyond what was owed) on any of their open bills."""
        serializer = ApplyCreditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pupil = get_object_or_404(Pupil, id=data["pupil"])
        applied = apply_credit(
            pupil=pupil, actor=request.user, amount_minor_units=data.get("amount_minor_units"),
            target_line_ids=[str(i) for i in data.get("target_line_ids") or []],
        )
        return Response({
            "pupil": pupil.id, "applied_minor_units": applied,
            "credit_minor_units": credit_available(pupil), "outstanding_minor_units": get_outstanding_balance(pupil),
        })

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="receipt-pdf", pagination_class=None)
    def receipt_pdf(self, request, pk=None):
        """The receipt as a printable PDF. Pending or failed payments have none; a reversed one is stamped REVERSED."""
        filename, data = render_receipt(self.get_object())
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(request=ReversePaymentSerializer, responses={201: PaymentReversalSerializer})
    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        payment = self.get_object()
        serializer = ReversePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        reversal = reverse_payment(payment=payment, actor=request.user, reason=serializer.validated_data["reason"])
        return Response(PaymentReversalSerializer(reversal).data, status=status.HTTP_201_CREATED)


class MobileMoneyWebhookView(APIView):
    """
    Provider-facing, NOT JWT-authenticated (Part 8: "separately
    authenticated"). Since the tenant can't be resolved from a token
    that doesn't exist here, the school is identified by a
    short_code in the URL itself — the same trust model as login's
    client-supplied school code (apps/accounts/serializers.py): a
    wrong short_code just means "no matching payment," never a
    cross-tenant leak, because RLS still scopes everything after that
    to the resolved tenant.

    Real Pesapal signature verification is deferred (see
    apps/payments/providers.py's module docstring — it requires live
    merchant credentials this environment doesn't have) but the
    tenant-resolution and idempotency shape here is real and correct
    regardless of that.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, school_short_code):
        school = School.objects.filter(short_code=school_short_code).first()
        if school is None:
            # Always 200 — never help an attacker enumerate valid
            # school codes, and never give the provider a reason to
            # keep retrying a URL that will never resolve.
            return Response(status=200)

        set_current_school_id(str(school.id))
        sync_db_session_tenant(str(school.id))
        try:
            provider_reference = request.data.get("provider_reference", "")
            if provider_reference:
                confirm_mobile_money_webhook(provider_reference=provider_reference)
        finally:
            set_current_school_id(None)
            sync_db_session_tenant(None)

        return Response(status=200)
