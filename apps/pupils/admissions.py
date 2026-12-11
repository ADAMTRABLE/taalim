"""
Admissions pipeline (Step 3b).

submitted -> [waitlisted] -> offered -> accepted (a Pupil exists) ; rejected / withdrawn on the way.

* Duplicates: the same child entered twice (an application against an existing pupil or another application) is
  caught by name similarity plus date of birth, or a near-identical name on the same guardian phone. The server
  refuses until the registrar confirms it is a different child.
* Seats: a class with a capacity (per stream, or per class for an unstreamed class) counts enrolled pupils plus
  outstanding offers. A full class cannot receive an offer or an admission; the child goes on the waiting list,
  which is ordered by application date.
* Admitting from an application creates the pupil and enrolment, and links the guardian (reusing an existing
  guardian with the same phone so a parent with several children has one account).
"""
from __future__ import annotations

import datetime
import re
from difflib import SequenceMatcher

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.academics_structure.models import AcademicYear, ClassLevel, Stream
from apps.core.audit import log_change
from apps.guardians.models import Guardian, PupilGuardian
from apps.guardians.services import link_guardian_to_pupil
from apps.pupils.models import AdmissionApplication as App
from apps.pupils.models import Enrollment, Pupil
from apps.pupils.services import admit_pupil

S = App.Status
OPEN = (S.SUBMITTED, S.REVIEWED, S.WAITLISTED, S.OFFERED)


def _norm(*parts) -> str:
    """Lower-case letters only, words sorted, so "Okello John Peter" == "John Peter Okello"."""
    words = re.sub(r"[^a-z ]", "", " ".join(p for p in parts if p).lower()).split()
    return " ".join(sorted(words))


def _digits(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-9:] if len(d) >= 9 else d  # 0700 111 222 == +256 700 111 222


def find_duplicates(*, first_name, last_name, other_names="", date_of_birth=None, guardian_phone="",
                    exclude_application=None, exclude_pupil=None) -> list[dict]:
    """Existing pupils and open applications that look like this child. Word order does not matter."""
    me = _norm(first_name, last_name, other_names)
    phone = _digits(guardian_phone)
    out = []

    def judge(name, dob, their_phone):
        sim = SequenceMatcher(None, me, name).ratio()
        if dob and date_of_birth and dob == date_of_birth and sim >= 0.8:
            return f"same date of birth and a very similar name ({sim:.0%})"
        if phone and their_phone and phone == their_phone and sim >= 0.9:
            return f"same guardian phone and a near-identical name ({sim:.0%})"
        if sim >= 0.97 and not (dob and date_of_birth and dob != date_of_birth):
            return "the same name"
        return ""

    pupils = Pupil.objects.exclude(status=Pupil.Status.WITHDRAWN)
    if exclude_pupil:
        pupils = pupils.exclude(pk=exclude_pupil.pk)
    guardian_phones = {}
    for pg in PupilGuardian.objects.select_related("guardian").filter(pupil__in=pupils):
        guardian_phones.setdefault(pg.pupil_id, set()).add(_digits(pg.guardian.phone))
    for p in pupils:
        why = judge(_norm(p.first_name, p.last_name, p.other_names), p.date_of_birth,
                    phone if phone in guardian_phones.get(p.id, ()) else "")
        if why:
            out.append({"kind": "pupil", "id": str(p.id), "name": p.full_name, "ref": p.admission_number, "status": p.status, "why": why})
    apps = App.objects.filter(status__in=OPEN)
    if exclude_application:
        apps = apps.exclude(pk=exclude_application.pk)
    for a in apps:
        why = judge(_norm(a.first_name, a.last_name, a.other_names) or _norm(a.prospective_pupil_name), a.date_of_birth, _digits(a.guardian_contact))
        if why:
            out.append({"kind": "application", "id": str(a.id), "name": a.prospective_pupil_name, "ref": a.reference, "status": a.status, "why": why})
    return out


