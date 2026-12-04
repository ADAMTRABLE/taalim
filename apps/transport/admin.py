from django.contrib import admin

from apps.transport.models import PupilTransportAssignment, TransportRoute


@admin.register(TransportRoute)
class TransportRouteAdmin(admin.ModelAdmin):
    list_display = ("name", "vehicle_info")


@admin.register(PupilTransportAssignment)
class PupilTransportAssignmentAdmin(admin.ModelAdmin):
    list_display = ("pupil", "route")
