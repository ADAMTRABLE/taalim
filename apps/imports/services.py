"""
Part 16: "The importer parses the file, runs it against validation
rules, and shows the Registrar/Admin a summary (N rows valid, M rows
flagged) BEFORE any data is written." That two-step shape is exactly
what `parse_and_validate_csv()` / `commit_import_batch()` implement —
nothing touches Pupil/Guardian/Invoice until the second call, and even
then only rows marked `valid`.

Tolerance rule (Part 16): fixable issues (date format variants,
stray whitespace) are auto-normalized; genuine problems (missing
required field, duplicate admission number, unparseable date) are
flagged and EXCLUDED from commit — never silently dropped, never
guessed at.
"""

from __future__ import annotations

import csv
import datetime
import io

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics_structure.models import ClassLevel
from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.fees.models import Invoice, InvoiceLine
from apps.fees.services import recompute_invoice_total
from apps.guardians.models import Guardian, PupilGuardian
from apps.guardians.services import link_guardian_to_pupil
from apps.imports.models import ImportBatch, ImportRow
from apps.academics_structure.models import AcademicYear, Stream
from apps.pupils.models import Pupil
from apps.pupils.services import admit_pupil

CSV_TEMPLATES = {
    ImportBatch.EntityType.PUPILS: [
        "admission_number", "first_name", "last_name", "other_names",
        "date_of_birth", "sex", "class_level", "stream", "admission_date",
    ],
    ImportBatch.EntityType.GUARDIANS: [
        "first_name", "last_name", "phone", "email", "national_id",
        "linked_pupil_admission_number", "relationship_type",
    ],
    ImportBatch.EntityType.OPENING_BALANCES: [
        "pupil_admission_number", "opening_balance_minor_units",
    ],
}


def get_csv_template(entity_type: str) -> str:
    return ",".join(CSV_TEMPLATES[entity_type]) + "\n"


OPENING_BALANCE_DESCRIPTION = "Opening Balance (migrated)"
MAX_ROWS_PER_FILE = 3000
MAX_CSV_CHARS = 2_000_000

# Columns a file MUST have for each entity (others are optional).
REQUIRED_COLUMNS = {
    ImportBatch.EntityType.PUPILS: ["admission_number", "first_name", "last_name", "class_level"],
    ImportBatch.EntityType.GUARDIANS: ["first_name", "last_name", "linked_pupil_admission_number"],
    ImportBatch.EntityType.OPENING_BALANCES: ["pupil_admission_number", "opening_balance_minor_units"],
}

_SEX_ALIASES = {"m": "male", "male": "male", "f": "female", "female": "female", "": ""}

_DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]


def _parse_tolerant_date(value: str) -> datetime.date | None:
    """Tries several common formats real school records show up in — returns None if none match."""
    value = value.strip()
    if not value:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _clean(value: str) -> str:
    return value.strip() if value else ""


# ------------------------------------------------------------------
# Per-entity row validation — each returns (normalized_dict, errors_list)
# ------------------------------------------------------------------


def _stream_forms(stream) -> set:
    """The ways a sheet may write one stream: "East", "P1 East", "P1 - East"."""
    level = stream.class_level.name.strip().lower()
    name = stream.name.strip().lower()
    return {name, f"{level} {name}", f"{level} - {name}", f"{level}-{name}"}


def resolve_stream(*, class_level, stream_text: str, academic_year):
    """
    Which stream a pupil row means, for that class in that academic year. Returns (stream | None, error | None).
    Nothing is guessed: a missing stream where the class has streams is an error, never an arbitrary pick.
    error = {"field": "stream", "reason": code, "detail": plain words}.
    """
    text = (stream_text or "").strip()
    err = lambda reason, detail: (None, {"field": "stream", "reason": reason, "detail": detail})
    if class_level is None:
        return None, None  # the class error is reported on its own
    if academic_year is None:
        return err("no_academic_year", "There is no academic year to check the stream against. Create one in Setup.") if text else (None, None)
    streams = list(Stream.objects.filter(class_level=class_level, academic_year=academic_year).select_related("class_level").order_by("name"))
    names = ", ".join(s.name for s in streams)
    if not text:
        if streams:
            return err("stream_required", f"{class_level.name} has streams in {academic_year.name} ({names}). Say which one.")
        return None, None
    if not streams:
        return err("no_streams_for_class", f"{class_level.name} has no streams in {academic_year.name}. Leave the stream empty.")
    wanted = text.lower()
    for s in streams:
        if wanted in _stream_forms(s):
            return s, None
    others = Stream.objects.filter(academic_year=academic_year).exclude(class_level=class_level).select_related("class_level")
    for s in others:
        if wanted in (_stream_forms(s) - {s.name.strip().lower()}):
            return err("stream_belongs_to_other_class", f"{text} is a stream of {s.class_level.name}, not of {class_level.name}. The streams of {class_level.name} are: {names}.")
    return err("no_matching_stream", f"{text} is not a stream of {class_level.name} in {academic_year.name}. The streams are: {names}.")


