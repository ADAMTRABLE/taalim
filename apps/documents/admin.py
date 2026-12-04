from django.contrib import admin

from apps.documents.models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("document_type", "owner_type", "owner_id", "uploaded_by")
    list_filter = ("document_type", "owner_type")