def suggest_admission_number(school, year: AcademicYear) -> str:
    """Next number in the school's own pattern, e.g. KJS/26/005 -> KJS/26/006."""
    prefix = f"{school.short_code.upper()}/{year.start_date.year % 100:02d}/"
    best, width = 0, 3
    for n in Pupil.objects.filter(admission_number__startswith=prefix).values_list("admission_number", flat=True):
        tail = n[len(prefix):]
        if tail.isdigit():
            best, width = max(best, int(tail)), max(width, len(tail))
    return f"{prefix}{best + 1:0{width}d}"


def _capacity_of(class_level, stream):
    if stream is not None:
        return stream.capacity
    return class_level.capacity if class_level is not None else None


def seats_left(*, year: AcademicYear, class_level: ClassLevel | None, stream: Stream | None = None, ignore: App | None = None):
    """None = unlimited. Counts enrolled pupils and outstanding offers for that class and year."""
    cap = _capacity_of(class_level, stream)
    if cap is None:
        return None
    enrolled = Enrollment.objects.filter(academic_year=year, status=Enrollment.Status.ACTIVE)
    enrolled = enrolled.filter(stream=stream) if stream else enrolled.filter(Q(class_level=class_level) | Q(stream__class_level=class_level))
    offers = App.objects.filter(status=S.OFFERED, desired_academic_year=year, desired_class_level=class_level or stream.class_level)
    if ignore:
        offers = offers.exclude(pk=ignore.pk)
    return cap - enrolled.count() - offers.count()


def _label(class_level, stream):
    return stream.name if stream else class_level.name


def _require_seat(year, class_level, stream, ignore=None):
    left = seats_left(year=year, class_level=class_level, stream=stream, ignore=ignore)
    if left is not None and left <= 0:
        raise ValidationError(f"{_label(class_level, stream)} is full for {year.name}. Put the child on the waiting list, or raise the class capacity in Setup.")


def _snap(a: App) -> dict:
    return {"name": a.prospective_pupil_name, "status": a.status, "class": str(a.desired_class_level_id) if a.desired_class_level_id else None}


def _next_reference(today: datetime.date) -> str:
    prefix = f"ADM-{today.year}-"
    nums = [int(r[len(prefix):]) for r in App.objects.filter(reference__startswith=prefix).values_list("reference", flat=True) if r[len(prefix):].isdigit()]
    return f"{prefix}{(max(nums) if nums else 0) + 1:04d}"


@transaction.atomic
def create_application(*, actor, confirm_duplicate: bool = False, **d) -> App:
    first, last = d.get("first_name", "").strip(), d.get("last_name", "").strip()
    if not first or not last:
        raise ValidationError("Enter the child's first and last name.")
    if d.get("date_of_birth") and d["date_of_birth"] > datetime.date.today():
        raise ValidationError("The date of birth is in the future.")
    dupes = find_duplicates(first_name=first, last_name=last, other_names=d.get("other_names", ""), date_of_birth=d.get("date_of_birth"), guardian_phone=d.get("guardian_contact", ""))
    if dupes and not confirm_duplicate:
        e = ValidationError("This child may already be in the system: " + "; ".join(f"{x['name']} ({x['ref'] or x['kind']}) — {x['why']}" for x in dupes[:3]) + ". If this is a different child, confirm and save again.")
        e.duplicates = dupes
        raise e
    today = datetime.date.today()
    a = App.objects.create(
        school_id=actor.school_id, reference=_next_reference(today), applied_on=d.pop("applied_on", None) or today,
        prospective_pupil_name=f"{first} {last}", first_name=first, last_name=last, created_by=actor,
        **{k: v for k, v in d.items() if k not in ("first_name", "last_name")})
    log_change(actor=actor, action="create", table_name="admission_application", record_id=str(a.id), new_value=_snap(a), school_id=actor.school_id)
    return a


_ALLOWED = {
    S.SUBMITTED: {S.WAITLISTED, S.OFFERED, S.REJECTED, S.WITHDRAWN},
    S.REVIEWED: {S.WAITLISTED, S.OFFERED, S.REJECTED, S.WITHDRAWN},
    S.WAITLISTED: {S.OFFERED, S.REJECTED, S.WITHDRAWN},
    S.OFFERED: {S.WAITLISTED, S.REJECTED, S.WITHDRAWN},
    S.REJECTED: {S.SUBMITTED}, S.WITHDRAWN: {S.SUBMITTED},
}


