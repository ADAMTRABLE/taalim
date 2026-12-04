from django.contrib import admin

from apps.tenancy.models import Campus, GradingBand, GradingScale, School, SchoolConfig


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ("name", "short_code", "status", "subscription_tier", "created_at")
    list_filter = ("status", "subscription_tier")
    search_fields = ("name", "short_code")


@admin.register(SchoolConfig)
class SchoolConfigAdmin(admin.ModelAdmin):
    list_display = ("school", "term_count_per_year", "default_communication_channel", "data_retention_years")


@admin.register(Campus)
class CampusAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "is_main_campus")
    list_filter = ("is_main_campus",)


@admin.register(GradingScale)
class GradingScaleAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "is_default")


@admin.register(GradingBand)
class GradingBandAdmin(admin.ModelAdmin):
    list_display = ("grading_scale", "grade_label", "min_score", "max_score", "points")
