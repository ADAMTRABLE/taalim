"""
Borrow/return touch two things at once (LibraryLoan + LibraryBook's
available_copies) and must never let available_copies go negative or
above total_copies — exactly Part 6's "touches more than one model,
has a real invariant" case for a service function.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.library.models import LibraryBook, LibraryLoan


@transaction.atomic
def borrow_book(*, book: LibraryBook, pupil, borrowed_date, due_date, actor) -> LibraryLoan:
    book = LibraryBook.objects.select_for_update().get(id=book.id)
    if book.available_copies <= 0:
        raise ValidationError("No copies of this book are currently available.")

    loan = LibraryLoan.objects.create(
        school_id=book.school_id, book=book, pupil=pupil, borrowed_date=borrowed_date, due_date=due_date,
        created_by=actor,
    )
    book.available_copies -= 1
    book.save(update_fields=["available_copies", "updated_at"])
    return loan


@transaction.atomic
def return_book(*, loan: LibraryLoan, returned_date, actor) -> LibraryLoan:
    if loan.returned_date is not None:
        raise ValidationError("This loan has already been marked returned.")

    loan.returned_date = returned_date
    loan.save(update_fields=["returned_date", "updated_at"])

    book = LibraryBook.objects.select_for_update().get(id=loan.book_id)
    book.available_copies = min(book.available_copies + 1, book.total_copies)
    book.save(update_fields=["available_copies", "updated_at"])
    return loan
