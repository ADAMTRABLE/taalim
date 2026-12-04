import datetime

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import HasModulePermission, IsAuthenticatedWithSchool, RequiresFeatureEnabled
from apps.library.models import LibraryBook, LibraryLoan
from apps.library.serializers import (
    BorrowBookSerializer,
    LibraryBookSerializer,
    LibraryLoanSerializer,
    ReturnBookSerializer,
)
from apps.library.services import borrow_book, return_book
from apps.pupils.models import Pupil


class _ToggleGatedMixin:
    module = "library"
    feature_key = "library"

    def get_permissions(self):
        action_map = {
            "list": "view", "retrieve": "view", "create": "create",
            "update": "edit", "partial_update": "edit", "destroy": "delete",
            "borrow": "create", "return_book_action": "edit",
        }
        module_action = action_map.get(self.action, "edit")
        return [
            IsAuthenticatedWithSchool(),
            RequiresFeatureEnabled.for_(self.feature_key)(),
            HasModulePermission.for_(self.module, module_action)(),
        ]



class LibraryBookViewSet(_ToggleGatedMixin, viewsets.ModelViewSet):
    serializer_class = LibraryBookSerializer

    def get_queryset(self):
        qs = LibraryBook.objects.all()
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(author__icontains=search) | Q(isbn__icontains=search))
        return qs

    def perform_create(self, serializer):
        serializer.save(
            school_id=self.request.user.school_id, created_by=self.request.user,
            available_copies=serializer.validated_data.get("total_copies", 1),
        )

    def perform_update(self, serializer):
        # Changing the number of copies must keep "on the shelf" consistent with what is out on loan.
        book = serializer.instance
        new_total = serializer.validated_data.get("total_copies", book.total_copies)
        out_on_loan = book.total_copies - book.available_copies
        if new_total < out_on_loan:
            raise ValidationError(f"{out_on_loan} cop{'y is' if out_on_loan == 1 else 'ies are'} currently on loan, so the total cannot be below that.")
        serializer.save(available_copies=new_total - out_on_loan)

    def perform_destroy(self, instance):
        if instance.loans.exists():
            raise ValidationError("This book has loan history and cannot be deleted.")
        instance.delete()

    @extend_schema(request=BorrowBookSerializer, responses={201: LibraryLoanSerializer})
    @action(detail=True, methods=["post"])
    def borrow(self, request, pk=None):
        book = self.get_object()
        serializer = BorrowBookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pupil = get_object_or_404(Pupil, id=serializer.validated_data["pupil"])

        loan = borrow_book(book=book, pupil=pupil, actor=request.user, **{
            k: v for k, v in serializer.validated_data.items() if k != "pupil"
        })
        return Response(LibraryLoanSerializer(loan).data, status=status.HTTP_201_CREATED)


class LibraryLoanViewSet(_ToggleGatedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """
    Loans are only created by `books/{id}/borrow` and closed by `loans/{id}/return`, never edited or
    deleted directly: either would change the book's copy count without going through the service.
    """

    serializer_class = LibraryLoanSerializer

    def get_queryset(self):
        qs = LibraryLoan.objects.select_related("book", "pupil")
        params = self.request.query_params
        for param in ("book", "pupil"):
            if params.get(param):
                qs = qs.filter(**{f"{param}_id": params[param]})
        state = params.get("status")
        if state == "out":
            qs = qs.filter(returned_date__isnull=True)
        elif state == "overdue":
            qs = qs.filter(returned_date__isnull=True, due_date__lt=datetime.date.today())
        elif state == "returned":
            qs = qs.filter(returned_date__isnull=False)
        return qs

    @extend_schema(request=ReturnBookSerializer, responses={200: LibraryLoanSerializer})
    @action(detail=True, methods=["post"], url_path="return")
    def return_book_action(self, request, pk=None):
        loan = self.get_object()
        serializer = ReturnBookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        loan = return_book(loan=loan, actor=request.user, **serializer.validated_data)
        return Response(LibraryLoanSerializer(loan).data)
