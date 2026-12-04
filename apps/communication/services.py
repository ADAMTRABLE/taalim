"""
Multi-model writes for communication (Part 6, Assumption 17):
`send_message` touches Message + one MessageRecipient per guardian in
scope, and dispatch behavior depends on whether an SMS provider is
configured — none of that belongs in a viewset.
"""

from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.communication.models import Announcement, Homework, Message, MessageRecipient
from apps.communication.providers import get_sms_provider
from apps.core.audit import log_change
from apps.guardians.models import PupilGuardian
from apps.pupils.models import Enrollment, Pupil
from apps.staff.services import is_teacher_assigned


@transaction.atomic
def broadcast_announcement(
    *,
    title: str,
    body: str,
    audience_scope: str,
    actor: UserAccount,
    class_level=None,
    publish_date=None,
    expiry_date=None,
) -> Announcement:
    staff_profile = getattr(actor, "staff_profile", None)
    announcement = Announcement.objects.create(
        school_id=actor.school_id, title=title, body=body, audience_scope=audience_scope,
        class_level=class_level, publish_date=publish_date or timezone.now().date(),
        expiry_date=expiry_date, posted_by=staff_profile, created_by=actor,
    )
    return announcement


@transaction.atomic
def post_homework(
    *,
    subject,
    term,
    title: str,
    description: str,
    due_date,
    actor: UserAccount,
    class_level=None,
    stream=None,
) -> Homework:
    """Subject-teacher-scoped, same pattern as enter_scores — School Admin/Head Teacher may override."""
    can_override = actor.role in (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER)
    if not can_override:
        staff_profile = getattr(actor, "staff_profile", None)
        assigned = staff_profile and is_teacher_assigned(
            staff=staff_profile, subject_id=subject.id, term_id=term.id,
            stream_id=stream.id if stream else None, class_level_id=class_level.id if class_level else None,
        )
        if not assigned:
            raise PermissionDenied("You are not assigned to teach this subject/class for this term.")

    staff_profile = getattr(actor, "staff_profile", None)
    return Homework.objects.create(
        school_id=actor.school_id, class_level=class_level, stream=stream, subject=subject, term=term,
        title=title, description=description, due_date=due_date, posted_by=staff_profile, created_by=actor,
    )


def _resolve_recipient_guardians(*, school_id, audience_type, pupil=None, stream=None, class_level=None):
    if audience_type == Message.AudienceType.INDIVIDUAL:
        if not pupil:
            return PupilGuardian.objects.none()
        return PupilGuardian.objects.filter(pupil=pupil).select_related("guardian")

    enrollment_filter = {"status": Enrollment.Status.ACTIVE}
    if audience_type == Message.AudienceType.CLASS:
        if stream:
            enrollment_filter["stream"] = stream
        elif class_level:
            enrollment_filter["class_level"] = class_level
    # SCHOOL_WIDE: no additional filter — every actively enrolled pupil.

    pupil_ids = Enrollment.objects.filter(**enrollment_filter).values_list("pupil_id", flat=True)
    return PupilGuardian.objects.filter(pupil_id__in=pupil_ids).select_related("guardian")


@transaction.atomic
def send_message(
    *,
    body: str,
    audience_type: str,
    actor: UserAccount,
    channel: str = Message.Channel.SMS,
    trigger_type: str = Message.TriggerType.MANUAL,
    pupil: Pupil | None = None,
    stream=None,
    class_level=None,
) -> Message:
    """
    Creates the Message and one MessageRecipient per guardian in
    scope. If no SMS provider is configured (the current state — see
    providers.py), every recipient is left `queued`; nothing pretends
    to have been delivered. Once a provider is wired in, this function
    doesn't change — only `get_sms_provider()`'s return value does.
    """
    staff_profile = getattr(actor, "staff_profile", None)
    message = Message.objects.create(
        school_id=actor.school_id, channel=channel, audience_type=audience_type, body=body,
        sent_by=staff_profile, sent_at=timezone.now(), trigger_type=trigger_type, created_by=actor,
    )

    pupil_guardian_links = _resolve_recipient_guardians(
        school_id=actor.school_id, audience_type=audience_type, pupil=pupil, stream=stream, class_level=class_level,
    )

    provider = get_sms_provider()
    seen_guardian_ids = set()
    for link in pupil_guardian_links:
        if link.guardian_id in seen_guardian_ids:
            continue  # a guardian with multiple linked pupils in scope only gets one message
        seen_guardian_ids.add(link.guardian_id)

        recipient = MessageRecipient.objects.create(
            school_id=actor.school_id, message=message, guardian=link.guardian,
            delivery_status=MessageRecipient.DeliveryStatus.QUEUED,
        )

        if provider is not None and channel == Message.Channel.SMS and link.guardian.phone:
            result = provider.send_sms(phone=link.guardian.phone, body=body)
            recipient.delivery_status = (
                MessageRecipient.DeliveryStatus.SENT if result.get("status") == "sent"
                else MessageRecipient.DeliveryStatus.FAILED
            )
            recipient.provider_message_id = result.get("provider_message_id", "")
            recipient.save(update_fields=["delivery_status", "provider_message_id", "updated_at"])

    log_change(
        actor=actor, action="create", table_name="message", record_id=str(message.id),
        new_value={"audience_type": audience_type, "trigger_type": trigger_type, "recipient_count": len(seen_guardian_ids)},
        school_id=actor.school_id,
    )

    return message


def send_fee_reminder(*, term, actor: UserAccount) -> list[Message]:
    """Part 6's Communication app responsibility table: 'send_fee_reminder()'. Reuses the Phase 7 reporting selector."""
    from apps.reporting.selectors import outstanding_fees_report

    messages = []
    for row in outstanding_fees_report(term=term):
        pupil = Pupil.objects.get(id=row["pupil_id"])
        body = f"Reminder: {pupil.full_name} has an outstanding balance for {term.name}. Please settle at your earliest convenience."
        messages.append(
            send_message(
                body=body, audience_type=Message.AudienceType.INDIVIDUAL, actor=actor,
                trigger_type=Message.TriggerType.FEE_REMINDER, pupil=pupil,
            )
        )
    return messages
