"""
Multi-record business rules for academic structure — kept out of
models.py per Part 6's business-logic-placement rule ("services: ...
anything requiring cross-model orchestration").
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics_structure.models import AcademicYear, Term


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
