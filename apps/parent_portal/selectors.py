"""
Read-side assembly of what a parent sees about one child. Money is whole
shillings (UGX has no minor unit), matching the rest of the API.

Visibility rules, stated once:
  * Results are shown only for terms where the school has published a
    report card for the pupil — a parent never sees marks a teacher is
    still entering.
  * Attendance counts only "present" as present, the same definition the
    school's own reports use, so the two screens can never disagree.
  * Reversed / pending / failed payments never reduce the balance.
"""

from __future__ import annotations

import datetime

from django.db.models import Sum

from apps.academics_structure.models import Term
from apps.assessments.models import ReportCard, TermResult
from apps.attendance.models import PupilAttendance
from apps.fees.models import Invoice
from apps.fees.services import get_outstanding_balance
from apps.guardians.models import PupilGuardian
from apps.payments.models import Payment, PaymentAllocation
from apps.pupils.models import Enrollment, Pupil
from apps.timetable.models import TimetableSlot

RECENT_ATTENDANCE_DAYS = 30


def can_pay(link: PupilGuardian) -> bool:
    return link.permission_level == PupilGuardian.PermissionLevel.FULL


def current_enrollment(pupil: Pupil) -> Enrollment | None:
    return (
        Enrollment.objects.filter(pupil=pupil, status=Enrollment.Status.ACTIVE)
        .select_related("class_level", "stream", "stream__class_level")
        .order_by("-created_at")
        .first()
    )


def class_label(enrollment: Enrollment | None) -> str:
    if enrollment is None:
        return ""
    if enrollment.stream_id:
        cls, stream = enrollment.stream.class_level.name, enrollment.stream.name
        # Schools name streams both ways ("Blue" and "P5 Blue"); don't print the class twice.
        return stream if stream.lower().startswith(cls.lower()) else f"{cls} {stream}"
    return enrollment.class_level.name if enrollment.class_level_id else ""


def child_summary(link: PupilGuardian) -> dict:
    pupil = link.pupil
    return {
        "id": str(pupil.id),
        "full_name": pupil.full_name,
        "admission_number": pupil.admission_number,
        "status": pupil.status,
        "class_name": class_label(current_enrollment(pupil)),
        "relationship": link.relationship_type,
        "can_pay": can_pay(link),
        "outstanding_balance": get_outstanding_balance(pupil),
    }


def _attendance(pupil: Pupil, today: datetime.date) -> dict:
    term = Term.objects.filter(is_current=True).first()
    qs = PupilAttendance.objects.filter(pupil=pupil)
    if term:
        qs = qs.filter(date__gte=term.start_date, date__lte=term.end_date)
    counts = {s: 0 for s in PupilAttendance.Status.values}
    for status in qs.values_list("status", flat=True):
        counts[status] += 1
    total = sum(counts.values())
    recent = (
        PupilAttendance.objects.filter(pupil=pupil, date__gte=today - datetime.timedelta(days=RECENT_ATTENDANCE_DAYS))
        .order_by("-date")
        .values("date", "status", "reason_code")
    )
    return {
        "term_name": term.name if term else "",
        "counts": counts,
        "days_marked": total,
        "percent_present": round(counts["present"] / total * 100, 1) if total else None,
        "recent": [{"date": r["date"].isoformat(), "status": r["status"], "reason": r["reason_code"]} for r in recent],
    }


def _fees(pupil: Pupil) -> dict:
    invoices = []
    for inv in Invoice.objects.filter(pupil=pupil).exclude(status=Invoice.Status.VOID).select_related("term").order_by("-term__start_date"):
        paid = (
            PaymentAllocation.objects.filter(invoice_line__invoice=inv, payment__status=Payment.Status.CONFIRMED)
            .aggregate(t=Sum("amount_minor_units"))["t"]
            or 0
        )
        invoices.append(
            {
                "id": str(inv.id),
                "term_name": inv.term.name,
                "total": inv.total_amount_minor_units,
                "paid": paid,
                "balance": inv.total_amount_minor_units - paid,
                "status": inv.status,
                "lines": [
                    {"description": l.description, "amount": l.amount_minor_units, "line_type": l.line_type}
                    for l in inv.lines.all().order_by("created_at")
                ],
            }
        )
    payments = [
        {
            "id": str(p.id),
            "amount": p.amount_minor_units,
            "method": p.method,
            "status": p.status,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            "created_at": p.created_at.isoformat(),
            "receipt_number": getattr(getattr(p, "receipt", None), "receipt_number", "") if p.status == Payment.Status.CONFIRMED else "",
        }
        for p in Payment.objects.filter(pupil=pupil).select_related("receipt").order_by("-created_at")[:20]
    ]
    from apps.payments.services import credit_available
    return {"balance": get_outstanding_balance(pupil), "credit": credit_available(pupil), "invoices": invoices, "payments": payments}


