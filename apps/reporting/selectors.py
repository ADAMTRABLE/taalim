"""
Part 13's report catalog, implemented as read-only selectors querying
across every domain app — the `reporting` app owns no models of its
own (Part 6's architecture decision), so nothing here writes anything.

Each function returns plain dicts/lists (not model instances) since
these are aggregate/cross-model views, not CRUD on a single resource —
serializing them is just `Response(data)` at the view layer, no DRF
ModelSerializer needed.
"""

from __future__ import annotations

import datetime

from django.db.models import Avg, Count, Max, Min, Sum

from apps.assessments.models import TermResult
from apps.attendance.models import PupilAttendance
from apps.fees.models import Invoice
from apps.payments.models import Payment, PaymentAllocation
from apps.pupils.models import AdmissionApplication, Enrollment, Pupil, Transfer
from apps.staff.models import Staff

# ------------------------------------------------------------------
# Academic reports
# ------------------------------------------------------------------


def class_results_report(*, term, stream=None, class_level=None) -> list[dict]:
    """Every pupil's result across every subject for a class/stream, for one term."""
    enrollment_filter = {"academic_year": term.academic_year, "status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    elif class_level:
        enrollment_filter["class_level"] = class_level

    pupil_ids = Enrollment.objects.filter(**enrollment_filter).values_list("pupil_id", flat=True)
    results = TermResult.objects.filter(pupil_id__in=pupil_ids, term=term).select_related("pupil", "subject")

    return [
        {
            "pupil": r.pupil.full_name,
            "pupil_id": str(r.pupil_id),
            "subject": r.subject.name,
            "final_score": r.final_score,
            "grade_label": r.grade_label,
            "class_position": r.class_position,
            "is_locked": r.is_locked,
        }
        for r in results
    ]


def subject_performance_report(*, term, subject) -> dict:
    """Aggregate stats for one subject in one term — average/highest/lowest, plus a simple pass-rate (>=50)."""
    results = TermResult.objects.filter(term=term, subject=subject, final_score__isnull=False)
    aggregates = results.aggregate(average=Avg("final_score"), highest=Max("final_score"), lowest=Min("final_score"))
    total = results.count()
    passing = results.filter(final_score__gte=50).count()

    return {
        "subject": subject.name,
        "term": term.name,
        "pupil_count": total,
        "average_score": aggregates["average"],
        "highest_score": aggregates["highest"],
        "lowest_score": aggregates["lowest"],
        "pass_rate_percent": round((passing / total) * 100, 1) if total else None,
    }


def individual_pupil_performance_report(*, pupil: Pupil) -> list[dict]:
    """Full academic history for one pupil — every TermResult across every term/subject (Part 13: "performance trends")."""
    results = TermResult.objects.filter(pupil=pupil).select_related("term", "subject").order_by("term__academic_year", "term__sequence")
    return [
        {
            "term": r.term.name,
            "academic_year": r.term.academic_year.name,
            "subject": r.subject.name,
            "final_score": r.final_score,
            "grade_label": r.grade_label,
            "class_position": r.class_position,
        }
        for r in results
    ]


# ------------------------------------------------------------------
# Attendance reports
# ------------------------------------------------------------------


def daily_attendance_report(*, date, stream=None, class_level=None) -> dict:
    enrollment_filter = {"status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    elif class_level:
        enrollment_filter["class_level"] = class_level

    pupil_ids = Enrollment.objects.filter(**enrollment_filter).values_list("pupil_id", flat=True)
    records = PupilAttendance.objects.filter(pupil_id__in=pupil_ids, date=date).select_related("pupil")

    counts = records.values("status").annotate(count=Count("id"))
    return {
        "date": date,
        "counts": {c["status"]: c["count"] for c in counts},
        "records": [{"pupil": r.pupil.full_name, "pupil_id": str(r.pupil_id), "status": r.status} for r in records],
    }


def attendance_summary_report(*, start_date, end_date, stream=None, class_level=None) -> list[dict]:
    """Per-pupil attendance percentage over a date range — feeds report cards (Stage 1 §18) and standalone review."""
    enrollment_filter = {"status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    elif class_level:
        enrollment_filter["class_level"] = class_level

    from django.db.models import Count, Q

    pupil_ids = Enrollment.objects.filter(**enrollment_filter).values("pupil_id")
    counts = {
        r["pupil_id"]: r
        for r in PupilAttendance.objects.filter(pupil_id__in=pupil_ids, date__gte=start_date, date__lte=end_date)
        .values("pupil_id")
        .annotate(total=Count("id"), present=Count("id", filter=Q(status__in=[PupilAttendance.Status.PRESENT, PupilAttendance.Status.LATE])))
    }
    report = []
    for pupil in Pupil.objects.filter(id__in=pupil_ids).order_by("last_name", "first_name"):
        c = counts.get(pupil.id, {"total": 0, "present": 0})
        report.append(
            {
                "pupil": pupil.full_name,
                "pupil_id": str(pupil.id),
                "days_recorded": c["total"],
                "days_present": c["present"],
                "attendance_percent": round((c["present"] / c["total"]) * 100, 1) if c["total"] else None,
            }
        )
    return report


# ------------------------------------------------------------------
# Finance reports
# ------------------------------------------------------------------


def fee_collection_report(*, term) -> dict:
    invoices = Invoice.objects.filter(term=term).exclude(status=Invoice.Status.VOID)
    total_invoiced = invoices.aggregate(total=Sum("total_amount_minor_units"))["total"] or 0

    total_collected = sum(
        PaymentAllocation.objects.filter(
            invoice_line__invoice__term=term, payment__status=Payment.Status.CONFIRMED
        ).values_list("amount_minor_units", flat=True)
    )

    return {
        "term": term.name,
        "total_invoiced_minor_units": total_invoiced,
        "total_collected_minor_units": total_collected,
        "collection_rate_percent": round((total_collected / total_invoiced) * 100, 1) if total_invoiced else None,
        "invoice_count": invoices.count(),
    }


def outstanding_fees_report(*, term=None) -> list[dict]:
    """Every pupil with a balance still owed — Part 13's 'outstanding fees' / 'fee balances' report.

    Two aggregate queries however many pupils there are (it used to ask the database twice per pupil). With a term,
    the balance is that term's: what was invoiced for it minus what confirmed payments settled against it.
    """
    from django.db.models import Sum

    from apps.payments.models import PaymentAllocation

    invoices = Invoice.objects.exclude(status=Invoice.Status.VOID)
    if term:
        invoices = invoices.filter(term=term)
    invoiced = dict(invoices.values_list("pupil_id").annotate(t=Sum("total_amount_minor_units")))
    paid = dict(
        PaymentAllocation.objects.filter(invoice_line__invoice__in=invoices, payment__status=Payment.Status.CONFIRMED)
        .values_list("invoice_line__invoice__pupil_id").annotate(t=Sum("amount_minor_units"))
    )
    owing = {pid: total - (paid.get(pid) or 0) for pid, total in invoiced.items()}
    owing = {pid: bal for pid, bal in owing.items() if bal > 0}
    names = {p["id"]: p for p in Pupil.objects.filter(id__in=owing).values("id", "first_name", "last_name", "other_names")}
    report = []
    for pid, bal in owing.items():
        n = names.get(pid)
        full = f'{n["first_name"]} {n["last_name"]}' if n else ""
        report.append({"pupil": full, "pupil_id": str(pid), "outstanding_minor_units": bal})
    return sorted(report, key=lambda r: r["outstanding_minor_units"], reverse=True)


def payment_history_report(*, pupil: Pupil) -> list[dict]:
    payments = Payment.objects.filter(pupil=pupil).order_by("-paid_at")
    return [
        {
            "amount_minor_units": p.amount_minor_units,
            "method": p.method,
            "status": p.status,
            "paid_at": p.paid_at,
            "receipt_number": getattr(getattr(p, "receipt", None), "receipt_number", None),
        }
        for p in payments
    ]


def daily_collections_report(*, date) -> dict:
    payments = Payment.objects.filter(paid_at__date=date, status=Payment.Status.CONFIRMED)
    total = payments.aggregate(total=Sum("amount_minor_units"))["total"] or 0
    return {"date": date, "total_collected_minor_units": total, "payment_count": payments.count()}


def payment_method_breakdown_report(*, term) -> list[dict]:
    breakdown = (
        Payment.objects.filter(pupil__invoices__term=term, status=Payment.Status.CONFIRMED)
        .values("method")
        .annotate(total=Sum("amount_minor_units"), count=Count("id"))
        .distinct()
    )
    return list(breakdown)


# ------------------------------------------------------------------
# Administration reports
# ------------------------------------------------------------------


def pupil_register_report(*, class_level=None, stream=None) -> list[dict]:
    enrollment_filter = {"status": Enrollment.Status.ACTIVE}
    if stream:
        enrollment_filter["stream"] = stream
    elif class_level:
        enrollment_filter["class_level"] = class_level

    enrollments = Enrollment.objects.filter(**enrollment_filter).select_related("pupil", "class_level", "stream__class_level")
    return [
        {
            "pupil": e.pupil.full_name, "pupil_id": str(e.pupil_id), "admission_number": e.pupil.admission_number,
            "class_level": (e.stream.class_level.name if e.stream else (e.class_level.name if e.class_level else None)),
            "stream": e.stream.name if e.stream else None,
            "label": e.stream.label if e.stream else (e.class_level.name if e.class_level else ""),
        }
        for e in enrollments
    ]


def staff_register_report() -> list[dict]:
    return [
        {
            "staff": s.full_name, "staff_number": s.staff_number, "job_title": s.job_title,
            "employment_status": s.employment_status, "role": s.user_account.role,
        }
        for s in Staff.objects.select_related("user_account").all()
    ]


def class_list_report(*, class_level=None, stream=None) -> list[dict]:
    return pupil_register_report(class_level=class_level, stream=stream)


def transfers_report(*, start_date=None, end_date=None) -> list[dict]:
    transfers = Transfer.objects.select_related("pupil").all()
    if start_date:
        transfers = transfers.filter(transfer_date__gte=start_date)
    if end_date:
        transfers = transfers.filter(transfer_date__lte=end_date)
    return [
        {
            "pupil": t.pupil.full_name, "transfer_type": t.transfer_type, "transfer_date": t.transfer_date,
            "destination_school_name": t.destination_school_name, "reason": t.reason,
        }
        for t in transfers
    ]


def admissions_report(*, status=None) -> list[dict]:
    applications = AdmissionApplication.objects.all()
    if status:
        applications = applications.filter(status=status)
    return [
        {
            "prospective_pupil_name": a.prospective_pupil_name, "status": a.status,
            "desired_class_level": a.desired_class_level.name if a.desired_class_level else None,
            "decision_date": a.decision_date,
        }
        for a in applications
    ]
