from rest_framework.routers import DefaultRouter

from apps.library.views import LibraryBookViewSet, LibraryLoanViewSet

router = DefaultRouter()
router.register("loans", LibraryLoanViewSet, basename="library-loan")
router.register("books", LibraryBookViewSet, basename="library-book")

urlpatterns = router.urls
