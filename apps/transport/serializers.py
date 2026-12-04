from rest_framework import serializers

from apps.transport.models import PupilTransportAssignment, TransportRoute


class TransportRouteSerializer(serializers.ModelSerializer):
    pupil_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = TransportRoute
        fields = ["id", "name", "vehicle_info", "pupil_count"]
        read_only_fields = ["id", "pupil_count"]


class PupilTransportAssignmentSerializer(serializers.ModelSerializer):
    pupil_name = serializers.CharField(source="pupil.full_name", read_only=True)
    pupil_admission_number = serializers.CharField(source="pupil.admission_number", read_only=True)
    route_name = serializers.CharField(source="route.name", read_only=True)

    class Meta:
        model = PupilTransportAssignment
        fields = ["id", "pupil", "pupil_name", "pupil_admission_number", "route", "route_name"]
        read_only_fields = ["id", "pupil_name", "pupil_admission_number", "route_name"]
