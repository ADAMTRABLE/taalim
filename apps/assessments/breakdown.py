"""
Taking a term result apart: the one place that says what each exam set contributed.

Every report (an exam-set printout, a broadsheet, a visitation-day report, a report card, an Excel export) reads its figures
from here. Nothing in PDF or Excel generation calculates anything of its own. The arithmetic is `schemes.combine`, the same
function that builds the stored `TermResult`, so the numbers can never disagree.

For one pupil, one subject, one exam set (a "component" of the scheme) it keeps these apart and never overwrites one with
another:

  raw / max      marks achieved and the most possible (information; paper weights inside a set are relative)
  percentage     the set result, 0 to 100 (what `SetResult.score` holds)
  weight         what the scheme says this set is worth
  contribution   percentage x weight / 100: the marks this set adds to the term result (weighted schemes only)
  state          complete | pending | missing_marks | excused | not_held, never blurred into one another:
                   not_held       the school has not held this set (no event, or no paper for this subject)
                   pending        held but marking is not finished / the event is not closed
                   missing_marks  the event is closed but this pupil has no mark on a paper
                   excused        every paper of this set was excused for this pupil
                   complete       closed and marked (continuous assessment counts as it stands)

A schools with no result scheme keeps the old continuous/exam result: `subject_breakdown` returns None for it.
"""
from __future__ import annotations

from decimal import Decimal

from apps.assessments import schemes
from apps.assessments.models import (
    Assessment, AssessmentScore, ExamSession, ExamSetType, ResultScheme, SetResult, TermResult,
)
from apps.pupils.models import Enrollment

HUNDRED = Decimal("100")
CENT = Decimal("0.01")
STATE_LABEL = {"complete": "Done", "pending": "Pending", "missing_marks": "Marks missing", "excused": "Excused", "not_held": "Not held"}
CLOSED_STATUSES = (ExamSession.Status.CLOSED, ExamSession.Status.MODERATED)


def q2(x):
    return None if x is None else Decimal(x).quantize(CENT)


def scheme_snapshot(scheme: ResultScheme) -> dict:
    """The scheme as it stood, in plain JSON, so a printed report can be reproduced after the scheme is edited."""
    comps = sorted(scheme.components.select_related("set_type"), key=lambda c: (c.set_type.sequence, c.set_type.name))
    return {
        "id": str(scheme.id), "name": scheme.name, "method": scheme.method, "best_n": scheme.best_n, "missing_rule": scheme.missing_rule,
        "class_level": scheme.class_level.name if scheme.class_level_id else None,
        "effective_from": scheme.effective_from.isoformat() if scheme.effective_from else None,
        "components": [{"set_type": str(c.set_type_id), "name": c.set_type.name, "kind": c.set_type.kind, "weight": str(c.weight_percent), "included": c.included} for c in comps],
    }


class TermData:
    """Everything needed to take results apart for a group of pupils in one term, loaded in a handful of queries."""

    def __init__(self, term, pupils):
        self.term = term
        self.pupils = list(pupils)
        ids = [p.id for p in self.pupils]
        self.placement: dict = {}      # pupil id -> (class level id, stream id)
        enrolments = Enrollment.objects.filter(pupil_id__in=ids, academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).select_related("stream")
        for e in enrolments:
            self.placement[e.pupil_id] = (e.class_level_id or (e.stream.class_level_id if e.stream_id else None), e.stream_id)
        self.sessions = list(ExamSession.objects.filter(term=term).select_related("set_type"))
        self.assessments = list(Assessment.objects.filter(term=term, session__isnull=False).select_related("subject"))
        self.by_subject: dict = {}
        for a in self.assessments:
            self.by_subject.setdefault(a.subject_id, []).append(a)
        self.scores = {(s.pupil_id, s.assessment_id): s for s in AssessmentScore.objects.filter(pupil_id__in=ids, assessment__term=term)}
        self.set_results = {(r.pupil_id, r.subject_id, r.session_id): r for r in SetResult.objects.filter(pupil_id__in=ids, term=term)}
        self.term_results = {(r.pupil_id, r.subject_id): r for r in TermResult.objects.filter(pupil_id__in=ids, term=term).select_related("subject", "grading_scale")}
        self._scheme_by_level: dict = {}

    def scheme_for(self, pupil) -> ResultScheme | None:
        level = self.placement.get(pupil.id, (None, None))[0]
        if level not in self._scheme_by_level:
            self._scheme_by_level[level] = schemes.resolve_scheme(school_id=pupil.school_id, class_level_id=level, on_date=self.term.start_date)
        return self._scheme_by_level[level]

    def subjects_of(self, pupil) -> list:
        rows = [r for (pid, _), r in self.term_results.items() if pid == pupil.id]
        return sorted((r.subject for r in rows), key=lambda s: s.name)

    def _papers(self, pupil, subject_id) -> list:
        level, stream = self.placement.get(pupil.id, (None, None))
        return [a for a in self.by_subject.get(subject_id, []) if (a.stream_id and a.stream_id == stream) or (not a.stream_id and a.class_level_id == level)]


