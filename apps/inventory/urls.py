from rest_framework.routers import DefaultRouter

from apps.inventory.views import InventoryItemViewSet, InventoryTransactionViewSet

router = DefaultRouter()
router.register("transactions", InventoryTransactionViewSet, basename="inventory-transaction")
router.register("items", InventoryItemViewSet, basename="inventory-item")

urlpatterns = router.urls
