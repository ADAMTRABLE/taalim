"""
Multi-record business rules for academic structure — kept out of
models.py per Part 6's business-logic-placement rule ("services: ...
anything requiring cross-model orchestration").
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from django.utils import timezone

from apps.academics_structure.models import AcademicYear, Term
from apps.core.audit import log_change


@transaction.atomic
def set_current_academic_year(academic_year: AcademicYear) -> AcademicYear:
    """
    Only one academic year may be `is_current=True` per school (Stage 2
    §4.2). Enforced here with `select_for_update` rather than a DB
    constraint, since "at most one True" isn't expressible as a plain
    unique constraint without a partial index trick — and this reads
    more clearly as an explicit business rule anyway.
    """
    AcademicYear.objects.select_for_update().filter(
        school_id=academic_year.school_id, is_current=True
    ).exclude(pk=academic_year.pk).update(is_current=False)

    academic_year.is_current = True
    academic_year.save(update_fields=["is_current", "updated_at"])
    return academic_year


@transaction.atomic
def set_current_term(term: Term) -> Term:
    if term.status == Term.Status.CLOSED:
        raise ValidationError("This term is closed. Reopen it first, or choose a term that is still open.")
    Term.objects.select_for_update().filter(
        school_id=term.school_id, is_current=True
    ).exclude(pk=term.pk).update(is_current=False)

    term.is_current = True
    term.save(update_fields=["is_current", "updated_at"])
    return term


def validate_term_dates_do_not_overlap(term: Term) -> None:
    """
    Terms within the same academic year must not overlap in date range
    (Stage 2 §4.3). Checked at the service layer rather than a DB
    exclusion constraint, to keep this project's first migration set
    from needing the `btree_gist` extension just for Phase 2 — worth
    revisiting if term-date bugs turn up in practice.
    """
    overlapping = (
        Term.objects.filter(
            school_id=term.school_id,
            academic_year_id=term.academic_year_id,
            start_date__lte=term.end_date,
            end_date__gte=term.start_date,
        )
        .exclude(pk=term.pk)
        .exists()
    )
    if overlapping:
        raise ValidationError("This term's dates overlap with another term in the same academic year.")


def validate_year_dates(year: AcademicYear) -> None:
    if year.end_date <= year.start_date:
        raise ValidationError("The academic year must end after it starts.")
    clash = AcademicYear.objects.filter(
        school_id=year.school_id, start_date__lte=year.end_date, end_date__gte=year.start_date
    ).exclude(pk=year.pk)
    if clash.exists():
        raise ValidationError("These dates overlap another academic year.")


def validate_term(term: Term) -> None:
    """Dates must make sense, sit inside the academic year, and follow the term numbering."""
    if term.end_date <= term.start_date:
        raise ValidationError("A term must end after it starts.")
    year = term.academic_year
    if term.start_date < year.start_date or term.end_date > year.end_date:
        raise ValidationError(
            f"The term must fall inside the academic year {year.name} ({year.start_date:%d %b %Y} to {year.end_date:%d %b %Y})."
        )
    validate_term_dates_do_not_overlap(term)
    siblings = Term.objects.filter(school_id=term.school_id, academic_year_id=term.academic_year_id).exclude(pk=term.pk)
    if siblings.filter(sequence=term.sequence).exists():
        raise ValidationError(f"There is already a term number {term.sequence} in this academic year.")
    for other in siblings:
        if other.sequence < term.sequence and other.end_date >= term.start_date:
            raise ValidationError(f"Term {term.sequence} must start after {other.name} (term {other.sequence}) ends.")
        if other.sequence > term.sequence and other.start_date <= term.end_date:
            raise ValidationError(f"Term {term.sequence} must end before {other.name} (term {other.sequence}) starts.")
    if term.next_term_begins and term.next_term_begins <= term.end_date:
        raise ValidationError("The next term must begin after this term ends.")


@transaction.atomic
def close_term(*, term: Term, actor) -> Term:
    if term.status == Term.Status.CLOSED:
        raise ValidationError("This term is already closed.")
    term.status = Term.Status.CLOSED
    term.closed_at = timezone.now()
    term.closed_by = actor
    term.is_current = False
    term.save(update_fields=["status", "closed_at", "closed_by", "is_current", "updated_at"])
    log_change(actor=actor, action="update", table_name="term", record_id=term.id,
               previous_value={"status": "open"}, new_value={"status": "closed"}, school_id=str(term.school_id))
    return term


@transaction.atomic
def reopen_term(*, term: Term, actor, reason: str) -> Term:
    if term.status != Term.Status.CLOSED:
        raise ValidationError("This term is not closed.")
    if not (reason or "").strip():
        raise ValidationError("Give a reason for reopening a closed term.")
    term.status = Term.Status.OPEN
    term.closed_at = None
    term.closed_by = None
    term.save(update_fields=["status", "closed_at", "closed_by", "updated_at"])
    log_change(actor=actor, action="update", table_name="term", record_id=term.id,
               previous_value={"status": "closed"}, new_value={"status": "open", "reason": reason.strip()[:300]},
               school_id=str(term.school_id))
    return term


def assert_term_open_for_marks(term) -> None:
    if term.status == Term.Status.CLOSED:
        raise ValidationError(
            f"{term.name} is closed, so marks cannot be changed. Ask for a re-mark request to be approved by the head teacher."
        )
