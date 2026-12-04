"""Parent comments on fees, attendance and marks, and the staff replies."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.core.audit import log_change
from apps.guardians.models import ParentFeedback
from apps.staff.assignments import teacher_scope_pupil_ids

ALL_TOPICS_ROLES = ("school_admin", "head_teacher", "deputy_head_teacher")


def send(*, user, guardian, pupil, topic: str, message: str) -> ParentFeedback:
    if topic not in ParentFeedback.Topic.values:
        raise ValidationError("Choose what your comment is about.")
    message = (message or "").strip()
    if len(message) < 3:
        raise ValidationError("Write your comment first.")
    fb = ParentFeedback.objects.create(school_id=user.school_id, guardian=guardian, pupil=pupil, topic=topic, message=message[:1000])
    log_change(actor=user, action="create", table_name="parent_feedback", record_id=str(fb.id), previous_value=None,
               new_value={"topic": topic, "pupil": str(pupil.id)}, school_id=user.school_id)
    return fb


def visible_to(user):
    qs = ParentFeedback.objects.select_related("pupil", "guardian", "replied_by")
    if user.role in ALL_TOPICS_ROLES:
        return qs
    if user.role == "bursar":
        return qs.filter(topic="fees")
    if user.role == "registrar":
        return qs.filter(topic="other")
    scope = teacher_scope_pupil_ids(user)
    if scope is not None:
        return qs.filter(topic__in=("attendance", "marks"), pupil_id__in=scope)
    return qs.none()


def reply(*, actor, fb: ParentFeedback, text: str) -> ParentFeedback:
    if not visible_to(actor).filter(pk=fb.pk).exists():
        raise PermissionDenied("This comment is not yours to answer.")
    text = (text or "").strip()
    if not text:
        raise ValidationError("Write a reply.")
    fb.reply, fb.replied_by, fb.replied_at = text[:1000], actor, timezone.now()
    fb.save(update_fields=["reply", "replied_by", "replied_at", "updated_at"])
    log_change(actor=actor, action="update", table_name="parent_feedback", record_id=str(fb.id), previous_value=None,
               new_value={"replied": True}, school_id=actor.school_id)
    return fb


def row(fb: ParentFeedback) -> dict:
    return {
        "id": str(fb.id), "pupil": str(fb.pupil_id), "pupil_name": f"{fb.pupil.first_name} {fb.pupil.last_name}",
        "parent": f"{fb.guardian.first_name} {fb.guardian.last_name}", "phone": fb.guardian.phone,
        "topic": fb.topic, "message": fb.message, "reply": fb.reply,
        "replied_by": fb.replied_by.username_or_phone if fb.replied_by_id else "", "replied_at": fb.replied_at, "created_at": fb.created_at,
    }