def _validate_pupil_row(raw: dict, *, school_id: str, seen_admission_numbers: set, academic_year=None) -> tuple[dict, list]:
    errors = []
    admission_number = _clean(raw.get("admission_number", ""))
    first_name = _clean(raw.get("first_name", ""))
    last_name = _clean(raw.get("last_name", ""))

    if not admission_number:
        errors.append({"field": "admission_number", "reason": "missing_required_field"})
    if not first_name:
        errors.append({"field": "first_name", "reason": "missing_required_field"})
    if not last_name:
        errors.append({"field": "last_name", "reason": "missing_required_field"})

    if admission_number:
        if admission_number in seen_admission_numbers:
            errors.append({"field": "admission_number", "reason": "duplicate_within_file"})
        elif Pupil.objects.filter(admission_number=admission_number).exists():
            errors.append({"field": "admission_number", "reason": "already_exists_in_system"})
        seen_admission_numbers.add(admission_number)

    date_of_birth = None
    dob_raw = _clean(raw.get("date_of_birth", ""))
    if dob_raw:
        date_of_birth = _parse_tolerant_date(dob_raw)
        if date_of_birth is None:
            errors.append({"field": "date_of_birth", "reason": "unparseable_date"})

    class_level_name = _clean(raw.get("class_level", ""))
    class_level = None
    if not class_level_name:
        errors.append({"field": "class_level", "reason": "missing_required_field"})
    else:
        class_level = ClassLevel.objects.filter(name__iexact=class_level_name).first()
        if class_level is None:
            errors.append({"field": "class_level", "reason": "no_matching_class_level"})

    stream_text = _clean(raw.get("stream", ""))
    stream, stream_error = resolve_stream(class_level=class_level, stream_text=stream_text, academic_year=academic_year)
    if stream_error:
        errors.append(stream_error)

    admission_date = None
    admission_date_raw = _clean(raw.get("admission_date", ""))
    if admission_date_raw:
        admission_date = _parse_tolerant_date(admission_date_raw)
        if admission_date is None:
            errors.append({"field": "admission_date", "reason": "unparseable_date"})

    today = datetime.date.today()
    if date_of_birth and date_of_birth > today:
        errors.append({"field": "date_of_birth", "reason": "date_in_future"})
    if admission_date and admission_date > today:
        errors.append({"field": "admission_date", "reason": "date_in_future"})

    sex_raw = _clean(raw.get("sex", "")).lower()
    sex = _SEX_ALIASES.get(sex_raw)
    if sex is None:
        errors.append({"field": "sex", "reason": "unrecognised_value"})
        sex = ""

    normalized = {
        "admission_number": admission_number,
        "first_name": first_name,
        "last_name": last_name,
        "other_names": _clean(raw.get("other_names", "")),
        "date_of_birth": date_of_birth.isoformat() if date_of_birth else None,
        "sex": sex,
        "class_level_id": str(class_level.id) if class_level else None,
        "class_level": class_level.name if class_level else class_level_name,
        "stream": stream.name if stream else stream_text,
        "stream_id": str(stream.id) if stream else None,
        "academic_year_id": str(academic_year.id) if academic_year else None,
        "admission_date": admission_date.isoformat() if admission_date else None,
    }
    return normalized, errors


