from django.contrib import admin

from apps.library.models import LibraryBook, LibraryLoan


@admin.register(LibraryBook)
class LibraryBookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "total_copies", "available_copies")


@admin.register(LibraryLoan)
class LibraryLoanAdmin(admin.ModelAdmin):
    list_display = ("pupil", "book", "borrowed_date", "due_date", "returned_date")
