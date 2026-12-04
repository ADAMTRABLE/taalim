from django.contrib import admin

from apps.timetable.models import TimetableSlot


@admin.register(TimetableSlot)
class TimetableSlotAdmin(admin.ModelAdmin):
    list_display = ("stream", "subject", "staff", "term", "day_of_week", "period_number")
    list_filter = ("day_of_week",)
