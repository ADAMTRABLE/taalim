"""Stage 2 §4.10 — optional module, toggle-gated. Deliberately minimal, same rationale as apps/transport."""

from django.db import models

from apps.core.models import TenantScopedModel


class LibraryBook(TenantScopedModel):
    title = models.CharField(max_length=255)
    author = models.CharField(max_length=200, blank=True)
    isbn = models.CharField(max_length=20, blank=True)
    total_copies = models.PositiveSmallIntegerField(default=1)
    available_copies = models.PositiveSmallIntegerField(default=1)

    def __str__(self) -> str:
        return self.title


class LibraryLoan(TenantScopedModel):
    book = models.ForeignKey(LibraryBook, on_delete=models.CASCADE, related_name="loans")
    pupil = models.ForeignKey("pupils.Pupil", on_delete=models.CASCADE, related_name="library_loans")
    borrowed_date = models.DateField()
    due_date = models.DateField()
    returned_date = models.DateField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.pupil.full_name} — {self.book.title}"