@transaction.atomic
def move(*, actor, application: App, to: str, reason: str = "") -> App:
    to = S(to)
    if to not in _ALLOWED.get(S(application.status), set()):
        raise ValidationError(f"An application that is “{application.get_status_display()}” cannot be moved to “{S(to).label}”.")
    if to in (S.REJECTED, S.WITHDRAWN) and not reason.strip():
        raise ValidationError("Say why.")
    if to == S.OFFERED:
        if not application.desired_class_level_id or not application.desired_academic_year_id:
            raise ValidationError("Choose the class and academic year before offering a place.")
        _require_seat(application.desired_academic_year, application.desired_class_level, None, ignore=application)
    before = _snap(application)
    application.status = to
    application.decision_date = datetime.date.today() if to != S.SUBMITTED else None
    application.decision_reason = reason.strip() if to in (S.REJECTED, S.WITHDRAWN) else ""
    application.save()
    log_change(actor=actor, action="update", table_name="admission_application", record_id=str(application.id),
               previous_value=before, new_value={**_snap(application), "reason": reason.strip()}, school_id=actor.school_id)
    return application


def waiting_list(application: App) -> int | None:
    """1-based place in the queue for the same class and year; None when not waitlisted."""
    if application.status != S.WAITLISTED:
        return None
    queue = App.objects.filter(status=S.WAITLISTED, desired_class_level=application.desired_class_level,
                               desired_academic_year=application.desired_academic_year).order_by("applied_on", "created_at")
    for i, a in enumerate(queue, 1):
        if a.pk == application.pk:
            return i
    return None


@transaction.atomic
def admit_from_application(*, actor, application: App, admission_number: str, academic_year: AcademicYear,
                           class_level: ClassLevel | None, stream: Stream | None, admission_date=None, confirm_duplicate=False) -> Pupil:
    if application.status not in OPEN:
        raise ValidationError(f"This application is “{application.get_status_display()}”; only open applications can be admitted.")
    level = class_level or (stream.class_level if stream else None)
    if level is None:
        raise ValidationError("Choose the class to admit the child into.")
    _require_seat(academic_year, level, stream, ignore=application)
    first = application.first_name or application.prospective_pupil_name.split(" ")[0]
    last = application.last_name or " ".join(application.prospective_pupil_name.split(" ")[1:]) or first
    dupes = [x for x in find_duplicates(first_name=first, last_name=last, other_names=application.other_names,
                                         date_of_birth=application.date_of_birth, guardian_phone=application.guardian_contact,
                                         exclude_application=application) if x["kind"] == "pupil"]
    if dupes and not confirm_duplicate:
        e = ValidationError("An existing pupil looks the same: " + "; ".join(f"{x['name']} ({x['ref']}) — {x['why']}" for x in dupes[:3]) + ". If this is a different child, confirm and admit again.")
        e.duplicates = dupes
        raise e
    pupil = admit_pupil(school_id=application.school_id, actor=actor, admission_number=admission_number, first_name=first, last_name=last,
                        other_names=application.other_names, date_of_birth=application.date_of_birth, sex=application.sex,
                        academic_year=academic_year, class_level=None if stream else level, stream=stream,
                        admission_date=admission_date, application=application)
    if application.guardian_name.strip() or application.guardian_contact.strip():
        _link_guardian(actor, pupil, application)
    return pupil


def _link_guardian(actor, pupil: Pupil, a: App) -> None:
    guardian = None
    if a.guardian_contact.strip():
        key = _digits(a.guardian_contact)
        guardian = next((g for g in Guardian.objects.exclude(phone="") if _digits(g.phone) == key), None)
    if guardian is None:
        parts = a.guardian_name.strip().split(" ", 1)
        guardian = Guardian.objects.create(school_id=pupil.school_id, first_name=parts[0] or "Guardian", last_name=parts[1] if len(parts) > 1 else "",
                                           phone=a.guardian_contact.strip(), email=a.guardian_email, created_by=actor)
    rel = a.guardian_relationship.lower()
    link_guardian_to_pupil(pupil=pupil, guardian=guardian, actor=actor, is_primary_contact=True,
                           relationship_type=rel if rel in ("mother", "father", "guardian") else "guardian" if not rel else "other")
