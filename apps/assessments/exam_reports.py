"""
Exam-set reports, interim (visitation day) reports, broadsheets and the report-layout designer's backend.

Nothing here calculates a result. Every number comes from the one engine in apps/assessments/schemes.py
(`build_components` for one pupil's exam sets, `summarise` for the scheme's arithmetic), read live from marks
or, for pupils whose results are published, from the snapshot frozen on their report card. A layout only picks
what is displayed; the result scheme still decides how every assessment counts.

The builders return neutral tables of strings. The PDF and Excel renderers print those same tables, so the two
cannot disagree.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal
from statistics import mean

from django.core.exceptions import ValidationError
from django.db.models import Q
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Spacer

from apps.academics_structure.models import ClassLevel, Stream, Term
from apps.assessments import schemes
from apps.assessments.models import (Assessment, AssessmentScore, CONDUCT_CHOICES, ExamSession, ExamSetType, ReportCard, ReportLayout,
                                     ResultScheme, TermResult)
from apps.branding.services import resolve
from apps.core import pdf
from apps.core.audit import log_change
from apps.pupils.models import Enrollment, Pupil

S = schemes
Q2 = Decimal("0.01")

# ---------- what a layout can show ----------
FIELDS = [
    ("raw_marks", "Raw marks"), ("max_marks", "Maximum marks"), ("percentage", "Percentage achieved"),
    ("weight", "Configured weighting"), ("contribution", "Weighted contribution"), ("grade", "Grade"),
    ("subject_position", "Subject position"), ("class_position", "Class position"), ("overall_average", "Overall average"),
    ("class_teacher_comment", "Class teacher's comment"), ("head_teacher_comment", "Head teacher's comment"),
    ("attendance", "Attendance"), ("conduct", "Conduct"), ("promotion", "Promotion decision"),
]
FIELD_KEYS = [k for k, _ in FIELDS]
FIELD_LABELS = dict(FIELDS)
VALUE_FIELDS = ("raw_marks", "max_marks", "percentage", "weight", "contribution")

STARTERS = {
    "individual": {"name": "Individual Examination Report", "description": "One pupil's results in one exam set: marks, percentage, weight and contribution.",
                   "fields": ["raw_marks", "max_marks", "percentage", "weight", "contribution", "grade"]},
    "visitation": {"name": "Visitation Day Report", "description": "Interim results for parents: the exam sets finished so far, the weighted total and the current percentage.",
                   "fields": ["percentage", "contribution", "subject_position", "overall_average", "class_position"]},
    "term_card": {"name": "Term Report Card", "description": "The full term: every exam set's contribution, the final result, grade, position and comments.",
                  "fields": ["contribution", "percentage", "weight", "grade", "subject_position", "overall_average", "class_position",
                             "class_teacher_comment", "head_teacher_comment", "attendance", "conduct", "promotion"]},
    "broadsheet": {"name": "Examination Broadsheet", "description": "Every pupil against every subject, for a class or stream.",
                   "fields": ["percentage", "contribution", "grade"]},
}
DEFAULT_FOR_REPORT = {"pupil": "individual", "class": "broadsheet", "stream": "broadsheet", "consolidated": "broadsheet"}
REPORTS = ("pupil", "class", "stream", "consolidated")


# ---------- number and cell formatting ----------
def fmt(x, places: int = 2) -> str:
    if x is None:
        return "—"
    x = Decimal(x).quantize(Decimal(1).scaleb(-places))
    text = f"{x:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _dense(values: dict) -> dict:
    ranked = sorted({v for v in values.values() if v is not None}, reverse=True)
    return {k: (ranked.index(v) + 1 if v is not None else None) for k, v in values.items()}


def cell(c: dict, kind: str) -> str:
    """One component's value for a pupil and subject, saying plainly when it is not a score."""
    st = c["state"]
    if st == S.PENDING:
        return "Pending"
    if st == S.NOT_HELD:
        return "Not held"
    if st == S.EXCUSED:
        return "Excused"
    flag = "*" if st == S.MISSING else ""
    if kind == "percentage":
        return fmt(c["percentage"]) + flag
    if kind == "contribution":
        return fmt(c["contribution"]) + flag
    if kind == "raw_marks":
        return fmt(c["raw"]) + flag
    if kind == "max_marks":
        return fmt(c["max"])
    if kind == "raw_max":
        return f"{fmt(c['raw'])}/{fmt(c['max'])}{flag}"
    if kind == "weight":
        return fmt(c["weight"])
    return "—"


# ---------- layouts ----------
def layout_spec(layout) -> dict:
    return {"id": str(layout.id) if getattr(layout, "id", None) else None, "name": layout.name, "kind": layout.kind,
            "components": [str(x) for x in (layout.components or [])], "fields": list(layout.fields or [])}


def resolve_layout(*, school_id, layout_id=None, report: str = "pupil") -> dict:
    if layout_id:
        layout = ReportLayout.objects.filter(pk=layout_id).first()
        if layout is None:
            raise ValidationError("That report layout no longer exists.")
        if not layout.is_active:
            raise ValidationError("That report layout is switched off.")
        return layout_spec(layout)
    kind = DEFAULT_FOR_REPORT[report]
    return {"id": None, "name": STARTERS[kind]["name"], "kind": kind, "components": [], "fields": list(STARTERS[kind]["fields"])}