def _validate_guardian_row(raw: dict, *, school_id: str, seen_phones: set) -> tuple[dict, list]:
    errors = []
    first_name = _clean(raw.get("first_name", ""))
    last_name = _clean(raw.get("last_name", ""))
    linked_admission_number = _clean(raw.get("linked_pupil_admission_number", ""))
    phone = _clean(raw.get("phone", "")).replace(" ", "").replace("-", "")

    if not first_name:
        errors.append({"field": "first_name", "reason": "missing_required_field"})
    if not last_name:
        errors.append({"field": "last_name", "reason": "missing_required_field"})
    if not linked_admission_number:
        errors.append({"field": "linked_pupil_admission_number", "reason": "missing_required_field"})

    pupil = None
    if linked_admission_number:
        pupil = Pupil.objects.filter(admission_number=linked_admission_number).first()
        if pupil is None:
            errors.append({"field": "linked_pupil_admission_number", "reason": "no_matching_pupil"})

    # The same phone number is the same person WITHIN a school (it is unique per school), so
    # a parent with two children, or a sibling admitted later, is linked to the existing
    # guardian instead of being rejected. A different name on the same phone is not assumed
    # to be the same person (e.g. a couple sharing one phone): that row is flagged for a human.
    person = (first_name.lower(), last_name.lower())
    reuses_existing = False
    if phone:
        known = seen_phones.get(phone)
        if known is None:
            existing = Guardian.objects.filter(phone=phone).first()
            if existing is not None:
                known = (existing.first_name.strip().lower(), existing.last_name.strip().lower())
                reuses_existing = known == person
        else:
            reuses_existing = known == person
        if known is not None and known != person:
            errors.append({"field": "phone", "reason": "phone_belongs_to_someone_else"})
        seen_phones.setdefault(phone, person if known is None else known)
        if reuses_existing and pupil is not None:
            pair = ("pair", phone, str(pupil.id))
            existing_guardian = Guardian.objects.filter(phone=phone).first()
            if pair in seen_phones or (
                existing_guardian and PupilGuardian.objects.filter(guardian=existing_guardian, pupil=pupil).exists()
            ):
                errors.append({"field": "linked_pupil_admission_number", "reason": "already_linked_to_this_guardian"})
        if pupil is not None:
            seen_phones.setdefault(("pair", phone, str(pupil.id)), True)

    relationship_type = _clean(raw.get("relationship_type", "guardian")).lower() or "guardian"
    if relationship_type not in PupilGuardian.RelationshipType.values:
        errors.append({"field": "relationship_type", "reason": "unrecognised_value"})

    normalized = {
        "first_name": first_name,
        "last_name": last_name,
        "phone": phone,
        "email": _clean(raw.get("email", "")),
        "national_id": _clean(raw.get("national_id", "")),
        "linked_pupil_id": str(pupil.id) if pupil else None,
        "relationship_type": relationship_type,
        "links_existing_guardian": reuses_existing,
    }
    return normalized, errors


def _validate_opening_balance_row(raw: dict, *, school_id: str, seen_admission_numbers: set) -> tuple[dict, list]:
    errors = []
    admission_number = _clean(raw.get("pupil_admission_number", ""))
    amount_raw = _clean(raw.get("opening_balance_minor_units", ""))

    if not admission_number:
        errors.append({"field": "pupil_admission_number", "reason": "missing_required_field"})

    pupil = None
    if admission_number:
        pupil = Pupil.objects.filter(admission_number=admission_number).first()
        if pupil is None:
            errors.append({"field": "pupil_admission_number", "reason": "no_matching_pupil"})
        elif admission_number in seen_admission_numbers:
            errors.append({"field": "pupil_admission_number", "reason": "duplicate_within_file"})
        seen_admission_numbers.add(admission_number)

    amount = None
    if not amount_raw:
        errors.append({"field": "opening_balance_minor_units", "reason": "missing_required_field"})
    else:
        try:
            amount = int(amount_raw.replace(",", ""))
            if amount == 0:
                errors.append({"field": "opening_balance_minor_units", "reason": "zero_amount"})
                amount = None
            elif amount < 0:
                errors.append({"field": "opening_balance_minor_units", "reason": "negative_amount"})
                amount = None
        except ValueError:
            errors.append({"field": "opening_balance_minor_units", "reason": "unparseable_amount"})

    normalized = {
        "pupil_id": str(pupil.id) if pupil else None,
        "opening_balance_minor_units": amount,
    }
    return normalized, errors


_VALIDATORS = {
    ImportBatch.EntityType.PUPILS: _validate_pupil_row,
    ImportBatch.EntityType.GUARDIANS: _validate_guardian_row,
    ImportBatch.EntityType.OPENING_BALANCES: _validate_opening_balance_row,
}


@transaction.atomic
def default_academic_year():
    """The year pupils are being joined to when none is chosen: the current one, else the newest open one."""
    return (AcademicYear.objects.filter(is_current=True).first()
            or AcademicYear.objects.filter(status=AcademicYear.Status.OPEN).order_by("-start_date").first())


