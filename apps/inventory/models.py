"""Stage 2 §4.10 — optional module, toggle-gated. Deliberately minimal, same rationale as apps/transport."""

from django.db import models

from apps.core.models import TenantScopedModel


class InventoryItem(TenantScopedModel):
    name = models.CharField(max_length=200)
    quantity = models.IntegerField(default=0)
    unit = models.CharField(max_length=50, blank=True, help_text='e.g. "boxes", "reams", "units"')

    def __str__(self) -> str:
        return f"{self.name} ({self.quantity} {self.unit})"


class InventoryTransaction(TenantScopedModel):
    class TransactionType(models.TextChoices):
        IN = "in", "Stock In"
        OUT = "out", "Stock Out"

    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="transactions")
    transaction_type = models.CharField(max_length=8, choices=TransactionType.choices)
    quantity = models.PositiveIntegerField()
    date = models.DateField()
    recorded_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self) -> str:
        return f"{self.item.name}: {self.get_transaction_type_display()} {self.quantity}"
