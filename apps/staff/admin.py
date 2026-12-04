from django.contrib import admin

from apps.staff.models import Staff, TeacherAssignment


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ("full_name", "staff_number", "school", "job_title", "employment_status")
    list_filter = ("employment_status",)
    search_fields = ("staff_number", "first_name", "last_name")


@admin.register(TeacherAssignment)
class TeacherAssignmentAdmin(admin.ModelAdmin):
    list_display = ("staff", "subject", "class_level", "stream", "term", "is_class_teacher")
    list_filter = ("is_class_teacher",)