def _state(component_type: ExamSetType, sessions: list, papers: list, pupil, data: TermData, pct) -> str:
    if not sessions or not papers:
        return "not_held"
    marks = [data.scores.get((pupil.id, a.id)) for a in papers]
    if all(m is not None and m.status == AssessmentScore.Status.EXCUSED for m in marks):
        return "excused"
    if component_type.kind == ExamSetType.Kind.CONTINUOUS:
        return "complete" if pct is not None else "pending"   # continuous assessment counts as it stands
    in_play = {a.session_id for a in papers}
    closed = all(s.status in CLOSED_STATUSES for s in sessions if s.id in in_play)
    if any(m is None for m in marks):
        return "missing_marks" if closed else "pending"
    return "complete" if closed else "pending"


def subject_breakdown(data: TermData, pupil, subject_id) -> dict | None:
    """One subject's result taken apart by the pupil's scheme. None when no scheme applies (the old result stands)."""
    scheme = data.scheme_for(pupil)
    if scheme is None:
        return None
    papers = data._papers(pupil, subject_id)
    comps = sorted(scheme.components.all(), key=lambda c: (c.set_type.sequence, c.set_type.name))
    weighted = scheme.method == ResultScheme.Method.WEIGHTED
    out, by_type = [], {}
    for c in comps:
        sessions = [s for s in data.sessions if s.set_type_id == c.set_type_id]
        mine = [a for a in papers if a.session_id in {s.id for s in sessions}]
        results = [data.set_results[(pupil.id, subject_id, s.id)] for s in sessions if (pupil.id, subject_id, s.id) in data.set_results]
        scored = [r.score for r in results if r.score is not None]
        pct = q2(sum(scored) / len(scored)) if scored else None      # the same average compute_for_pupil takes across a set's sessions
        got = [(data.scores.get((pupil.id, a.id)), a) for a in mine]
        raw = sum((m.score for m, _ in got if m is not None and m.status == AssessmentScore.Status.PRESENT and m.score is not None), Decimal("0")) if mine else None
        top = sum((a.max_score for m, a in got if m is not None and m.status in (AssessmentScore.Status.PRESENT, AssessmentScore.Status.ABSENT)), 0) if mine else None
        if c.included and pct is not None:
            by_type[c.set_type_id] = pct
        out.append({
            "set_type": str(c.set_type_id), "name": c.set_type.name, "kind": c.set_type.kind, "weight": Decimal(c.weight_percent), "included": c.included,
            "state": _state(c.set_type, sessions, mine, pupil, data, pct),
            "ongoing": c.set_type.kind == ExamSetType.Kind.CONTINUOUS and any(s.status not in CLOSED_STATUSES for s in sessions),
            "raw": q2(raw) if raw is not None else None, "max": top, "percentage": pct,
            "contribution": q2(pct * Decimal(c.weight_percent) / HUNDRED) if (weighted and c.included and pct is not None) else None,
            "missing_marks": sum(r.missing_marks for r in results),
        })
    final = schemes.combine(scheme, by_type)
    counted = [c for c in out if c["included"] and c["percentage"] is not None]
    earned = q2(sum((c["contribution"] for c in counted), Decimal("0"))) if weighted and counted else None
    assessed = sum((c["weight"] for c in counted), Decimal("0"))
    total_weight = sum((c["weight"] for c in out if c["included"]), Decimal("0"))
    tr = data.term_results.get((pupil.id, subject_id))
    return {
        "subject_id": str(subject_id), "scheme": scheme_snapshot(scheme), "components": out, "weighted": weighted,
        "final": final, "earned": earned, "weight_assessed": assessed, "total_weight": total_weight,
        # the term result on the weights actually assessed so far (22 of 30 marks -> 73.33): what a rescale policy reports
        "normalised": q2(earned / assessed * HUNDRED) if (weighted and earned is not None and assessed > 0) else final,
        "grade": tr.grade_label if tr else "", "subject_position": tr.class_position if tr else None,
    }


