"""
Daily register marking, bulk class marking, and the offline-sync
reconciliation logic from Part 15: "Queued actions are tagged with a
client-generated idempotency key and a local timestamp; on sync, the
server applies them in timestamp order and rejects ... any action that
conflicts with a server-side change made in the meantime ... conflicts
are surfaced for manual resolution, not silently auto-merged."
"""

from __future__ import annotations

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.attendance.models import PupilAttendance
from apps.core.audit import log_change
from apps.pupils.models import Enrollment, Pupil
from apps.staff.models import TeacherAssignment


def _get_active_enrollment(pupil: Pupil) -> Enrollment:
    enrollment = Enrollment.objects.filter(pupil=pupil, status=Enrollment.Status.ACTIVE).first()
    if not enrollment:
        raise ValidationError(f"{pupil.full_name} has no active enrollment — cannot mark attendance.")
    return enrollment


def _is_authorized(*, actor: UserAccount, term, stream=None, class_level=None) -> bool:
    """
    Attendance is marked by the class teacher (Stage 2 §4.5), with
    School Admin/Head Teacher override — the same override pattern as
    marks entry (Part 3's permission matrix).
    """
    if actor.role in (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER):
        return True

    staff_profile = getattr(actor, "staff_profile", None)
    if not staff_profile:
        return False

    qs = TeacherAssignment.objects.filter(staff=staff_profile, term=term, is_class_teacher=True)
    if stream:
        qs = qs.filter(stream=stream)
    elif class_level:
        qs = qs.filter(class_level=class_level)
    else:
        return False
    return qs.exists()


def assert_can_mark(*, actor: UserAccount, term, date, stream=None, class_level=None) -> None:
    """Who may take the register, for which term, on which day.

    * The term must be open and the date must fall inside it (and not be in the future).
    * Head teacher / administrator: any class.
    * A teacher: only a class they are the class teacher of, or one they have a lesson with on that weekday
      (so the teacher who sees the class only on Tuesdays can mark Tuesday, and nobody else can).
      Where a stream has no timetable at all, any teacher assigned to it may mark.
    """
    if term.status == "closed":
        raise ValidationError(f"{term.name} is closed, so its attendance can no longer be changed.")
    start, end = (d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d)) for d in (term.start_date, term.end_date))
    if date < start or date > end:
        raise ValidationError(f"{date:%d %b %Y} is outside {term.name} ({start:%d %b} to {end:%d %b %Y}).")
    if date > datetime.date.today():
        raise ValidationError("Attendance cannot be marked for a future date.")
    if actor.role in (UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER):
        return
    if _is_authorized(actor=actor, term=term, stream=stream, class_level=class_level):
        return
    staff_profile = getattr(actor, "staff_profile", None)
    if staff_profile and (stream or class_level):
        from apps.timetable.models import TimetableSlot

        from django.db.models import Q
        stream_ids = [stream.id] if stream else list(class_level.streams.values_list("id", flat=True))
        level_id = stream.class_level_id if stream else class_level.id
        scoped = TimetableSlot.objects.filter(term=term).filter(Q(stream_id__in=stream_ids) | Q(class_level_id=level_id, stream__isnull=True))
        if scoped.exists():
            if scoped.filter(staff=staff_profile, day_of_week=date.isoweekday()).exists():
                return
            raise PermissionDenied("You have no lesson with this class on that day, so you cannot mark its register.")
        taught = TeacherAssignment.objects.filter(staff=staff_profile, term=term)
        taught = taught.filter(stream=stream) if stream else taught.filter(class_level=class_level)
        if taught.exists():
            return
    raise PermissionDenied("This class is not assigned to you this term.")


@transaction.atomic
def mark_attendance(
    *, pupil: Pupil, date, status: str, actor: UserAccount, reason_code: str = ""
) -> PupilAttendance:
    """Single-pupil mark/correct. A pre-existing record for the same day is a correction, and gets audited."""
    enrollment = _get_active_enrollment(pupil)
    staff_profile = getattr(actor, "staff_profile", None)

    existing = PupilAttendance.objects.filter(pupil=pupil, date=date).first()
    previous_value = {"status": existing.status} if existing else None

    record, _created = PupilAttendance.objects.update_or_create(
        pupil=pupil,
        date=date,
        defaults={
            "school_id": pupil.school_id,
            "enrollment": enrollment,
            "status": status,
            "reason_code": reason_code,
            "marked_by": staff_profile,
        },
    )

    if existing:
        # Correction to an already-marked day — audited per Stage 2 §4.5
        # ("once a day closes, edits require an audited correction, not
        # silent overwrite").
        log_change(
            actor=actor, action="update", table_name="pupil_attendance", record_id=str(record.id),
            previous_value=previous_value, new_value={"status": status}, school_id=pupil.school_id,
        )

    return record