def _clean_layout(*, components, fields) -> tuple[list, list]:
    fields = [str(f) for f in (fields or [])]
    bad = [f for f in fields if f not in FIELD_KEYS]
    if bad:
        raise ValidationError(f"Unknown report field: {bad[0]}.")
    if len(set(fields)) != len(fields):
        raise ValidationError("Each report field can be chosen only once.")
    if not fields:
        raise ValidationError("Choose at least one thing to show.")
    comps = [str(c) for c in (components or [])]
    if len(set(comps)) != len(comps):
        raise ValidationError("Each exam set can be chosen only once.")
    active = {str(i) for i in ExamSetType.objects.filter(id__in=comps, is_active=True).values_list("id", flat=True)} if comps else set()
    if set(comps) - active:
        raise ValidationError("One of the exam sets does not exist or is switched off.")
    return comps, fields


def save_layout(*, actor, layout: ReportLayout | None, name: str, kind: str, description: str = "", components=None, fields=None, is_active: bool = True) -> ReportLayout:
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the layout a name.")
    if kind not in ReportLayout.Kind.values:
        raise ValidationError("Unknown layout type.")
    comps, flds = _clean_layout(components=components, fields=fields)
    if ReportLayout.objects.filter(school_id=actor.school_id, name=name).exclude(pk=layout.pk if layout else None).exists():
        raise ValidationError("There is already a layout with that name.")
    new = {"name": name, "kind": kind, "description": (description or "")[:300], "components": comps, "fields": flds, "is_active": bool(is_active)}
    before = None
    if layout is None:
        layout = ReportLayout.objects.create(school_id=actor.school_id, created_by=actor, **new)
        action = "create"
    else:
        before = {"name": layout.name, "kind": layout.kind, "components": layout.components, "fields": layout.fields, "is_active": layout.is_active}
        for k, v in new.items():
            setattr(layout, k, v)
        layout.save()
        action = "update"
    log_change(actor=actor, action=action, table_name="report_layout", record_id=str(layout.id), previous_value=before,
               new_value={k: new[k] for k in ("name", "kind", "components", "fields", "is_active")}, school_id=str(actor.school_id))
    return layout


def seed_starters(*, actor) -> list[ReportLayout]:
    """Creates the four starter layouts the school does not have yet (by name). Safe to run again."""
    made = []
    for kind, s in STARTERS.items():
        if not ReportLayout.objects.filter(school_id=actor.school_id, name=s["name"]).exists():
            made.append(save_layout(actor=actor, layout=None, name=s["name"], kind=kind, description=s["description"], components=[], fields=s["fields"]))
    return made


# ---------- who is in the report ----------
def _enrollments(term: Term, *, stream=None, level=None):
    base = Enrollment.objects.filter(academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).select_related("pupil", "stream", "class_level", "stream__class_level")
    if stream:
        return base.filter(stream=stream)
    return base.filter(Q(class_level=level) | Q(stream__class_level=level))


def groups_for(term: Term, *, stream=None, level=None, pupil=None) -> list[dict]:
    """[{label, stream, level, pupils}]: one per stream (and one for pupils placed in the class directly)."""
    if pupil is not None:
        e = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).select_related("stream", "class_level", "stream__class_level").first()
        if e is None:
            raise ValidationError("This pupil is not enrolled in that year.")
        stream, level = e.stream, (e.class_level or (e.stream.class_level if e.stream else None))
    if stream is not None:
        level = stream.class_level
    if level is None:
        raise ValidationError("Choose a class.")
    by_stream: dict = {}
    for e in _enrollments(term, stream=stream, level=level):
        by_stream.setdefault(e.stream, []).append(e.pupil)
    out = []
    for st, pupils in sorted(by_stream.items(), key=lambda kv: (kv[0] is None, kv[0].display_name if kv[0] else "")):
        pupils = sorted({p.id: p for p in pupils}.values(), key=lambda p: (p.last_name, p.first_name))
        out.append({"label": st.display_name if st else level.name, "stream": st, "level": level, "pupils": pupils})
    return out


# ---------- results, from the engine ----------
def scheme_descriptor(scheme: ResultScheme) -> dict:
    return {"id": str(scheme.id), "name": scheme.name, "method": scheme.method, "best_n": scheme.best_n, "missing_rule": scheme.missing_rule,
            "components": [{"set_type": str(c.set_type_id), "name": c.set_type.name, "weight": str(c.weight_percent), "included": c.included}
                           for c in sorted(scheme.components.all(), key=lambda c: (c.set_type.sequence, c.set_type.name))]}


def component_to_json(c: dict) -> dict:
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in c.items()}


def component_from_json(c: dict) -> dict:
    out = dict(c)
    for k in ("weight", "percentage", "raw", "max", "contribution"):
        out[k] = Decimal(c[k]) if c.get(k) is not None else None
    return out


def _grader(school_id, subject_id, level_id, on_date):
    scale = None
    from apps.assessments.services import resolve_scale
    from apps.tenancy.models import GradingBand
    scale = resolve_scale(school_id=school_id, subject_id=subject_id, class_level_id=level_id, on_date=on_date)
    bands = list(GradingBand.objects.filter(grading_scale=scale)) if scale else []

    def grade(final):
        if final is None:
            return "", None
        band = next((b for b in bands if b.min_score <= final <= b.max_score), None)
        return (band.grade_label, band.points) if band else ("", None)
    return grade


