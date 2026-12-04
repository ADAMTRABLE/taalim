from rest_framework.pagination import CursorPagination


class DefaultCursorPagination(CursorPagination):
    """
    Cursor pagination (not offset) from day one — Part 8's scaling
    rationale: offset pagination degrades badly once pupil/payment/
    attendance lists reach real multi-tenant scale. Ordered on
    `created_at` since every domain model inherits that from
    TimeStampedModel (Stage 2, Assumption 15) rather than DRF's
    default assumption of a field literally named `created`.
    """

    ordering = "-created_at"
    page_size = 25
