"""
Results report layouts: what a printed report shows. Never how a result is calculated (that is the result scheme).

A layout chooses (1) which exam sets appear, (2) which figures and notes appear, and (3) the order of the column blocks.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.assessments.models import ExamSetType, ReportLayout
from apps.core.audit import log_change

# every figure or note a layout can switch on, with the words the designer shows
FIELDS = {
    "raw": "Raw marks",
    "max": "Maximum marks",
    "percentage": "Percentage achieved",
    "weight": "Configured weighting",
    "contribution": "Weighted contribution",
    "weighted_total": "Weighted total",
    "normalised": "Current normalised percentage",
    "grade": "Grade",
    "subject_position": "Subject position",
    "class_position": "Class position",
    "average": "Overall average",
    "class_comment": "Class teacher comments",
    "head_comment": "Head teacher comments",
    "attendance": "Attendance",
    "conduct": "Conduct",
    "promotion": "Promotion decision",
}
# the blocks of columns, in the order they print unless the layout says otherwise
BLOCKS = {
    "subject": "Subject",
    "components": "Exam sets",
    "weighted_total": "Weighted total / final",
    "normalised": "Normalised percentage",
    "grade": "Grade",
    "subject_position": "Subject position",
}
DEFAULT_ORDER = list(BLOCKS)

STARTERS = {
    "Individual Examination Report": dict(
        kind=ReportLayout.Kind.INDIVIDUAL_EXAM,
        fields={"raw": True, "max": True, "percentage": True, "weight": True, "contribution": True, "grade": True},
        column_order=["subject", "components", "grade"]),
    "Visitation Day Report": dict(
        kind=ReportLayout.Kind.VISITATION,
        fields={"percentage": True, "weight": True, "contribution": True, "weighted_total": True, "normalised": True, "grade": True, "attendance": True},
        column_order=["subject", "components", "weighted_total", "normalised", "grade"]),
    "Term Report Card": dict(
        kind=ReportLayout.Kind.TERM_REPORT,
        fields={"percentage": True, "contribution": True, "weighted_total": True, "grade": True, "subject_position": True, "class_position": True, "average": True,
                "class_comment": True, "head_comment": True, "attendance": True, "conduct": True, "promotion": True},
        column_order=["subject", "components", "weighted_total", "grade", "subject_position"]),
    "Examination Broadsheet": dict(
        kind=ReportLayout.Kind.BROADSHEET,
        fields={"percentage": True, "contribution": True, "average": True, "class_position": True},
        column_order=["subject", "components", "weighted_total"]),
}

# used when no layout is chosen. An exam-set printout shows every figure. A term report shows each set's weighted CONTRIBUTION (the
# percentage is an option a layout turns on), the final result, the grade and the position.
DEFAULT_SET_FIELDS = {"raw": True, "max": True, "percentage": True, "weight": True, "contribution": True, "grade": True, "average": True}
DEFAULT_TERM_FIELDS = {"contribution": True, "weighted_total": True, "normalised": True, "grade": True, "subject_position": True, "average": True}


def effective_fields(layout: ReportLayout | None, view: str = "term") -> dict:
    default = DEFAULT_SET_FIELDS if view == "set" else DEFAULT_TERM_FIELDS
    return {k: bool(v) for k, v in ((layout.fields if layout else None) or default).items() if k in FIELDS}


def effective_order(layout: ReportLayout | None) -> list:
    order = [b for b in ((layout.column_order if layout else None) or DEFAULT_ORDER) if b in BLOCKS]
    return order or DEFAULT_ORDER


def _clean(*, name, kind, set_types, fields, column_order):
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the layout a name.")
    if kind not in ReportLayout.Kind.values:
        raise ValidationError("Unknown layout type.")
    unknown = [k for k in (fields or {}) if k not in FIELDS]
    if unknown:
        raise ValidationError(f"Unknown report field: {unknown[0]}.")
    bad_order = [b for b in (column_order or []) if b not in BLOCKS]
    if bad_order:
        raise ValidationError(f"Unknown column block: {bad_order[0]}.")
    if len(set(column_order or [])) != len(column_order or []):
        raise ValidationError("Each column block can appear only once.")
    ids = [str(x) for x in (set_types or [])]
    if ids and ExamSetType.objects.filter(id__in=ids).count() != len(set(ids)):
        raise ValidationError("One of the chosen exam sets does not exist.")
    if not any((fields or {}).values()):
        raise ValidationError("Choose at least one thing to show.")
    return name, kind, ids, {k: bool(v) for k, v in (fields or {}).items()}, list(column_order or [])


@transaction.atomic
def save_layout(*, actor, layout: ReportLayout | None, name, kind, set_types, fields, column_order, is_active=True) -> ReportLayout:
    name, kind, ids, fields, order = _clean(name=name, kind=kind, set_types=set_types, fields=fields, column_order=column_order)
    clash = ReportLayout.objects.filter(school_id=actor.school_id, name__iexact=name)
    if layout:
        clash = clash.exclude(id=layout.id)
    if clash.exists():
        raise ValidationError("There is already a layout with that name.")
    new = {"name": name, "kind": kind, "set_types": ids, "fields": fields, "column_order": order, "is_active": bool(is_active)}
    if layout is None:
        layout = ReportLayout.objects.create(school_id=actor.school_id, created_by=actor, **new)
        log_change(actor=actor, action="create", table_name="report_layout", record_id=str(layout.id), previous_value=None, new_value=new, school_id=str(actor.school_id))
    else:
        before = {k: getattr(layout, k) for k in new}
        for k, v in new.items():
            setattr(layout, k, v)
        layout.save()
        log_change(actor=actor, action="update", table_name="report_layout", record_id=str(layout.id), previous_value=before, new_value=new, school_id=str(actor.school_id))
    return layout


@transaction.atomic
def create_starters(*, actor) -> list[ReportLayout]:
    """The four starter layouts, made once. A name that already exists is left exactly as the school has edited it."""
    made = []
    for name, spec in STARTERS.items():
        if ReportLayout.objects.filter(school_id=actor.school_id, name=name).exists():
            continue
        made.append(save_layout(actor=actor, layout=None, name=name, set_types=[], **spec))
    return made


def layout_snapshot(layout: ReportLayout | None, view: str = "term") -> dict:
    """The layout as used, for the published-report snapshot."""
    if layout is None:
        return {"id": None, "name": "Default", "kind": "custom", "set_types": [], "fields": effective_fields(None, view), "column_order": DEFAULT_ORDER}
    return {"id": str(layout.id), "name": layout.name, "kind": layout.kind, "set_types": list(layout.set_types), "fields": effective_fields(layout, view), "column_order": effective_order(layout)}