def group_results(*, term: Term, group: dict, subject_ids=None, only: set | None = None, force_live: bool = False) -> dict:
    """
    {"scheme": descriptor|None, "subjects": [(id, name)], "results": {(pupil_id, subject_id): result}}.
    A result: source (live | published | legacy), components, final, earned, possible, weight_assessed, weight_total,
    outstanding, states (every scheme set's state, whatever `only` selects), grade, stored_position, final_basis.
    Live results are built from marks by the engine; published ones come from the card's snapshot.
    """
    from apps.assessments.services import _expected_assessments
    from apps.academics_structure.models import Subject

    pupils, level, stream = group["pupils"], group["level"], group["stream"]
    scheme = S.resolve_scheme(school_id=term.school_id, class_level_id=level.id, on_date=term.start_date)
    papers_q = _expected_assessments_all(term=term, stream=stream, level=level)
    subjects_by_id = {s.id: s for s in Subject.objects.filter(id__in=papers_q.values("subject_id"))}
    ids = [i for i in subjects_by_id if subject_ids is None or str(i) in {str(x) for x in subject_ids}]
    subjects = sorted(((i, subjects_by_id[i].name) for i in ids), key=lambda x: x[1])
    out = {"scheme": scheme_descriptor(scheme) if scheme else None, "subjects": subjects, "results": {}}
    pupil_ids = [p.id for p in pupils]
    locked = {} if force_live else {(r.pupil_id, r.subject_id): r for r in TermResult.objects.filter(pupil_id__in=pupil_ids, term=term, is_locked=True)}
    cards: dict = {}
    if locked:
        for card in ReportCard.objects.filter(pupil_id__in={k[0] for k in locked}, term=term).order_by("pupil_id", "-version"):
            cards.setdefault(card.pupil_id, card)

    live_ctx = None
    if scheme is not None and any((p.id, sid) not in locked for p in pupils for sid, _ in subjects):
        types = [c.set_type_id for c in scheme.components.all() if c.included]
        sessions = list(ExamSession.objects.filter(term=term, set_type_id__in=types).select_related("set_type"))
        papers = list(papers_q.filter(session__in=sessions, subject_id__in=ids))
        by_subject: dict = {}
        for a in papers:
            by_subject.setdefault(a.subject_id, {}).setdefault(a.session_id, []).append(a)
        scores: dict = {}
        for sc in AssessmentScore.objects.filter(pupil_id__in=pupil_ids, assessment__in=papers):
            scores.setdefault(sc.pupil_id, {})[sc.assessment_id] = sc
        live_ctx = (sessions, by_subject, scores)
    graders = {sid: _grader(term.school_id, sid, level.id, term.start_date) for sid, _ in subjects}

    for pupil in pupils:
        for sid, _name in subjects:
            key = (pupil.id, sid)
            tr = locked.get(key)
            snap = (cards[pupil.id].snapshot or {}) if tr and pupil.id in cards else {}
            entry = next((s for s in snap.get("subjects", []) if s["subject_id"] == str(sid)), None)
            if tr is not None and entry is not None and snap.get("scheme"):
                sd = snap["scheme"]
                comps = [component_from_json(c) for c in entry["components"]]
                source, grade, position = "published", (tr.grade_label, tr.points), tr.class_position
            elif tr is not None:
                # Published before snapshots existed: only the stored result is known, not the weights behind it.
                out["results"][key] = {"source": "legacy", "components": [], "final": tr.final_score, "earned": None, "possible": None,
                                       "weight_assessed": None, "weight_total": None, "outstanding": [], "states": [],
                                       "grade": (tr.grade_label, tr.points), "stored_position": tr.class_position, "method": sd_method(scheme),
                                       "scheme": out["scheme"], "set_scores": tr.set_scores or {}}
                continue
            elif scheme is not None:
                sessions, by_subject, scores = live_ctx
                built = S.build_components(scheme=scheme, sessions=sessions, papers_by_session=by_subject.get(sid, {}), scores=scores.get(pupil.id, {}))
                comps, sd, source, grade, position = built["components"], out["scheme"], "live", None, None
            else:
                tr_live = TermResult.objects.filter(pupil=pupil, subject_id=sid, term=term).first()
                out["results"][key] = {"source": "legacy", "components": [], "final": tr_live.final_score if tr_live else None, "earned": None, "possible": None,
                                       "weight_assessed": None, "weight_total": None, "outstanding": [], "states": [],
                                       "grade": (tr_live.grade_label, tr_live.points) if tr_live else ("", None), "stored_position": tr_live.class_position if tr_live else None,
                                       "method": None, "scheme": None, "set_scores": {}}
                continue
            states = [c["state"] for c in comps]
            total = S.summarise(method=sd["method"], best_n=sd["best_n"], missing_rule=sd["missing_rule"], components=comps, only=only)
            if source == "live":
                grade = graders[sid](total["final"])
            elif only is not None and total["final"] is not None:
                grade = graders[sid](total["final"])  # a subset of a published result is a new figure: grade it on today's scale
            out["results"][key] = {**total, "source": source, "states": states, "grade": grade, "stored_position": position if only is None else None,
                                   "method": sd["method"], "scheme": sd, "set_scores": {}}
    return out


def sd_method(scheme):
    return scheme.method if scheme else None


def _expected_assessments_all(*, term, stream, level):
    q = Q(class_level=level) | (Q(stream=stream) if stream else Q(stream__class_level=level))
    return Assessment.objects.filter(q, term=term)


def is_final(res: dict, term: Term, covers_all: bool) -> bool:
    if res["source"] in ("published", "legacy"):
        return covers_all
    states = res["states"]
    if S.PENDING in states or (S.NOT_HELD in states and term.status != Term.Status.CLOSED):
        return False
    return covers_all


# ---------- building the tables ----------
def _method_note(sd) -> str:
    if sd is None:
        return ""
    rule = "A set that was not sat is ignored and the rest rescaled." if sd["missing_rule"] == ResultScheme.MissingRule.RESCALE else "A set that was not sat counts as zero."
    if sd["method"] == ResultScheme.Method.WEIGHTED:
        return f"Method: weighted by percentage ({sd['name']}). Contribution = percentage × weight ÷ 100; the result is the sum of the contributions over the weight assessed. {rule}"
    if sd["method"] == ResultScheme.Method.AVERAGE:
        return f"Method: equal average of the exam sets ({sd['name']}). The result is the mean of the set percentages, not a sum of contributions. {rule}"
    return f"Method: average of the best {sd['best_n']} exam sets ({sd['name']}). Sets counted are marked ✓; the result is not a sum of contributions. {rule}"


