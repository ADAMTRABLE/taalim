from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins
from rest_framework import serializers as drf_serializers
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fees import bursaries as bsv

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool
from apps.fees.models import Bursary, DiscountWaiver, FeeItem, FeeStructure, Invoice
from apps.fees.serializers import (
    BalanceSerializer,
    BursaryDecisionSerializer,
    BursaryEndSerializer,
    BursarySerializer,
    DiscountWaiverSerializer,
    FeeItemSerializer,
    FeeStructureSerializer,
    InvoiceSerializer,
)
from apps.fees.services import apply_waiver, generate_invoices_for_term, get_outstanding_balance
from apps.pupils.models import Pupil


class FeeStructureViewSet(viewsets.ModelViewSet):
    module = "fees"
    serializer_class = FeeStructureSerializer
    filterset_fields = ["academic_year", "term", "class_level", "status"]

    def get_queryset(self):
        return FeeStructure.objects.all()

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
            "publish": "approve", "generate_invoices": "approve",
            "add_item": "edit", "remove_item": "edit",
        }
        module_action = action_map.get(self.action, "edit")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def _require_draft(self, fee_structure):
        if fee_structure.status != FeeStructure.Status.DRAFT:
            raise drf_serializers.ValidationError(
                "This fee structure is published. Its items can no longer change — invoices may already be based on it."
            )

    @extend_schema(request=FeeItemSerializer, responses={201: FeeStructureSerializer})
    @action(detail=True, methods=["post"], url_path="items")
    def add_item(self, request, pk=None):
        fee_structure = self.get_object()
        self._require_draft(fee_structure)
        serializer = FeeItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        FeeItem.objects.create(
            school_id=request.user.school_id, fee_structure=fee_structure, created_by=request.user,
            **serializer.validated_data,
        )
        return Response(FeeStructureSerializer(fee_structure).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=FeeStructureSerializer)
    @action(detail=True, methods=["delete"], url_path=r"items/(?P<item_id>[0-9a-f-]+)")
    def remove_item(self, request, pk=None, item_id=None):
        fee_structure = self.get_object()
        self._require_draft(fee_structure)
        FeeItem.objects.filter(fee_structure=fee_structure, id=item_id).delete()
        return Response(FeeStructureSerializer(fee_structure).data)

    @extend_schema(request=None, responses=FeeStructureSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        fee_structure = self.get_object()
        if not fee_structure.items.exists():
            raise drf_serializers.ValidationError("Add at least one fee item before publishing.")
        fee_structure.status = FeeStructure.Status.PUBLISHED
        fee_structure.save(update_fields=["status", "updated_at"])
        return Response(FeeStructureSerializer(fee_structure).data)

    @extend_schema(request=None, responses={201: InvoiceSerializer(many=True)})
    @action(detail=True, methods=["post"], url_path="generate-invoices", pagination_class=None)
    def generate_invoices(self, request, pk=None):
        fee_structure = self.get_object()
        invoices = generate_invoices_for_term(fee_structure=fee_structure, actor=request.user)
        return Response(InvoiceSerializer(invoices, many=True).data, status=status.HTTP_201_CREATED)


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    module = "fees"
    serializer_class = InvoiceSerializer
    filterset_fields = ["pupil", "term", "status"]

    def get_queryset(self):
        return Invoice.objects.all()

    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, "view")()]

    @extend_schema(
        parameters=[OpenApiParameter("pupil", str, required=True)], responses=BalanceSerializer, filters=False,
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def balance(self, request):
        """What a pupil still owes across all non-void invoices, net of CONFIRMED payments only."""
        pupil_id = request.query_params.get("pupil")
        if not pupil_id:
            raise drf_serializers.ValidationError({"pupil": "This query parameter is required."})
        pupil = get_object_or_404(Pupil, id=pupil_id)
        from apps.payments.services import credit_available
        return Response({
            "pupil": pupil.id, "outstanding_minor_units": get_outstanding_balance(pupil),
            "credit_minor_units": credit_available(pupil),
        })


class DiscountWaiverViewSet(viewsets.ModelViewSet):
    module = "fees"
    serializer_class = DiscountWaiverSerializer

    def get_queryset(self):
        return DiscountWaiver.objects.all()

    def get_permissions(self):
        action_map = {"list": "view", "retrieve": "view", "create": "approve"}
        module_action = action_map.get(self.action, "approve")
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, module_action)()]

    def create(self, request, *args, **kwargs):
        serializer = DiscountWaiverSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        waiver = apply_waiver(
            pupil=data["pupil"], actor=request.user, waiver_type=data["waiver_type"], invoice=data.get("invoice"),
            amount_minor_units=data.get("amount_minor_units"), percent=data.get("percent"),
            reason=data.get("reason", ""),
        )
        return Response(DiscountWaiverSerializer(waiver).data, status=status.HTTP_201_CREATED)


class BursaryViewSet(viewsets.GenericViewSet, mixins.ListModelMixin, mixins.RetrieveModelMixin):
    """Requests need fees.create (bursar); decisions and ending need fees.approve (head teacher, administrator)."""
    module = "fees"
    serializer_class = BursarySerializer
    filterset_fields = ["status", "pupil", "academic_year", "term", "kind"]

    def get_queryset(self):
        return Bursary.objects.select_related("pupil", "academic_year", "term", "requested_by", "decided_by")

    def get_permissions(self):
        action_map = {"list": "view", "retrieve": "view", "create": "create", "decide": "approve", "end": "approve"}
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_(self.module, action_map.get(self.action, "approve"))()]

    def create(self, request, *args, **kwargs):
        ser = BursarySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        b = bsv.request_bursary(actor=request.user, pupil=d["pupil"], kind=d["kind"], academic_year=d["academic_year"],
                                term=d.get("term"), percent=d.get("percent"), amount_minor_units=d.get("amount_minor_units"),
                                fee_item_name=d.get("fee_item_name", ""), reason=d.get("reason", ""), sponsor=d.get("sponsor", ""))
        return Response(BursarySerializer(b).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=BursaryDecisionSerializer, responses=BursarySerializer)
    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        ser = BursaryDecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        b = bsv.decide(actor=request.user, bursary=self.get_object(), approve=ser.validated_data["approve"], note=ser.validated_data["note"])
        return Response(BursarySerializer(b).data)

    @extend_schema(request=BursaryEndSerializer, responses=BursarySerializer)
    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        ser = BursaryEndSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        b = bsv.revoke(actor=request.user, bursary=self.get_object(), note=ser.validated_data["note"])
        return Response(BursarySerializer(b).data)


class FeeStatementPdfView(APIView):
    """A pupil's statement of account: charges, discounts, payments and running balance."""
    def get_permissions(self):
        return [IsAuthenticatedWithSchool(), HasModulePermission.for_("fees", "view")()]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, pupil_id):
        from apps.fees.statement import render_statement
        pupil = get_object_or_404(Pupil, pk=pupil_id)
        filename, data = render_statement(pupil)
        r = HttpResponse(data, content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="{filename}"'
        r["Cache-Control"] = "private, no-store"
        return r