@transaction.atomic
def bulk_mark_class_attendance(
    *,
    date,
    entries: list[dict],
    actor: UserAccount,
    term,
    stream=None,
    class_level=None,
) -> list[PupilAttendance]:
    """
    The primary teacher workflow: mark a whole stream/class's register
    in one call (Part 8's endpoint example). `entries` is a list of
    {"pupil": Pupil, "status": str, "reason_code": str}.
    """
    assert_can_mark(actor=actor, term=term, date=date, stream=stream, class_level=class_level)

    return [
        mark_attendance(
            pupil=entry["pupil"], date=date, status=entry["status"],
            actor=actor, reason_code=entry.get("reason_code", ""),
        )
        for entry in entries
    ]


@transaction.atomic
def sync_offline_attendance(
    *,
    entries: list[dict],
    actor: UserAccount,
    term,
    stream=None,
    class_level=None,
) -> dict:
    """
    Reconciles a batch of offline-queued attendance actions. Each entry:
    {"pupil": Pupil, "date": date, "status": str, "reason_code": str,
     "client_timestamp": datetime, "idempotency_key": str}

    Processed in client_timestamp order. A conflict — the server-side
    record was changed AFTER this action was queued on the device — is
    never silently overwritten; it's reported back for manual
    resolution (Part 15). A retried submission (same idempotency_key
    already applied) is a safe no-op, not a duplicate or an error.
    """
    for d in {e["date"] for e in entries}:
        assert_can_mark(actor=actor, term=term, date=d, stream=stream, class_level=class_level)

    applied: list[PupilAttendance] = []
    conflicts: list[dict] = []

    # Snapshot server state ONCE, before applying anything in this
    # batch. Conflict detection must ask "did someone else change this
    # record before this sync batch even started" — not "did an
    # earlier entry in THIS SAME batch change it," which would produce
    # false conflicts between two offline entries for the same pupil
    # queued minutes apart on the same device.
    sorted_entries = sorted(entries, key=lambda e: e["client_timestamp"])
    pupil_date_pairs = {(e["pupil"].id, e["date"]) for e in sorted_entries}
    snapshot = {
        (record.pupil_id, record.date): record.updated_at
        for record in PupilAttendance.objects.filter(
            pupil_id__in=[p for p, _ in pupil_date_pairs], date__in=[d for _, d in pupil_date_pairs]
        )
    }

    for entry in sorted_entries:
        idempotency_key = entry.get("idempotency_key", "")

        if idempotency_key:
            already_applied = PupilAttendance.objects.filter(
                school_id=entry["pupil"].school_id, idempotency_key=idempotency_key
            ).first()
            if already_applied:
                applied.append(already_applied)
                continue

        key = (entry["pupil"].id, entry["date"])
        server_updated_at = snapshot.get(key)
        if server_updated_at is not None and server_updated_at > entry["client_timestamp"]:
            # Someone (or another device) changed this record BEFORE
            # this sync batch started — don't clobber it silently.
            existing = PupilAttendance.objects.get(pupil=entry["pupil"], date=entry["date"])
            conflicts.append(
                {
                    "pupil": entry["pupil"],
                    "date": entry["date"],
                    "reason": "server_record_changed_after_client_queued_action",
                    "server_status": existing.status,
                    "attempted_status": entry["status"],
                }
            )
            continue

        record = mark_attendance(
            pupil=entry["pupil"], date=entry["date"], status=entry["status"],
            actor=actor, reason_code=entry.get("reason_code", ""),
        )
        record.is_offline_captured = True
        record.synced_at = timezone.now()
        if idempotency_key:
            record.idempotency_key = idempotency_key
        record.save(update_fields=["is_offline_captured", "synced_at", "idempotency_key", "updated_at"])
        applied.append(record)

    return {"applied": applied, "conflicts": conflicts}