def _pick_components(sd: dict, layout: dict, set_type_id, results: dict, term: Term) -> tuple[list, list, set | None]:
    """-> (component metas to show, notes, `only` ids or None when every counted set is included)."""
    notes = []
    available = {c["set_type"]: c for c in sd["components"] if c["included"]}
    if set_type_id:
        wanted = [str(set_type_id)]
    elif layout["components"]:
        wanted = layout["components"]
    else:
        wanted = None
    if wanted is not None:
        missing = [w for w in wanted if w not in available]
        for w in missing:
            name = ExamSetType.objects.filter(pk=w).values_list("name", flat=True).first() or "An exam set"
            notes.append(f"{name} is not part of this class's result scheme and was left out.")
        wanted = [w for w in wanted if w in available]
        if not wanted:
            raise ValidationError("None of the chosen exam sets is part of this class's result scheme.")
        metas = [available[w] for w in wanted]
    else:
        # Everything the scheme counts that has results for someone; the rest are listed as outstanding.
        ids = [c["set_type"] for c in sd["components"] if c["included"]]
        have = {c["set_type"] for r in results.values() for c in r["components"] if c["state"] not in (S.PENDING, S.NOT_HELD)}
        metas = [available[i] for i in ids if i in have] or [available[i] for i in ids]
    only = {m["set_type"] for m in metas}
    return metas, notes, (None if only == set(available) else only)


def _columns(metas: list, fields: list, sd: dict) -> list[dict]:
    """Per-component columns, in the layout's order. Each: header, kind (cell kind), set_type."""
    weighted = sd["method"] == ResultScheme.Method.WEIGHTED
    best = sd["method"] == ResultScheme.Method.BEST_N
    kinds = []
    for f in fields:
        if f in ("raw_marks", "max_marks") and ("raw_max" in kinds or f in kinds):
            continue
        if f == "raw_marks" and "max_marks" in fields and len(metas) > 1:
            kinds.append("raw_max")  # one cell "raw/max" per exam set keeps a multi-set report narrow; a single set gets separate columns
        elif f == "max_marks" and "raw_marks" in fields and len(metas) > 1:
            continue
        elif f in ("raw_marks", "max_marks", "percentage"):
            kinds.append(f)
        elif f == "contribution" and weighted:
            kinds.append("contribution")
        elif f == "weight" and weighted and len(metas) == 1:
            kinds.append("weight")
    if not kinds or (not weighted and not any(k in kinds for k in ("percentage", "raw_marks", "raw_max"))):
        kinds.append("percentage")
    single = len(metas) == 1
    cols = []
    labels = {"raw_marks": "Raw score", "max_marks": "Max score", "raw_max": "Raw / max", "percentage": "Percentage", "weight": "Weight", "contribution": "Weighted contribution"}
    short = {"raw_marks": "raw", "max_marks": "max", "raw_max": "raw/max", "percentage": "%", "weight": "weight", "contribution": ""}
    show_weight = weighted and ("weight" in fields or "contribution" in fields)
    for m in metas:
        w = f" ({fmt(Decimal(m['weight']))})" if show_weight else ""
        weight_on = "contribution" if "contribution" in kinds else kinds[0]  # the weight sits on the contribution column, else the first one
        for k in kinds:
            if single:
                head = labels[k] + (f" (/{fmt(Decimal(m['weight']))})" if k == "contribution" else "")
            else:
                head = m["name"] + (w if k == weight_on else "") + (f" {short[k]}" if short[k] else "")
            cols.append({"header": head, "kind": k, "set_type": m["set_type"], "best": best})
    return cols


def _comp_lookup(res: dict) -> dict:
    return {c["set_type"]: c for c in res["components"]}


def _cell_text(c: dict, kind: str, best: bool) -> str:
    text = cell(c, kind)
    return text + " ✓" if best and c.get("counted") and c["state"] not in (S.PENDING, S.NOT_HELD, S.EXCUSED) else text


def _remarks(pupil: Pupil, term: Term) -> dict:
    from apps.assessments.services import _remark_snapshot, _term_attendance_percent
    card = ReportCard.objects.filter(pupil=pupil, term=term).order_by("-version").first()
    if card:
        data = {"class_teacher_comment": card.class_teacher_comment, "head_teacher_comment": card.head_teacher_comment, "conduct": card.conduct,
                "promotion_decision": card.promotion_decision, "promotion_reason": card.promotion_reason, "attendance": card.attendance_percent_snapshot}
    else:
        snap = _remark_snapshot(pupil, term)
        data = {**{k: snap.get(k, "") for k in ("class_teacher_comment", "head_teacher_comment", "conduct", "promotion_decision", "promotion_reason")},
                "attendance": _term_attendance_percent(pupil, term)}
    return data


def _positions_for(group_results_: dict, value_of) -> tuple[dict, dict]:
    """Overall average and its dense position among the group's pupils, from the per-subject values."""
    avgs: dict = {}
    for p, vals in group_results_.items():
        nums = [v for v in (value_of(r) for r in vals.values()) if v is not None]
        avgs[p] = (sum(nums) / len(nums)).quantize(Q2) if nums else None
    return avgs, _dense(avgs)


