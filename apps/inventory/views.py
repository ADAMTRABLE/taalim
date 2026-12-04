from django.core.exceptions import ValidationError
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.response import Response

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool, RequiresFeatureEnabled
from apps.inventory.models import InventoryItem, InventoryTransaction
from apps.inventory.serializers import InventoryItemSerializer, InventoryTransactionSerializer
from apps.inventory.services import record_transaction


class _ToggleGatedMixin:
    module = "inventory"
    feature_key = "inventory"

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


class InventoryItemViewSet(_ToggleGatedMixin, viewsets.ModelViewSet):
    serializer_class = InventoryItemSerializer

    def get_queryset(self):
        qs = InventoryItem.objects.all()
        search = self.request.query_params.get("search", "").strip()
        return qs.filter(Q(name__icontains=search)) if search else qs

    def perform_create(self, serializer):
        serializer.save(school_id=self.request.user.school_id, created_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.transactions.exists():
            raise ValidationError("This item has stock movements recorded and cannot be deleted.")
        instance.delete()


class InventoryTransactionViewSet(_ToggleGatedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """
    Stock movements are append-only. Editing or deleting one would leave the item's
    quantity-on-hand wrong, so a mistake is corrected with an opposite movement.
    """

    serializer_class = InventoryTransactionSerializer

    def get_queryset(self):
        qs = InventoryTransaction.objects.select_related("item")
        item = self.request.query_params.get("item")
        return qs.filter(item_id=item) if item else qs

    @extend_schema(request=InventoryTransactionSerializer, responses={201: InventoryTransactionSerializer})
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        record = record_transaction(
            item=v["item"], transaction_type=v["transaction_type"], quantity=v["quantity"], date=v["date"],
            actor=request.user,
        )
        return Response(self.get_serializer(record).data, status=status.HTTP_201_CREATED)