def _results(pupil: Pupil) -> list[dict]:
    published_term_ids = list(ReportCard.objects.filter(pupil=pupil).values_list("term_id", flat=True).distinct())
    out = []
    for term in Term.objects.filter(id__in=published_term_ids).select_related("academic_year").order_by("-start_date"):
        rows = TermResult.objects.filter(pupil=pupil, term=term).select_related("subject").order_by("subject__name")
        card = ReportCard.objects.filter(pupil=pupil, term=term).order_by("-version").first()
        out.append(
            {
                "term_id": str(term.id),
                "term_name": f"{term.academic_year.name} {term.name}",
                "attendance_percent": float(card.attendance_percent_snapshot) if card and card.attendance_percent_snapshot is not None else None,
                "class_teacher_comment": card.class_teacher_comment if card else "",
                "head_teacher_comment": card.head_teacher_comment if card else "",
                "conduct": card.conduct if card else "",
                "next_term_begins": card.next_term_begins.isoformat() if card and card.next_term_begins else None,
                "promotion_decision": card.promotion_decision if card else "",
                "promotion_reason": card.promotion_reason if card else "",
                "subjects": [
                    {
                        "subject": r.subject.name,
                        "final_score": float(r.final_score) if r.final_score is not None else None,
                        "grade": r.grade_label,
                        "class_position": r.class_position,
                    }
                    for r in rows
                ],
            }
        )
    return out


def _timetable(enrollment: Enrollment | None) -> list[dict]:
    term = Term.objects.filter(is_current=True).first()
    if not (enrollment and enrollment.stream_id and term):
        return []
    slots = (
        TimetableSlot.objects.filter(stream_id=enrollment.stream_id, term=term)
        .select_related("subject", "staff")
        .order_by("day_of_week", "period_number")
    )
    return [
        {
            "day": s.day_of_week,
            "period": s.period_number,
            "start": s.start_time.strftime("%H:%M"),
            "end": s.end_time.strftime("%H:%M"),
            "subject": s.subject.name,
            "teacher": f"{s.staff.first_name} {s.staff.last_name}",
            "room": s.room,
        }
        for s in slots
    ]


def _emergency(pupil: Pupil) -> dict:
    from apps.pupils.profile import get_profile
    p = get_profile(pupil)
    keys = ["emergency_name", "emergency_phone", "emergency_relationship", "emergency2_name", "emergency2_phone", "emergency2_relationship"]
    return {k: (getattr(p, k) if p else "") for k in keys}


def child_detail(link: PupilGuardian, today: datetime.date) -> dict:
    enrollment = current_enrollment(link.pupil)
    return {
        **child_summary(link),
        "attendance": _attendance(link.pupil, today),
        "fees": _fees(link.pupil),
        "results": _results(link.pupil),
        "timetable": _timetable(enrollment),
        "emergency": _emergency(link.pupil),
    }


def _class_level_id(enrollment: Enrollment | None):
    if enrollment is None:
        return None
    return enrollment.class_level_id or (enrollment.stream.class_level_id if enrollment.stream_id else None)


def notices_for_parent(links, today: datetime.date) -> list[dict]:
    """Notices a parent may read: school-wide, plus any aimed at a class one of their children is in."""
    from django.db.models import Q

    from apps.communication.models import Announcement

    levels = {_class_level_id(current_enrollment(l.pupil)) for l in links} - {None}
    qs = (
        Announcement.objects.filter(publish_date__lte=today)
        .filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=today))
        .filter(Q(audience_scope=Announcement.AudienceScope.SCHOOL) | Q(class_level_id__in=levels))
        .select_related("class_level")
        .order_by("-publish_date", "-created_at")[:50]
    )
    return [
        {
            "id": str(a.id), "title": a.title, "body": a.body, "publish_date": a.publish_date.isoformat(),
            "audience": "Whole school" if a.audience_scope == Announcement.AudienceScope.SCHOOL else a.class_level.name,
        }
        for a in qs
    ]


def homework_for_child(link: PupilGuardian, today: datetime.date) -> list[dict]:
    """Homework for the child's stream or class, due from last week onward."""
    from django.db.models import Q

    from apps.communication.models import Homework

    enrollment = current_enrollment(link.pupil)
    if enrollment is None:
        return []
    match = Q(stream_id=enrollment.stream_id) if enrollment.stream_id else Q(pk__in=[])
    level_id = _class_level_id(enrollment)
    if level_id:
        match |= Q(class_level_id=level_id, stream__isnull=True)
    qs = (
        Homework.objects.filter(match, due_date__gte=today - datetime.timedelta(days=7))
        .select_related("subject")
        .order_by("due_date")[:50]
    )
    return [
        {"id": str(h.id), "subject": h.subject.name, "title": h.title, "description": h.description, "due_date": h.due_date.isoformat()}
        for h in qs
    ]