def build_report(*, term: Term, report: str, class_level=None, stream=None, pupil=None, set_type=None, subject=None, layout: dict | None = None) -> dict:
    """The whole report as neutral data: blocks of tables. See the module docstring."""
    if report not in REPORTS:
        raise ValidationError("Unknown report format.")
    layout = layout or resolve_layout(school_id=term.school_id, report=report)
    fields = layout["fields"]
    if report == "pupil" and pupil is None and not (stream or class_level):
        raise ValidationError("Choose a pupil, or a class to print every pupil's report.")
    if report == "consolidated":
        if class_level is None and stream is not None:
            class_level, stream = stream.class_level, None
        stream = None
    if report == "stream" and stream is None:
        raise ValidationError("Choose a stream.")
    if report in ("class", "consolidated") and class_level is None and stream is None:
        raise ValidationError("Choose a class.")
    groups = groups_for(term, stream=stream, level=class_level, pupil=pupil if report == "pupil" and pupil is not None else None)
    if not groups or not any(g["pupils"] for g in groups):
        raise ValidationError("There are no pupils in that class for this term.")
    subj_ids = [subject.id] if subject is not None else None

    # Class-wide context for positions: the whole class for a class/consolidated report, the pupil's stream (or class) for a pupil report.
    ctx = [(g, group_results(term=term, group=g, subject_ids=subj_ids)) for g in groups]
    sd = next((r["scheme"] for _, r in ctx if r["scheme"]), None)
    if sd is None:
        raise ValidationError("This class has no result scheme yet. Set one up under Term results setup, then print exam-set reports.")
    all_results = {k: v for _, r in ctx for k, v in r["results"].items()}
    metas, notes, only = _pick_components(sd, layout, set_type.id if set_type else None, all_results, term)
    if only is not None:  # recompute totals over just the chosen sets so every figure agrees with the engine
        ctx = [(g, group_results(term=term, group=g, subject_ids=subj_ids, only=only)) for g in groups]
        all_results = {k: v for _, r in ctx for k, v in r["results"].items()}
    covers_all = only is None
    weighted = sd["method"] == ResultScheme.Method.WEIGHTED
    final_flags = [is_final(r, term, covers_all) for r in all_results.values()]
    single_set = len(metas) == 1 and set_type is not None
    status = "exam_set" if single_set else ("final" if final_flags and all(final_flags) else "interim")
    status_label = {"exam_set": f"{metas[0]['name'].upper()} — EXAM SET RESULT (not the term result)" if single_set else "",
                    "final": "FINAL TERM RESULT",
                    "interim": "INTERIM / PROVISIONAL RESULT — not the final term result"}[status]
    outstanding: dict = {}
    for r in all_results.values():
        for c in r["components"]:
            if c["state"] in (S.PENDING, S.NOT_HELD) and c["name"] not in outstanding:
                outstanding[c["name"]] = c["state"]
    if status == "interim":
        pend = [n for n, s in outstanding.items() if s == S.PENDING]
        nh = [n for n, s in outstanding.items() if s == S.NOT_HELD]
        if only is not None:
            skipped = [m["name"] for m in sd["components"] if m["included"] and m["set_type"] not in only]
            if skipped:
                notes.append(f"Not included in this report: {', '.join(skipped)}.")
        if pend:
            notes.append(f"Not yet completed (pending): {', '.join(pend)}.")
        if nh:
            notes.append(f"Not held so far: {', '.join(nh)}.")
        notes.append("This report will be replaced by the final term result once the remaining exam sets are completed.")
    if any(r["source"] == "legacy" for r in all_results.values()):
        notes.append("Some results were published before weightings were recorded; for those only the final result is shown.")
    if any(c["state"] == S.MISSING for r in all_results.values() for c in r["components"]):
        notes.append("* The pupil is missing one or more marks in this exam set; the missing marks count as zero.")
    if any(c["state"] == S.EXCUSED for r in all_results.values() for c in r["components"]):
        notes.append("Excused: the pupil was excused from this exam set and it is left out of their result.")
    notes.append(_method_note(sd))

    cols = _columns(metas, fields, sd)

    def value_of(r):  # the figure a pupil is ranked and averaged on
        if single_set:
            c = _comp_lookup(r).get(metas[0]["set_type"])
            return c["percentage"] if c else None
        return r["final"]

    school_id = term.school_id
    by_group_pupil = {id(g): {p.id: {sid: r["results"][(p.id, sid)] for sid, _ in r["subjects"] if (p.id, sid) in r["results"]} for p in g["pupils"]}
                      for g, r in ctx}
    avgs_all, pos_all = _positions_for({p: v for g, _ in ctx for p, v in by_group_pupil[id(g)].items()}, value_of)
    # A subject position is each pupil's rank on that subject among the class (or the stream, for a stream report).
    subject_rank: dict = {}
    for g, res in ctx:
        pool = {p: by_group_pupil[id(g)][p] for p in by_group_pupil[id(g)]} if report in ("stream", "pupil") else \
               {p: v for gg, _ in ctx for p, v in by_group_pupil[id(gg)].items()}
        for sid, _n in res["subjects"]:
            ranked = _dense({p: (value_of(v[sid]) if sid in v else None) for p, v in pool.items()})
            for p, pos in ranked.items():
                subject_rank[(p, sid)] = pos

    meta = {"title": "", "school_id": str(school_id), "term": term.name, "year": term.academic_year.name, "status": status, "status_label": status_label,
            "scheme": {"name": sd["name"], "method": sd["method"], "missing_rule": sd["missing_rule"], "best_n": sd["best_n"]},
            "components": [{"id": m["set_type"], "name": m["name"], "weight": m["weight"]} for m in metas], "layout": {"id": layout["id"], "name": layout["name"], "fields": fields}}
    blocks: list = []

    def result_header():
        if single_set:
            return None
        return "Final" if status == "final" else "Interim %"

    def pupil_rows(g, res, p):
        rows = []
        for sid, sname in res["subjects"]:
            r = res["results"].get((p.id, sid))
            if r is None:
                continue
            look = _comp_lookup(r)
            row = [sname]
            for col in cols:
                c = look.get(col["set_type"])
                row.append(_cell_text(c, col["kind"], col["best"]) if c else ("—" if r["source"] != "legacy" else "n/a"))
            if not single_set:
                if weighted and "contribution" in fields and r["source"] != "legacy":
                    row.append(f"{fmt(r['earned'])}/{fmt(r['possible'])}")
                row.append(fmt(r["final"]))
            if "grade" in fields:
                row.append(r["grade"][0] or "—")
            if "subject_position" in fields:
                pos = r["stored_position"] if (r["source"] != "live" and only is None and r["stored_position"]) else subject_rank.get((p.id, sid))
                row.append(str(pos) if pos else "—")
            rows.append(row)
        return rows

    def pupil_headers(res):
        h = ["Subject"] + [c["header"] for c in cols]
        if not single_set:
            if weighted and "contribution" in fields:
                h.append("Total earned")
            h.append(result_header())
        if "grade" in fields:
            h.append("Grade")
        if "subject_position" in fields:
            h.append("Subject pos.")
        return h

    if report == "pupil":
        for g, res in ctx:
            avgs, poss = _positions_for(by_group_pupil[id(g)], value_of)
            for p in (g["pupils"] if pupil is None else [x for x in g["pupils"] if x.id == pupil.id]):
                rem = _remarks(p, term) if any(f in fields for f in ("class_teacher_comment", "head_teacher_comment", "attendance", "conduct", "promotion")) else {}
                rows = pupil_rows(g, res, p)
                headers = pupil_headers(res)
                summary = []
                if "overall_average" in fields:
                    summary.append(("Overall average", fmt(avgs[p.id])))
                if "class_position" in fields:
                    summary.append(("Position in " + g["label"], f"{poss[p.id]} of {len(g['pupils'])}" if poss.get(p.id) else "—"))
                if not single_set and weighted and status != "final" and res["subjects"]:
                    firsts = [res["results"][(p.id, sid)] for sid, _ in res["subjects"] if (p.id, sid) in res["results"] and res["results"][(p.id, sid)]["possible"] is not None]
                    if firsts:
                        summary.append(("Weight assessed so far", f"{fmt(firsts[0]['weight_assessed'])}% of {fmt(firsts[0]['weight_total'])}%"))
                if "attendance" in fields and rem.get("attendance") is not None:
                    summary.append(("Attendance", f"{fmt(rem['attendance'])}%"))
                if "conduct" in fields and rem.get("conduct"):
                    summary.append(("Conduct", dict(CONDUCT_CHOICES).get(rem["conduct"], rem["conduct"])))
                if "promotion" in fields and rem.get("promotion_decision"):
                    from apps.assessments.models import PromotionDecision
                    summary.append(("Year-end decision", dict(PromotionDecision.Decision.choices).get(rem["promotion_decision"], "") + (f" ({rem['promotion_reason']})" if rem.get("promotion_reason") else "")))
                comments = []
                if "class_teacher_comment" in fields:
                    comments.append(("Class teacher’s comment", rem.get("class_teacher_comment", "")))
                if "head_teacher_comment" in fields:
                    comments.append(("Head teacher’s comment", rem.get("head_teacher_comment", "")))
                blocks.append({"kind": "pupil", "pupil_id": str(p.id), "heading": p.full_name,
                               "info": [("Pupil", p.full_name), ("Admission no.", p.admission_number), ("Class", g["label"]), ("Term", f"{term.academic_year.name} — {term.name}"),
                                        ("Exam set" + ("s" if len(metas) > 1 else ""), ", ".join(m["name"] for m in metas))],
                               "tables": [{"title": None, "headers": headers, "rows": rows, "right": list(range(1, len(headers)))}],
                               "summary": summary, "comments": comments})
    else:
        for g, res in ctx:
            subs = res["subjects"]
            peer = by_group_pupil[id(g)]
            stream_avgs, stream_pos = _positions_for(peer, value_of)
            if single_set:
                kinds = []
                for f in fields:
                    k = {"raw_marks": "raw_max" if "max_marks" in fields else "raw_marks"}.get(f, f)
                    if k in ("raw_max", "raw_marks", "percentage") or (k == "contribution" and weighted):
                        if k not in kinds:
                            kinds.append(k)
                kinds = kinds or ["percentage"]
            else:
                kinds = ["result"] + (["earned"] if weighted and "contribution" in fields else [])
            tables = []
            for kind in kinds:
                headers = ["Adm. no.", "Pupil"] + [n[:12] for _, n in subs]
                rows = []
                order = sorted(g["pupils"], key=lambda p: (stream_pos.get(p.id) is None, stream_pos.get(p.id) or 0, p.last_name, p.first_name))
                for p in order:
                    cells, nums, tot_raw, tot_max = [], [], Decimal("0"), Decimal("0")
                    for sid, _n in subs:
                        r = peer[p.id].get(sid)
                        if r is None:
                            cells.append("—"); continue
                        c = _comp_lookup(r).get(metas[0]["set_type"]) if single_set else None
                        if single_set:
                            if c is None:
                                cells.append("n/a")
                            else:
                                cells.append(_cell_text(c, kind, False))
                                if c["percentage"] is not None and kind == "percentage":
                                    nums.append(c["percentage"])
                                if c["contribution"] is not None and kind == "contribution":
                                    nums.append(c["contribution"])
                                if c["raw"] is not None and kind in ("raw_max", "raw_marks"):
                                    tot_raw += c["raw"]; tot_max += c["max"]
                        elif kind == "result":
                            flag = "" if is_final(r, term, covers_all) else "ᵖ"
                            cells.append(fmt(r["final"]) + (flag if r["final"] is not None else ""))
                            if r["final"] is not None:
                                nums.append(r["final"])
                        else:
                            cells.append("—" if r["earned"] is None else f"{fmt(r['earned'])}/{fmt(r['possible'])}")
                            if r["earned"] is not None:
                                nums.append(r["earned"])
                    first = kind in ("percentage", "result")
                    extra = []
                    if kind in ("raw_max", "raw_marks"):
                        extra = [fmt(tot_raw), fmt(tot_max)]
                    else:
                        extra = [fmt(sum(nums)) if nums else "—"]
                        if first or kind in ("contribution", "earned"):
                            extra.append(fmt((sum(nums) / len(nums)).quantize(Q2)) if nums else "—")
                    row = [p.admission_number, p.full_name] + cells + extra
                    if first:
                        if report == "consolidated":
                            row += [str(stream_pos[p.id]) if stream_pos.get(p.id) else "—", str(pos_all[p.id]) if pos_all.get(p.id) else "—"]
                        else:
                            row.append(str(pos_all[p.id]) if pos_all.get(p.id) else "—")
                    rows.append(row)
                extra_h = ["Total raw", "Total max"] if kind in ("raw_max", "raw_marks") else ["Total", "Average"]
                if first:
                    extra_h += ["Stream pos.", "Class pos."] if report == "consolidated" else ["Pos."]
                label = {"raw_max": "Raw marks / maximum", "raw_marks": "Raw marks", "percentage": "Percentage achieved", "contribution": "Weighted contribution",
                         "result": "Final result %" if status == "final" else "Interim result % (ᵖ = provisional)", "earned": "Weighted marks earned"}[kind]
                tables.append({"title": label if len(kinds) > 1 or report == "consolidated" else label, "headers": headers + extra_h, "rows": rows,
                               "right": list(range(2, len(headers + extra_h)))})
            blocks.append({"kind": "broadsheet", "heading": g["label"], "info": [("Class / stream", g["label"]), ("Term", f"{term.academic_year.name} — {term.name}"),
                                                                             ("Exam set" + ("s" if len(metas) > 1 else ""), ", ".join(m["name"] for m in metas)),
                                                                             ("Pupils", str(len(g["pupils"])))],
                           "tables": tables, "summary": [], "comments": []})
        if report == "consolidated" and len(ctx) > 1:
            rows = []
            for g, res in ctx:
                vals = [a for a in (_positions_for({p: v for p, v in by_group_pupil[id(g)].items()}, value_of)[0]).values() if a is not None]
                rows.append([g["label"], str(len(g["pupils"])), fmt((sum(vals) / len(vals)).quantize(Q2)) if vals else "—", fmt(max(vals)) if vals else "—", fmt(min(vals)) if vals else "—"])
            blocks.append({"kind": "summary", "heading": "Class summary by stream", "info": [], "summary": [], "comments": [],
                           "tables": [{"title": "Streams compared (overall average)", "headers": ["Stream", "Pupils", "Average", "Highest", "Lowest"], "rows": rows, "right": [1, 2, 3, 4]}]})
    title = {"pupil": "INDIVIDUAL RESULTS", "class": "CLASS BROADSHEET", "stream": "STREAM BROADSHEET", "consolidated": "CONSOLIDATED CLASS REPORT"}[report]
    meta["title"] = title
    meta["notes"] = notes
    meta["landscape"] = report != "pupil" or len(cols) > 5
    return {"meta": meta, "blocks": blocks}


