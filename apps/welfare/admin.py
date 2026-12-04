from django.contrib import admin

from apps.welfare.models import DisciplineRecord, MedicalRecord, MedicalRecordAccess


@admin.register(DisciplineRecord)
class DisciplineRecordAdmin(admin.ModelAdmin):
    list_display = ("pupil", "incident_date", "recorded_by")


@admin.register(MedicalRecord)
class MedicalRecordAdmin(admin.ModelAdmin):
    list_display = ("pupil", "emergency_contact_name", "emergency_contact_phone")


@admin.register(MedicalRecordAccess)
class MedicalRecordAccessAdmin(admin.ModelAdmin):
    list_display = ("medical_record", "staff", "granted_by")
