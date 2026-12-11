from rest_framework import serializers

from apps.timetable.models import TimetableSlot


class TimetableSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimetableSlot
        fields = [
            "id", "stream", "subject", "staff", "term",
            "day_of_week", "period_number", "start_time", "end_time", "room",
        ]
        read_only_fields = ["id"]
        # The model's unique constraints would auto-add DRF UniqueTogetherValidators whose
        # message is generic; validate() below raises friendlier equivalents instead.
        validators = []

    def validate(self, attrs):
        instance = self.instance or TimetableSlot(**attrs)
        for field, value in attrs.items():
            setattr(instance, field, value)
        # Surface the DB's clash-prevention constraints as a friendly
        # 400 instead of a raw IntegrityError leaking through the API.
        stream_clash = (
            TimetableSlot.objects.filter(
                stream=instance.stream, day_of_week=instance.day_of_week,
                period_number=instance.period_number, term=instance.term,
            )
            .exclude(pk=instance.pk)
            .exists()
        )
        if stream_clash:
            raise serializers.ValidationError("This stream already has a class scheduled in that period.")

        staff_clash = (
            TimetableSlot.objects.filter(
                staff=instance.staff, day_of_week=instance.day_of_week,
                period_number=instance.period_number, term=instance.term,
            )
            .exclude(pk=instance.pk)
            .exists()
        )
        if staff_clash:
            raise serializers.ValidationError("This teacher is already scheduled to teach another class in that period.")

        return attrs