# ---------- freezing a published card ----------
def build_snapshots(*, term: Term, groups: list, layout: dict, grading_key: str = "") -> dict:
    """
    {pupil id: snapshot} for every pupil in the groups, built by the engine from the marks as they are now.
    Call it after results are calculated and before they are locked. The snapshot holds the scheme as it
    was (method, missing rule, weights), each subject's component results, the final, grade and position.
    """
    snaps: dict = {}
    for g in groups:
        res = group_results(term=term, group=g, force_live=True)
        trs = {(r.pupil_id, r.subject_id): r for r in TermResult.objects.filter(pupil__in=g["pupils"], term=term)}
        names = dict(res["subjects"])
        previous = {}
        for card in ReportCard.objects.filter(pupil__in=g["pupils"], term=term).order_by("pupil_id", "-version"):
            previous.setdefault(card.pupil_id, card.snapshot or {})
        for p in g["pupils"]:
            subjects, finals = [], []
            for (pid, sid), tr in sorted(((k, v) for k, v in trs.items() if k[0] == p.id), key=lambda kv: names.get(kv[0][1], "")):
                r = res["results"].get((pid, sid))
                entry = {"subject_id": str(sid), "subject": tr.subject.name, "final": str(tr.final_score) if tr.final_score is not None else None,
                         "grade": tr.grade_label, "points": tr.points, "position": tr.class_position, "missing_marks": tr.missing_marks,
                         "continuous": str(tr.continuous_score) if tr.continuous_score is not None else None,
                         "exam": str(tr.exam_score) if tr.exam_score is not None else None, "components": [], "earned": None, "possible": None,
                         "weight_assessed": None, "weight_total": None}
                if r is not None and r["scheme"] is not None and r["components"]:
                    entry["components"] = [component_to_json(c) for c in r["components"]]
                    for k in ("earned", "possible", "weight_assessed", "weight_total"):
                        entry[k] = str(r[k]) if r[k] is not None else None
                if tr.is_locked:  # already published: a re-issue keeps what that result was, it never recomputes it from today's setup
                    old = next((x for x in previous.get(p.id, {}).get("subjects", []) if x["subject_id"] == str(sid)), None)
                    entry = old or entry
                subjects.append(entry)
                if tr.final_score is not None:
                    finals.append(tr.final_score)
            snaps[p.id] = {"version": 1, "status": "final", "scheme": res["scheme"], "subjects": subjects, "grading_key": grading_key,
                           "average": str((sum(finals) / len(finals)).quantize(Q2)) if finals else None, "layout": layout}
    return snaps


