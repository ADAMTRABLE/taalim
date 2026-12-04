"""Recording a transaction must also update the item's running quantity — the same multi-model pattern as library."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.inventory.models import InventoryItem, InventoryTransaction


@transaction.atomic
def record_transaction(*, item: InventoryItem, transaction_type: str, quantity: int, date, actor) -> InventoryTransaction:
    item = InventoryItem.objects.select_for_update().get(id=item.id)

    if transaction_type == InventoryTransaction.TransactionType.OUT and quantity > item.quantity:
        raise ValidationError("Cannot remove more than the current quantity on hand.")

    staff_profile = getattr(actor, "staff_profile", None)
    record = InventoryTransaction.objects.create(
        school_id=item.school_id, item=item, transaction_type=transaction_type, quantity=quantity,
        date=date, recorded_by=staff_profile, created_by=actor,
    )

    if transaction_type == InventoryTransaction.TransactionType.IN:
        item.quantity += quantity
    else:
        item.quantity -= quantity
    item.save(update_fields=["quantity", "updated_at"])

    return record
