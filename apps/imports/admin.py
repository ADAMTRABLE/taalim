from django.contrib import admin

from apps.imports.models import ImportBatch, ImportRow


class ImportRowInline(admin.TabularInline):
    model = ImportRow
    extra = 0
    readonly_fields = ("row_number", "raw_data", "normalized_data", "status", "errors")


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ("entity_type", "school", "status", "summary", "committed_at")
    list_filter = ("entity_type", "status")
    inlines = [ImportRowInline]
