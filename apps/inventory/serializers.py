from rest_framework import serializers

from apps.inventory.models import InventoryItem, InventoryTransaction


class InventoryItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InventoryItem
        fields = ["id", "name", "quantity", "unit"]
        read_only_fields = ["id", "quantity"]


class InventoryTransactionSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    unit = serializers.CharField(source="item.unit", read_only=True)

    class Meta:
        model = InventoryTransaction
        fields = ["id", "item", "item_name", "unit", "transaction_type", "quantity", "date"]
        read_only_fields = ["id", "item_name", "unit"]

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError("Quantity must be at least 1.")
        return value