def interim(bd: dict, only=None) -> dict:
    """
    The result so far, from the sets that are COMPLETE, optionally only from `only` (the sets a layout chose).
    Unfinished sets are not counted as zero unless the scheme's own missing-set rule says to; the arithmetic is
    `schemes.combine` on what is left, so the scheme's method and rule are respected, not re-implemented.
    """
    scheme = _ScopedScheme(bd["scheme"])
    chosen = None if only is None else {str(x) for x in only}
    scope = [c for c in bd["components"] if c["included"] and (chosen is None or c["set_type"] in chosen)]
    done = [c for c in scope if c["state"] == "complete" and c["percentage"] is not None]
    value = schemes.combine(scheme, {_uuid(c["set_type"]): c["percentage"] for c in done}, only={_uuid(c["set_type"]) for c in scope})
    return {
        "value": q2(value) if value is not None else None,
        "earned": q2(sum((c["contribution"] for c in done), Decimal("0"))) if bd["weighted"] and done else None,
        "weight_assessed": sum((c["weight"] for c in done), Decimal("0")),
        "weight_in_scope": sum((c["weight"] for c in scope), Decimal("0")),
        "unfinished": [{"name": c["name"], "state": c["state"], "label": STATE_LABEL[c["state"]]} for c in scope if c["state"] != "complete"],
        "complete": len(done) == len(scope) and bool(scope),
    }


def is_final(breakdowns: list[dict], term) -> bool:
    """A result may be called final only when no set it counts is still pending or short of marks."""
    if not breakdowns:
        return False
    states = {c["state"] for bd in breakdowns for c in bd["components"] if c["included"]}
    if states & {"pending", "missing_marks"}:
        return False
    if "not_held" in states:
        return term.status == "closed"     # a set that was never held only settles once the term is over
    return True


# ---- a plain-data stand-in so `schemes.combine` can run on a stored snapshot --------------------------------------------

import uuid as _uuidlib


def _uuid(value):
    return value if isinstance(value, _uuidlib.UUID) else _uuidlib.UUID(str(value))


class _Comp:
    def __init__(self, c: dict):
        self.set_type_id, self.weight_percent, self.included = _uuid(c["set_type"]), Decimal(c["weight"]), c["included"]


class _Components:
    def __init__(self, comps):
        self._c = comps

    def all(self):
        return self._c


class _ScopedScheme:
    """The scheme as saved in a snapshot, shaped like ResultScheme for `combine`. A snapshot never touches the live scheme."""

    def __init__(self, snap: dict):
        self.method, self.best_n, self.missing_rule = snap["method"], snap["best_n"], snap["missing_rule"]
        self.components = _Components([_Comp(c) for c in snap["components"]])


def jsonable(value):
    """Decimals as strings, so a breakdown can be stored in a JSON snapshot."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value