def parse_and_validate_csv(
    *, entity_type: str, csv_content: str, school_id: str, actor: UserAccount, original_filename: str = "", academic_year=None
) -> ImportBatch:
    """
    Step 1 of 2 (Part 16). Parses the file and validates every row,
    but writes NOTHING to Pupil/Guardian/Invoice yet — only to
    ImportBatch/ImportRow, which hold the preview the Registrar/Admin
    reviews before calling commit_import_batch().
    """
    # Excel's "CSV UTF-8" puts an invisible byte-order mark before the first header,
    # which would make every row look like it is missing its first column.
    csv_content = csv_content.lstrip("\ufeff")
    if len(csv_content) > MAX_CSV_CHARS:
        raise ValidationError("This file is too large. Split it into smaller files and upload them one at a time.")

    reader = csv.DictReader(io.StringIO(csv_content))
    # Tolerate header case/spacing ("Admission Number" -> admission_number).
    if reader.fieldnames:
        reader.fieldnames = [(h or "").strip().lower().replace(" ", "_") for h in reader.fieldnames]
    missing = [c for c in REQUIRED_COLUMNS[entity_type] if c not in (reader.fieldnames or [])]
    if missing:
        raise ValidationError(
            f"The file is missing required column(s): {', '.join(missing)}. "
            f"Download the template for the exact column names."
        )
    rows_in_file = list(reader)
    if len(rows_in_file) > MAX_ROWS_PER_FILE:
        raise ValidationError(f"A file can have at most {MAX_ROWS_PER_FILE:,} rows; this one has {len(rows_in_file):,}. Split it and upload in parts.")
    if not rows_in_file:
        raise ValidationError("The file has a header but no data rows.")

    staff_profile = getattr(actor, "staff_profile", None)
    batch = ImportBatch.objects.create(
        school_id=school_id, entity_type=entity_type, uploaded_by=staff_profile,
        original_filename=original_filename, created_by=actor,
    )

    validator = _VALIDATORS[entity_type]
    seen = {} if entity_type == ImportBatch.EntityType.GUARDIANS else set()
    # Streams belong to an academic year, so pupil rows are checked against one (the chosen year, else the current one).
    year = academic_year or (default_academic_year() if entity_type == ImportBatch.EntityType.PUPILS else None)

    valid_count = 0
    flagged_count = 0
    total_rows = 0
    for row_number, raw_row in enumerate(rows_in_file, start=1):
        total_rows = row_number
        if entity_type == ImportBatch.EntityType.GUARDIANS:
            normalized, errors = validator(raw_row, school_id=school_id, seen_phones=seen)
        elif entity_type == ImportBatch.EntityType.PUPILS:
            normalized, errors = validator(raw_row, school_id=school_id, seen_admission_numbers=seen, academic_year=year)
        else:
            normalized, errors = validator(raw_row, school_id=school_id, seen_admission_numbers=seen)

        status = ImportRow.Status.FLAGGED if errors else ImportRow.Status.VALID
        if errors:
            flagged_count += 1
        else:
            valid_count += 1

        ImportRow.objects.create(
            school_id=school_id, batch=batch, row_number=row_number, raw_data=raw_row,
            normalized_data=normalized, status=status, errors=errors,
        )

    batch.status = ImportBatch.Status.VALIDATED
    batch.summary = {"total_rows": total_rows, "valid_count": valid_count, "flagged_count": flagged_count}
    if year is not None and entity_type == ImportBatch.EntityType.PUPILS:
        batch.summary.update(academic_year=str(year.id), academic_year_name=year.name)
    batch.save(update_fields=["status", "summary", "updated_at"])

    return batch


