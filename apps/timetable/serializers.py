from rest_framework import serializers

from apps.timetable.models import Period, TimetableSlot


def effective_periods(school_id, class_level_id):
    """A class's own bell schedule if it has one, otherwise the school-wide one."""
    own = list(Period.objects.filter(school_id=school_id, class_level_id=class_level_id)) if class_level_id else []
    return own or list(Period.objects.filter(school_id=school_id, class_level__isnull=True))


class TimetableSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimetableSlot
        fields = [
            "id", "class_level", "stream", "subject", "staff", "term",
            "day_of_week", "period_number", "start_time", "end_time", "room",
        ]
        read_only_fields = ["id"]
        extra_kwargs = {"class_level": {"required": False, "allow_null": True}, "stream": {"required": False, "allow_null": True}}
        # The model's unique constraints would auto-add DRF UniqueTogetherValidators whose
        # message is generic; validate() below raises friendlier equivalents instead.
        validators = []

    def validate(self, attrs):
        instance = self.instance or TimetableSlot(**attrs)
        for field, value in attrs.items():
            setattr(instance, field, value)
        # The timetable belongs to a class: its stream if it has streams, the whole class if it has none.
        stream, level = instance.stream, instance.class_level
        if stream:
            if level and level.id != stream.class_level_id:
                raise serializers.ValidationError(f"{stream.label} is not a stream of {level.name}.")
            level = stream.class_level
        elif not level:
            raise serializers.ValidationError("Choose the class this timetable is for.")
        else:
            names = list(level.streams.filter(academic_year=instance.term.academic_year).order_by("name").values_list("name", flat=True))
            if names:
                raise serializers.ValidationError(f"{level.name} is split into streams ({', '.join(f'{level.name} - {n}' for n in names)}). Build the timetable for one of them.")
        instance.class_level = level
        attrs["class_level"] = level
        if instance.term.status == "closed":
            raise serializers.ValidationError(f"{instance.term.name} is closed, so its timetable cannot be changed.")
        school_id = self.context["request"].user.school_id
        schedule = effective_periods(school_id, instance.class_level_id)
        if schedule:
            match = next((p for p in schedule if p.number == instance.period_number), None)
            if match is None:
                raise serializers.ValidationError(f"Period {instance.period_number} is not in this class's period table. Add it under Periods first.")
            if match.is_break:
                raise serializers.ValidationError(f"Period {instance.period_number} is a break ({match.label or 'no lessons'}); nothing can be scheduled in it.")
            instance.start_time, instance.end_time = match.start_time, match.end_time
            attrs["start_time"], attrs["end_time"] = match.start_time, match.end_time
        if instance.end_time <= instance.start_time:
            raise serializers.ValidationError("A lesson must end after it starts.")
        overlap = TimetableSlot.objects.filter(term=instance.term, day_of_week=instance.day_of_week,
                                               start_time__lt=instance.end_time, end_time__gt=instance.start_time).exclude(pk=instance.pk)
        if overlap.filter(class_level=instance.class_level, stream=instance.stream).exists():
            raise serializers.ValidationError("This class already has a lesson at that time.")
        if overlap.filter(staff=instance.staff).exists():
            raise serializers.ValidationError("This teacher is already teaching another class at that time.")
        # Surface the DB's clash-prevention constraints as a friendly
        # 400 instead of a raw IntegrityError leaking through the API.
        stream_clash = (
            TimetableSlot.objects.filter(
                class_level=instance.class_level, stream=instance.stream, day_of_week=instance.day_of_week,
                period_number=instance.period_number, term=instance.term,
            )
            .exclude(pk=instance.pk)
            .exists()
        )
        if stream_clash:
            raise serializers.ValidationError("This class already has a lesson scheduled in that period.")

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


class PeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = Period
        fields = ["id", "class_level", "number", "label", "start_time", "end_time", "is_break"]
        read_only_fields = ["id"]
        validators = []

    def validate(self, attrs):
        instance = self.instance or Period(**attrs)
        for f, v in attrs.items():
            setattr(instance, f, v)
        school_id = self.context["request"].user.school_id
        if instance.end_time <= instance.start_time:
            raise serializers.ValidationError("A period must end after it starts.")
        same = Period.objects.filter(school_id=school_id, class_level_id=instance.class_level_id).exclude(pk=instance.pk)
        if same.filter(number=instance.number).exists():
            raise serializers.ValidationError(f"Period {instance.number} already exists for this scope.")
        if same.filter(start_time__lt=instance.end_time, end_time__gt=instance.start_time).exists():
            raise serializers.ValidationError("This period's times overlap another period.")
        return attrs
