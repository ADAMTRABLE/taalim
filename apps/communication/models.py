"""
Stage 2 §4.8 — Communication.

Confirmed decision (Part 19): the SMS vendor is deliberately deferred
— this app is built entirely against `SMSProviderInterface`
(providers.py), with no default adapter wired in. `Announcement` and
`Homework` are ordinary in-app records that work completely without
any SMS provider at all; `Message`/`MessageRecipient` are the
SMS-specific piece, and their `delivery_status` simply stays `queued`
until a provider is plugged in — no other code changes needed then
(the roadmap's own Phase 9 Definition of Done).
"""

from django.db import models

from apps.core.models import TenantScopedModel


class Message(TenantScopedModel):
    class Channel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"
        PUSH = "push", "Push"

    class AudienceType(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        CLASS = "class", "Class"
        SCHOOL_WIDE = "school_wide", "School-wide"

    class TriggerType(models.TextChoices):
        MANUAL = "manual", "Manual"
        FEE_REMINDER = "fee_reminder", "Fee Reminder"
        ABSENCE_ALERT = "absence_alert", "Absence Alert"
        RESULTS_PUBLISHED = "results_published", "Results Published"

    channel = models.CharField(max_length=16, choices=Channel.choices, default=Channel.SMS)
    audience_type = models.CharField(max_length=16, choices=AudienceType.choices)
    body = models.TextField()
    sent_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    trigger_type = models.CharField(max_length=20, choices=TriggerType.choices, default=TriggerType.MANUAL)

    def __str__(self) -> str:
        return f"{self.get_channel_display()} — {self.audience_type} ({self.trigger_type})"


class MessageRecipient(TenantScopedModel):
    class DeliveryStatus(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="recipients")
    guardian = models.ForeignKey("guardians.Guardian", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    staff = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    delivery_status = models.CharField(max_length=16, choices=DeliveryStatus.choices, default=DeliveryStatus.QUEUED)
    provider_message_id = models.CharField(max_length=128, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(guardian__isnull=False) | models.Q(staff__isnull=False),
                name="message_recipient_requires_guardian_or_staff",
            ),
        ]

    def __str__(self) -> str:
        recipient = self.guardian or self.staff
        return f"{self.message_id} -> {recipient} ({self.delivery_status})"


class Announcement(TenantScopedModel):
    class AudienceScope(models.TextChoices):
        SCHOOL = "school", "School-wide"
        CLASS = "class", "Class"

    title = models.CharField(max_length=200)
    body = models.TextField()
    audience_scope = models.CharField(max_length=16, choices=AudienceScope.choices, default=AudienceScope.SCHOOL)
    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="announcements"
    )
    publish_date = models.DateField()
    expiry_date = models.DateField(null=True, blank=True)
    posted_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(audience_scope="school") | models.Q(class_level__isnull=False),
                name="class_scoped_announcement_requires_class_level",
            ),
        ]
        ordering = ["-publish_date"]

    def __str__(self) -> str:
        return self.title


class Homework(TenantScopedModel):
    """
    Stage 2 §4.8 lists only `stream`/`subject` — `term` is added here
    (not in the original schema note) since authorization needs it:
    posting homework is subject-teacher-scoped, the same pattern as
    `enter_scores`/attendance marking, and TeacherAssignment is
    declared per term (Stage 2 §4.4).
    """

    class_level = models.ForeignKey(
        "academics_structure.ClassLevel", null=True, blank=True, on_delete=models.CASCADE, related_name="homework_set"
    )
    stream = models.ForeignKey(
        "academics_structure.Stream", null=True, blank=True, on_delete=models.CASCADE, related_name="homework_set"
    )
    subject = models.ForeignKey("academics_structure.Subject", on_delete=models.CASCADE, related_name="homework_set")
    term = models.ForeignKey("academics_structure.Term", on_delete=models.CASCADE, related_name="homework_set")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    due_date = models.DateField()
    posted_by = models.ForeignKey("staff.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(class_level__isnull=False) | models.Q(stream__isnull=False),
                name="homework_requires_class_level_or_stream",
            ),
        ]
        ordering = ["-due_date"]

    def __str__(self) -> str:
        return f"{self.title} ({self.subject.name})"