# ---------- renderers (same tables, two formats) ----------
def render_pdf(school, data: dict) -> bytes:
    branding = resolve(school.id)
    theme = pdf.Theme(branding.accent_color)
    meta = data["meta"]
    story: list = []
    for i, b in enumerate(data["blocks"]):
        if i:
            story.append(PageBreak())
        story += pdf.letterhead(school, branding, theme)
        story += [Paragraph(pdf.esc(meta["title"]), theme.h1), Spacer(1, 4)]
        story += [Paragraph(pdf.esc(meta["status_label"]), theme.h2), Spacer(1, 2)] if meta["status_label"] else []
        if b["info"]:
            story += [pdf.key_value_grid(b["info"], cols=3 if meta["landscape"] else 2), Spacer(1, 4)]
        width = (297 if meta["landscape"] else 210) * mm - 36 * mm
        for t in b["tables"]:
            if t["title"]:
                story += [Paragraph(pdf.esc(t["title"]), theme.h2), Spacer(1, 2)]
            n = len(t["headers"])
            first = 38 * mm
            if b["kind"] == "broadsheet":
                widths = [14 * mm, 34 * mm] + [(width - 48 * mm) / max(n - 2, 1)] * (n - 2)
            else:  # share the width by what each column has to hold, so headers break at spaces, not mid-word
                need = [max([len(w) for w in str(h).split()] + [len(str(r[i])) for r in t["rows"]] + [4]) for i, h in enumerate(t["headers"])]
                rest = sum(need[1:]) or 1
                widths = [first] + [(width - first) * need[i] / rest for i in range(1, n)]
            story.append(pdf.data_table(t["headers"], t["rows"] or [["No results"] + [""] * (n - 1)], widths, right_cols=tuple(t["right"]), theme=theme))
            story.append(Spacer(1, 6))
        if b["summary"]:
            story += [pdf.key_value_grid(b["summary"], cols=3), Spacer(1, 4)]
        for title, text in b["comments"]:
            body = Paragraph(pdf.esc(text), pdf.BODY) if text else Paragraph("_" * 98, pdf.SMALL)
            story += [Paragraph(pdf.esc(title), theme.h2), Spacer(1, 4 if text else 18), body, Spacer(1, 8)]
        if i == len(data["blocks"]) - 1 or b["kind"] == "pupil":
            for n_ in meta["notes"]:
                story.append(Paragraph(pdf.esc(n_), pdf.SMALL))
    footer = f"{school.name} · {meta['term']} {meta['year']} · {meta['layout']['name']}"
    return pdf.build_pdf(story, title=meta["title"], footer=footer, landscape=meta["landscape"])