@transaction.atomic
def commit_import_batch(*, batch: ImportBatch, actor: UserAccount, academic_year=None, term=None) -> ImportBatch:
    """
    Step 2 of 2. Commits only rows marked `valid` — a `flagged` row is
    never silently included. Re-running this on a batch that already
    has some COMMITTED rows (e.g. after fixing and re-validating a
    subset — a real future enhancement) only processes rows still in
    VALID state, so it's safe to call more than once.
    """
    # Two people pressing Commit at once must not write the rows twice.
    batch = ImportBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.status not in (ImportBatch.Status.VALIDATED, ImportBatch.Status.COMMITTED):
        raise ValidationError("Batch must be validated before it can be committed.")

    committed_count = 0
    rows = batch.rows.filter(status=ImportRow.Status.VALID)

    if batch.entity_type == ImportBatch.EntityType.PUPILS:
        if academic_year is None:
            raise ValidationError("academic_year is required to commit a pupils import.")
        skipped = 0
        for row in rows:
            data = row.normalized_data
            level = ClassLevel.objects.get(id=data["class_level_id"])
            # The year is chosen again at this step, so the stream is resolved against THAT year; a row that no longer fits is
            # flagged and left out, never placed in a stream by guesswork.
            stream, stream_error = resolve_stream(class_level=level, stream_text=data.get("stream") or "", academic_year=academic_year)
            if stream_error:
                row.status = ImportRow.Status.FLAGGED
                row.errors = list(row.errors or []) + [stream_error]
                row.save(update_fields=["status", "errors", "updated_at"])
                skipped += 1
                continue
            admit_pupil(
                school_id=batch.school_id, actor=actor, admission_number=data["admission_number"],
                first_name=data["first_name"], last_name=data["last_name"], other_names=data["other_names"] or "",
                sex=data["sex"] or "", academic_year=academic_year, class_level=level, stream=stream,
                date_of_birth=data["date_of_birth"], admission_date=data["admission_date"],
            )
            row.status = ImportRow.Status.COMMITTED
            row.save(update_fields=["status", "updated_at"])
            committed_count += 1
        if skipped:
            batch.summary = {**(batch.summary or {}), "skipped_at_commit": skipped}

    elif batch.entity_type == ImportBatch.EntityType.GUARDIANS:
        for row in rows:
            data = row.normalized_data
            guardian = None
            if data.get("links_existing_guardian") and data["phone"]:
                # Created earlier in this same file, or already in the system.
                guardian = Guardian.objects.filter(phone=data["phone"]).first()
            if guardian is None:
                guardian = Guardian.objects.create(
                    school_id=batch.school_id, first_name=data["first_name"], last_name=data["last_name"],
                    phone=data["phone"], email=data["email"], national_id=data["national_id"], created_by=actor,
                )
            pupil = Pupil.objects.get(id=data["linked_pupil_id"])
            link_guardian_to_pupil(
                pupil=pupil, guardian=guardian, actor=actor, relationship_type=data["relationship_type"],
            )
            row.status = ImportRow.Status.COMMITTED
            row.save(update_fields=["status", "updated_at"])
            committed_count += 1

    elif batch.entity_type == ImportBatch.EntityType.OPENING_BALANCES:
        if term is None:
            raise ValidationError("term is required to commit an opening-balances import.")
        already = list(
            InvoiceLine.objects.filter(
                invoice__term=term, description=OPENING_BALANCE_DESCRIPTION,
                invoice__pupil_id__in=[r.normalized_data["pupil_id"] for r in rows],
            ).values_list("invoice__pupil__admission_number", flat=True)
        )
        if already:
            raise ValidationError(
                f"{len(already)} pupil(s) already have an opening balance for this term "
                f"({', '.join(sorted(already)[:5])}{'…' if len(already) > 5 else ''}). "
                "Importing again would charge them twice; nothing was written."
            )
        for row in rows:
            data = row.normalized_data
            pupil = Pupil.objects.get(id=data["pupil_id"])
            invoice, _created = Invoice.objects.get_or_create(
                school_id=batch.school_id, pupil=pupil, term=term, defaults={"created_by": actor},
            )
            InvoiceLine.objects.create(
                school_id=batch.school_id, invoice=invoice, description=OPENING_BALANCE_DESCRIPTION,
                amount_minor_units=data["opening_balance_minor_units"], line_type=InvoiceLine.LineType.AD_HOC,
            )
            recompute_invoice_total(invoice)
            row.status = ImportRow.Status.COMMITTED
            row.save(update_fields=["status", "updated_at"])
            committed_count += 1

    batch.status = ImportBatch.Status.COMMITTED
    batch.summary = {**batch.summary, "committed_count": committed_count}
    from django.utils import timezone

    batch.committed_at = timezone.now()
    batch.save(update_fields=["status", "summary", "committed_at", "updated_at"])

    log_change(
        actor=actor, action="create", table_name="import_batch", record_id=str(batch.id),
        new_value={"entity_type": batch.entity_type, "committed_count": committed_count}, school_id=batch.school_id,
    )

    return batch
