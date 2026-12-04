from rest_framework import serializers

from apps.communication.models import Announcement, Homework, Message, MessageRecipient


class MessageRecipientSerializer(serializers.ModelSerializer):
    guardian_name = serializers.SerializerMethodField()
    has_phone = serializers.SerializerMethodField()

    class Meta:
        model = MessageRecipient
        fields = ["id", "guardian", "guardian_name", "has_phone", "staff", "delivery_status", "provider_message_id"]
        read_only_fields = fields

    def get_guardian_name(self, obj) -> str:
        return obj.guardian.full_name if obj.guardian_id else ""

    def get_has_phone(self, obj) -> bool:
        return bool(obj.guardian_id and obj.guardian.phone)


class StatusCountsSerializer(serializers.Serializer):
    queued = serializers.IntegerField()
    sent = serializers.IntegerField()
    delivered = serializers.IntegerField()
    failed = serializers.IntegerField()


class MessageSerializer(serializers.ModelSerializer):
    """List shape: summary counts only. The per-guardian `recipients` list is on the detail view."""

    recipient_count = serializers.SerializerMethodField()
    status_counts = serializers.SerializerMethodField()
    without_phone = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "channel", "audience_type", "body", "sent_at", "trigger_type", "recipient_count", "status_counts", "without_phone"]
        read_only_fields = fields

    def _recipients(self, obj):
        return list(obj.recipients.all())  # prefetched by the viewset

    def get_recipient_count(self, obj) -> int:
        return len(self._recipients(obj))

    def get_status_counts(self, obj) -> StatusCountsSerializer:
        counts = {s: 0 for s in MessageRecipient.DeliveryStatus.values}
        for r in self._recipients(obj):
            counts[r.delivery_status] += 1
        return counts

    def get_without_phone(self, obj) -> int:
        """Recipients whose guardian has no phone number: they can never receive an SMS."""
        return sum(1 for r in self._recipients(obj) if r.guardian_id and not r.guardian.phone)


class MessageDetailSerializer(MessageSerializer):
    recipients = MessageRecipientSerializer(many=True, read_only=True)

    class Meta(MessageSerializer.Meta):
        fields = MessageSerializer.Meta.fields + ["recipients"]
        read_only_fields = fields


class SendMessageSerializer(serializers.Serializer):
    body = serializers.CharField()
    audience_type = serializers.ChoiceField(choices=Message.AudienceType.choices)
    channel = serializers.ChoiceField(choices=Message.Channel.choices, required=False, default=Message.Channel.SMS)
    pupil = serializers.UUIDField(required=False, allow_null=True)
    stream = serializers.UUIDField(required=False, allow_null=True)
    class_level = serializers.UUIDField(required=False, allow_null=True)

    def validate_body(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Write a message first.")
        return value

    def validate(self, attrs):
        # Without these checks a "class" message with no class chosen fell
        # through to every pupil in the school.
        audience = attrs["audience_type"]
        if audience == Message.AudienceType.INDIVIDUAL and not attrs.get("pupil"):
            raise serializers.ValidationError({"pupil": "Choose the pupil whose guardians should receive this."})
        if audience == Message.AudienceType.CLASS and not (attrs.get("stream") or attrs.get("class_level")):
            raise serializers.ValidationError({"class_level": "Choose the class this message is for."})
        return attrs


class SendFeeReminderSerializer(serializers.Serializer):
    term = serializers.UUIDField()


class AnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["id", "title", "body", "audience_scope", "class_level", "publish_date", "expiry_date"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        if attrs.get("audience_scope") == Announcement.AudienceScope.CLASS and not attrs.get("class_level"):
            raise serializers.ValidationError({"class_level": "Choose which class this notice is for."})
        if attrs.get("audience_scope") == Announcement.AudienceScope.SCHOOL:
            attrs["class_level"] = None
        publish, expiry = attrs.get("publish_date"), attrs.get("expiry_date")
        if publish and expiry and expiry < publish:
            raise serializers.ValidationError({"expiry_date": "The expiry date is before the publish date."})
        return attrs


class HomeworkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Homework
        fields = ["id", "class_level", "stream", "subject", "term", "title", "description", "due_date"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        if not (attrs.get("class_level") or attrs.get("stream")):
            raise serializers.ValidationError({"class_level": "Choose the class or stream this homework is for."})
        return attrs


class CommunicationStatusSerializer(serializers.Serializer):
    sms_configured = serializers.BooleanField(help_text="False until an SMS vendor adapter is wired in; messages then stay queued.")
