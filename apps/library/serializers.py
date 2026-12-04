import datetime

from rest_framework import serializers

from apps.library.models import LibraryBook, LibraryLoan


class LibraryBookSerializer(serializers.ModelSerializer):
    total_copies = serializers.IntegerField(min_value=1, max_value=1000, default=1)

    class Meta:
        model = LibraryBook
        fields = ["id", "title", "author", "isbn", "total_copies", "available_copies"]
        read_only_fields = ["id", "available_copies"]


class LibraryLoanSerializer(serializers.ModelSerializer):
    book_title = serializers.CharField(source="book.title", read_only=True)
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    pupil_admission_number = serializers.CharField(source="pupil.admission_number", read_only=True)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = LibraryLoan
        fields = [
            "id", "book", "book_title", "pupil", "pupil_name", "pupil_admission_number",
            "borrowed_date", "due_date", "returned_date", "is_overdue",
        ]
        read_only_fields = fields

    def get_is_overdue(self, obj) -> bool:
        return obj.returned_date is None and obj.due_date < datetime.date.today()


class BorrowBookSerializer(serializers.Serializer):
    pupil = serializers.UUIDField()
    borrowed_date = serializers.DateField()
    due_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["due_date"] < attrs["borrowed_date"]:
            raise serializers.ValidationError("The due date cannot be before the borrow date.")
        return attrs


class ReturnBookSerializer(serializers.Serializer):
    returned_date = serializers.DateField()