_NUM = re.compile(r"^-?\d+(\.\d+)?$")


def _sheet_name(wb, base: str) -> str:
    base = re.sub(r"[\[\]\*\?/\\:]", " ", base)[:28].strip() or "Sheet"
    name, n = base, 2
    while name in wb.sheetnames:
        name = f"{base[:25]} {n}"; n += 1
    return name


def render_xlsx(data: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    meta = data["meta"]
    for b in data["blocks"]:
        for t in b["tables"]:
            ws = wb.create_sheet(_sheet_name(wb, f"{b['heading']} {t['title'] or ''}".strip()))
            ws.append([meta["title"] + " — " + b["heading"]]); ws["A1"].font = Font(bold=True, size=13)
            if meta["status_label"]:
                ws.append([meta["status_label"]]); ws.cell(ws.max_row, 1).font = Font(bold=True)
            for label, value in b["info"]:
                ws.append([label, value])
            if t["title"]:
                ws.append([t["title"]]); ws.cell(ws.max_row, 1).font = Font(bold=True)
            ws.append([])
            ws.append(t["headers"])
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
            for row in t["rows"]:
                ws.append([float(c) if _NUM.match(c) else c for c in row])
            for label, value in b["summary"]:
                ws.append([label, value])
            for title, text in b["comments"]:
                ws.append([title, text])
            ws.append([])
            for n in meta["notes"]:
                ws.append([n])
            ws.column_dimensions["A"].width = 22
    out = io.BytesIO(); wb.save(out)
    return out.getvalue()


def filename(data: dict, ext: str) -> str:
    safe = re.sub(r"[^a-z0-9]+", "-", f"{data['meta']['title']} {data['meta']['term']}".lower()).strip("-")
    return f"{safe}.{ext}"


def options(*, school_id) -> dict:
    """What the report pages can offer: exam set types (from setup, never hard-coded), fields, formats, layouts."""
    return {
        "set_types": [{"id": str(t.id), "name": t.name, "kind": t.kind} for t in ExamSetType.objects.filter(is_active=True)],
        "fields": [{"key": k, "label": v} for k, v in FIELDS],
        "reports": [{"key": "pupil", "label": "Individual pupil report"}, {"key": "class", "label": "Class broadsheet"},
                    {"key": "stream", "label": "Stream broadsheet"}, {"key": "consolidated", "label": "Consolidated class report (all streams)"}],
        "kinds": [{"key": k, "label": v} for k, v in ReportLayout.Kind.choices],
    }
