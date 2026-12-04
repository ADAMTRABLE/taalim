from django.contrib import admin

from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer


@admin.register(Pupil)
class PupilAdmin(admin.ModelAdmin):
    list_display = ("full_name", "admission_number", "school", "status")
    list_filter = ("status",)
    search_fields = ("admission_number", "first_name", "last_name")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("pupil", "academic_year", "class_level", "stream", "enrollment_type", "status")
    list_filter = ("status", "enrollment_type")


@admin.register(AdmissionApplication)
class AdmissionApplicationAdmin(admin.ModelAdmin):
    list_display = ("prospective_pupil_name", "school", "status", "decision_date")
    list_filter = ("status",)


@admin.register(Transfer)
class TransferAdmin(admin.ModelAdmin):
    list_display = ("pupil", "transfer_type", "transfer_date", "destination_school_name")
    list_filter = ("transfer_type",)
