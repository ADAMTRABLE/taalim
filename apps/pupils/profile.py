"""Pupil bio profile: the editable fields, the photo, a completeness check and the bio-data sheet PDF."""
from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.db import transaction
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from apps.branding.images import process_upload
from apps.branding.services import resolve
from apps.core import pdf
from apps.core.audit import log_change
from apps.pupils.models import Enrollment, Pupil, PupilPhoto, PupilProfile

PROFILE_FIELDS = [
    "nationality", "religion", "place_of_birth", "home_address", "village", "district", "residence", "house", "previous_school",
    "previous_class", "learning_support_note", "emergency_name", "emergency_phone", "emergency_relationship", "emergency2_name",
    "emergency2_phone", "emergency2_relationship",
]
CORE_FIELDS = ["first_name", "last_name", "other_names", "date_of_birth", "sex"]
PHONES = ["emergency_phone", "emergency2_phone"]


def get_profile(pupil: Pupil) -> PupilProfile | None:
    return PupilProfile.objects.filter(pupil=pupil).first()


def _snap(pupil, prof):
    d = {k: str(getattr(pupil, k) or "") for k in CORE_FIELDS}
    d.update({k: str(getattr(prof, k) or "") for k in PROFILE_FIELDS} if prof else {})
    return d


@transaction.atomic
def update_profile(*, actor, pupil: Pupil, data: dict) -> PupilProfile:
    import datetime
    core = {k: v for k, v in data.items() if k in CORE_FIELDS}
    rest = {k: v for k, v in data.items() if k in PROFILE_FIELDS}
    for k in ("first_name", "last_name"):
        if k in core and not str(core[k]).strip():
            raise ValidationError("First and last name cannot be empty.")
    if core.get("date_of_birth") and core["date_of_birth"] > datetime.date.today():
        raise ValidationError("The date of birth is in the future.")
    for k in PHONES:
        if rest.get(k) and len(re.sub(r"\D", "", rest[k])) < 9:
            raise ValidationError("Enter a full phone number for the emergency contact.")
    if rest.get("residence") == PupilProfile.Residence.BOARDING and not (rest.get("house") or getattr(get_profile(pupil), "house", "")):
        pass  # house is helpful for boarders but not mandatory
    prof = get_profile(pupil) or PupilProfile(school_id=pupil.school_id, pupil=pupil, created_by=actor)
    before = _snap(pupil, get_profile(pupil))
    for k, v in core.items():
        setattr(pupil, k, v)
    if core:
        pupil.updated_by = actor
        pupil.save()
    for k, v in rest.items():
        setattr(prof, k, v.strip() if isinstance(v, str) else v)
    prof.updated_by = actor
    prof.save()
    log_change(actor=actor, action="update", table_name="pupil_profile", record_id=str(pupil.id), previous_value=before,
               new_value=_snap(pupil, prof), school_id=str(pupil.school_id))
    return prof


@transaction.atomic
def set_photo(*, actor, pupil: Pupil, raw: bytes) -> None:
    data, ctype = process_upload(raw, "photo")
    PupilPhoto.objects.update_or_create(pupil=pupil, defaults={"school_id": pupil.school_id, "data": data, "content_type": ctype})
    log_change(actor=actor, action="update", table_name="pupil_photo", record_id=str(pupil.id), new_value={"photo": f"uploaded ({len(data)} bytes)"}, school_id=str(pupil.school_id))


@transaction.atomic
def clear_photo(*, actor, pupil: Pupil) -> None:
    PupilPhoto.objects.filter(pupil=pupil).delete()
    log_change(actor=actor, action="update", table_name="pupil_photo", record_id=str(pupil.id), new_value={"photo": "removed"}, school_id=str(pupil.school_id))


def get_photo(pupil: Pupil) -> PupilPhoto | None:
    return PupilPhoto.objects.filter(pupil=pupil).first()


def active_class(pupil: Pupil) -> str:
    e = Enrollment.objects.filter(pupil=pupil, status=Enrollment.Status.ACTIVE).select_related("stream", "class_level", "academic_year").first()
    if not e:
        return ""
    label = e.stream.display_name if e.stream_id else e.class_level.name
    return f"{label} ({e.academic_year.name})"


