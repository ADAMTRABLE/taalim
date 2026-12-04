from django.contrib import admin

from apps.guardians.models import Guardian, PupilGuardian


@admin.register(Guardian)
class GuardianAdmin(admin.ModelAdmin):
    list_display = ("full_name", "phone", "school")
    search_fields = ("first_name", "last_name", "phone")


@admin.register(PupilGuardian)
class PupilGuardianAdmin(admin.ModelAdmin):
    list_display = ("guardian", "pupil", "relationship_type", "is_primary_contact", "permission_level")
    list_filter = ("relationship_type", "permission_level")
