from django.contrib import admin

from apps.attendance.models import PupilAttendance


@admin.register(PupilAttendance)
class PupilAttendanceAdmin(admin.ModelAdmin):
    list_display = ("pupil", "date", "status", "marked_by", "is_offline_captured")
    list_filter = ("status", "is_offline_captured")
    readonly_fields = [f.name for f in PupilAttendance._meta.fields]

    def has_add_permission(self, request):
        return False  # only via services.mark_attendance / bulk_mark_class_attendance