def missing_items(pupil: Pupil) -> list[str]:
    """What staff should still collect. Shown as a checklist on the profile, never blocks saving."""
    prof = get_profile(pupil)
    out = []
    if not pupil.date_of_birth: out.append("Date of birth")
    if not pupil.sex: out.append("Sex")
    if not pupil.pupil_guardians.exists(): out.append("A linked guardian")
    if not (prof and prof.emergency_name and prof.emergency_phone): out.append("Emergency contact")
    if not (prof and (prof.home_address or prof.village or prof.district)): out.append("Home address")
    if not PupilPhoto.objects.filter(pupil=pupil).exists(): out.append("Photo")
    return out


def render_bio_data(pupil: Pupil) -> tuple[str, bytes]:
    from apps.tenancy.models import School
    school = School.objects.get(id=pupil.school_id)
    branding = resolve(pupil.school_id)
    theme = pdf.Theme(branding.accent_color)
    prof = get_profile(pupil)
    p = lambda k: (getattr(prof, k, "") or "") if prof else ""  # noqa: E731
    story = pdf.letterhead(school, branding, theme)
    story.append(Paragraph("Pupil bio data", theme.h1)); story.append(Spacer(1, 6))
    photo = get_photo(pupil)
    ident = pdf.key_value_grid([
        ("Name", " ".join(x for x in [pupil.first_name, pupil.other_names, pupil.last_name] if x)),
        ("Admission number", pupil.admission_number),
        ("Class", active_class(pupil)),
        ("Status", pupil.get_status_display()),
        ("Date of birth", pupil.date_of_birth.strftime("%d %b %Y") if pupil.date_of_birth else ""),
        ("Sex", pupil.get_sex_display() if pupil.sex else ""),
        ("Admitted", pupil.admission_date.strftime("%d %b %Y") if pupil.admission_date else ""),
        ("Residence", prof.get_residence_display() + (f" ({prof.house})" if prof.house else "") if prof else "Day scholar"),
    ], cols=2)
    if photo:
        img = pdf._image(bytes(photo.data), 34 * mm, 42 * mm)
        head = Table([[ident, img]], colWidths=[134 * mm, 40 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
        story.append(head)
    else:
        story.append(ident)
    story += [Spacer(1, 8), Paragraph("Background", theme.h2), Spacer(1, 4), pdf.key_value_grid([
        ("Nationality", p("nationality")), ("Religion", p("religion")), ("Place of birth", p("place_of_birth")),
        ("Previous school", p("previous_school")), ("Previous class", p("previous_class")),
        ("Home address", ", ".join(x for x in [p("home_address"), p("village"), p("district")] if x)),
    ])]
    if p("learning_support_note"):
        story += [Paragraph("Learning support", theme.h2), Spacer(1, 4), Paragraph(pdf.esc(p("learning_support_note")), pdf.BODY), Spacer(1, 8)]
    rows = []
    for pg in pupil.pupil_guardians.select_related("guardian").order_by("priority_order"):
        g = pg.guardian
        rows.append([f"{g.first_name} {g.last_name}", pg.get_relationship_type_display(), g.phone, g.email, "Yes" if pg.is_primary_contact else ""])
    story += [Paragraph("Guardians", theme.h2), Spacer(1, 4)]
    story.append(pdf.data_table(["Name", "Relationship", "Phone", "Email", "Primary"], rows or [["No guardian linked", "", "", "", ""]], [44 * mm, 30 * mm, 32 * mm, 48 * mm, 20 * mm], theme=theme))
    story += [Spacer(1, 8), Paragraph("Emergency contacts", theme.h2), Spacer(1, 4)]
    em = [[p("emergency_name"), p("emergency_relationship"), p("emergency_phone")], [p("emergency2_name"), p("emergency2_relationship"), p("emergency2_phone")]]
    em = [r for r in em if any(r)] or [["None recorded", "", ""]]
    story.append(pdf.data_table(["Name", "Relationship", "Phone"], em, [70 * mm, 50 * mm, 54 * mm], theme=theme))
    data = pdf.build_pdf(story, title=f"Bio data - {pupil.full_name}", footer=f"{school.name} · bio data · {pupil.admission_number}")
    return f"bio-data-{pupil.admission_number.replace('/', '-')}.pdf", data
