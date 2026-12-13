"""
Results reports, as one plain table that PDF and Excel both print.

`build()` returns a dict: what to show (the layout), the figures (from `breakdown`, which uses the same arithmetic as the stored
term result) and notes on what is not finished. `reports_render` turns that dict into a PDF or an Excel file without calculating
anything, so the two can never disagree.

view = "set"   one exam set at a time: raw, maximum, percentage, weight, contribution
view = "term"  the term result from the sets a layout chooses; labelled INTERIM when sets are unfinished or left out
scope = pupil | stream | class | consolidated   (consolidated = the whole class, stream by stream)
"""
from __future__ import annotations

from decimal import Decimal
from statistics import mean

from django.core.exceptions import ValidationError

from apps.academics_structure.models import ClassLevel, Stream, Term
from apps.assessments import breakdown as bk
from apps.assessments.analysis import _dense_positions, _roster
from apps.assessments.models import ExamSetType, ReportLayout, TermRemark
from apps.assessments.report_layouts import effective_fields, effective_order, layout_snapshot
from apps.assessments.services import _resolve_grade, _term_attendance_percent
from apps.pupils.models import Enrollment

VIEWS, SCOPES = ("set", "term"), ("pupil", "stream", "class", "consolidated")


def _f(x):
    return None if x is None else float(x)


def _cell(c: dict | None) -> dict | None:
    if c is None:
        return None
    return {"set_type": c["set_type"], "name": c["name"], "state": c["state"], "state_label": bk.STATE_LABEL[c["state"]], "ongoing": c["ongoing"],
            "raw": _f(c["raw"]), "max": c["max"], "percentage": _f(c["percentage"]), "weight": _f(c["weight"]), "contribution": _f(c["contribution"])}


def _placement_label(pupil, term) -> tuple[str, str]:
    e = Enrollment.objects.filter(pupil=pupil, academic_year=term.academic_year, status=Enrollment.Status.ACTIVE).select_related("class_level", "stream__class_level").first()
    if e is None:
        return "", ""
    level = e.class_level.name if e.class_level_id else (e.stream.class_level.name if e.stream_id else "")
    return level, (e.stream.name if e.stream_id else "")


def _mean(values):
    values = [v for v in values if v is not None]
    return round(mean(values), 2) if values else None


def build(*, view: str, scope: str, term: Term, pupil=None, stream: Stream | None = None, class_level: ClassLevel | None = None,
          set_type: ExamSetType | None = None, subject=None, layout: ReportLayout | None = None) -> dict:
    if view not in VIEWS or scope not in SCOPES:
        raise ValidationError("Unknown report type.")
    if view == "set" and set_type is None:
        raise ValidationError("Choose the exam set to print.")
    if scope == "pupil":
        if pupil is None:
            raise ValidationError("Choose the pupil.")
        pupils = [pupil]
    else:
        if scope == "stream" and stream is None:
            raise ValidationError("Choose the stream.")
        if scope in ("class", "consolidated") and class_level is None:
            raise ValidationError("Choose the class.")
        pupils = _roster(term, stream if scope == "stream" else None, class_level)
    if not pupils:
        raise ValidationError("There are no pupils in that class or stream for this year.")

    data = bk.TermData(term, pupils)
    subject_ids = {subject.id} if subject else None
    fields, order = effective_fields(layout, view), effective_order(layout)
    per_pupil = {}      # pupil id -> {subject id: breakdown}
    legacy = False
    for p in pupils:
        subs = {}
        for s in data.subjects_of(p):
            if subject_ids and s.id not in subject_ids:
                continue
            bd = bk.subject_breakdown(data, p, s.id)
            if bd is None:
                legacy = True
            subs[s.id] = (s, bd)
        per_pupil[p.id] = subs
    if legacy and view == "set":
        raise ValidationError("This school has no result scheme, so there are no exam sets to print. Print the term results instead.")

    scheme_snap = next((bd["scheme"] for subs in per_pupil.values() for _, bd in subs.values() if bd), None)
    components = _components(scheme_snap, layout if view == "term" else None, set_type if view == "set" else None)
    scope_ids = {c["set_type"] for c in components}

    table = {
        "view": view, "scope": scope, "legacy": legacy, "scheme": scheme_snap, "layout": layout_snapshot(layout, view), "fields": fields, "order": order,
        "components": components, "context": _context(term, scope, pupil, stream, class_level, set_type, data),
    }
    if view == "set":
        _build_set(table, data, per_pupil, pupils, term, set_type, scope)
    else:
        _build_term(table, data, per_pupil, pupils, term, scope_ids, scheme_snap, legacy)
    if scope == "consolidated":
        _sections(table)
    table["title"] = _title(table)
    # The text the preview shows is the text the PDF prints: both come from reports_render, never from the browser.
    from apps.assessments import reports_render

    header, rows = reports_render.display_grid(table)
    table["grid"] = {"header": header, "rows": rows}
    table["notes"] = [n for n in (reports_render.grade_note(table), reports_render.method_note(table), reports_render.pending_note(table)) if n]
    return table


def _components(snap, layout, set_type) -> list:
    if not snap:
        return [{"set_type": "continuous", "name": "Continuous", "weight": None, "kind": "continuous"}, {"set_type": "exam", "name": "Exam", "weight": None, "kind": "exam"}]
    comps = [c for c in snap["components"] if c["included"]]
    if set_type is not None:
        comps = [c for c in snap["components"] if c["set_type"] == str(set_type.id)] or [{"set_type": str(set_type.id), "name": set_type.name, "weight": "0", "kind": set_type.kind, "included": False}]
    elif layout is not None and layout.set_types:
        chosen = {str(x) for x in layout.set_types}
        comps = [c for c in comps if c["set_type"] in chosen]
    return [{"set_type": c["set_type"], "name": c["name"], "weight": float(Decimal(c["weight"])) if snap["method"] == "weighted" else None, "kind": c["kind"]} for c in comps]


def _context(term, scope, pupil, stream, class_level, set_type, data) -> dict:
    ctx = {"academic_year": term.academic_year.name, "term": term.name, "set": set_type.name if set_type else "", "generated_for": scope}
    if pupil is not None:
        level, stream_name = _placement_label(pupil, term)
        ctx.update(pupil=pupil.full_name, admission_number=pupil.admission_number, class_name=level, stream=stream_name)
    else:
        ctx.update(class_name=(class_level.name if class_level else stream.class_level.name), stream=(stream.name if stream else ""))
    return ctx


def _title(t) -> str:
    what = t["context"]["set"] if t["view"] == "set" else ("VISITATION / TERM RESULTS" if t["status"] == "INTERIM" else "TERM RESULTS")
    who = {"pupil": t["context"].get("pupil", ""), "stream": f"{t['context']['class_name']} {t['context']['stream']}".strip(), "class": t["context"]["class_name"],
           "consolidated": f"{t['context']['class_name']} (all streams)"}[t["scope"]]
    return f"{what}: {who}"


# ---------------------------------------------------------------------------------------------- one exam set

def _grade(data, pupil, subject_id, pct):
    if pct is None:
        return ""
    level = data.placement.get(pupil.id, (None, None))[0]
    return _resolve_grade(school_id=pupil.school_id, final_score=pct, subject_id=subject_id, class_level_id=level, on_date=data.term.start_date)[1] or ""


def _build_set(table, data, per_pupil, pupils, term, set_type, scope):
    sid = str(set_type.id)
    table["status"] = "EXAM SET RESULT"
    table["status_note"] = "A single examination set. It is not the term result."
    subjects, rows = {}, []
    for p in pupils:
        cells = {}
        for sub_id, (s, bd) in per_pupil[p.id].items():
            comp = next((c for c in bd["components"] if c["set_type"] == sid), None)
            if comp is None or comp["state"] == "not_held":
                continue
            subjects[s.id] = s.name
            cell = _cell(comp)
            cell["grade"] = _grade(data, p, sub_id, comp["percentage"])
            cells[s.name] = cell
        level, stream_name = _placement_label(p, term)
        pcts = [c["percentage"] for c in cells.values() if c["percentage"] is not None]
        contrib = [c["contribution"] for c in cells.values() if c["contribution"] is not None]
        rows.append({"pupil": str(p.id), "admission_number": p.admission_number, "name": p.full_name, "class_name": level, "stream": stream_name, "cells": cells,
                     "average": _mean(pcts), "contribution_average": _mean(contrib), "total": round(sum(pcts), 2) if pcts else None})
    names = sorted(set(subjects.values()))
    _rank(rows)
    table["subjects"] = names
    table["pending"] = _pending_set(table, per_pupil, sid)
    if table["scope"] == "pupil":
        table["rows"] = [{"subject": n, **rows[0]["cells"][n]} for n in names if n in rows[0]["cells"]]
        table["summary"] = {"average": rows[0]["average"], "contribution_average": rows[0]["contribution_average"], "subjects": len(table["rows"])}
    else:
        table["rows"] = rows
        table["summary"] = {"pupils": len(rows), "average": _mean([r["average"] for r in rows]), "means": {n: _mean([r["cells"][n]["percentage"] for r in rows if n in r["cells"]]) for n in names}}


def _pending_set(table, per_pupil, sid) -> list:
    counts: dict = {}
    for subs in per_pupil.values():
        for s, bd in subs.values():
            comp = next((c for c in bd["components"] if c["set_type"] == sid), None)
            if comp and comp["state"] not in ("complete",):
                counts.setdefault(comp["state"], set()).add(s.name)
    return [{"name": table["context"]["set"], "state": st, "label": bk.STATE_LABEL[st], "subjects": sorted(subs)} for st, subs in counts.items()]


# ---------------------------------------------------------------------------------------------- the term view

def _build_term(table, data, per_pupil, pupils, term, scope_ids, scheme_snap, legacy):
    all_bds = [bd for subs in per_pupil.values() for _, bd in subs.values() if bd]
    included = {c["set_type"] for c in (scheme_snap or {"components": []})["components"] if c["included"]}
    partial_by_design = bool(scheme_snap) and not included <= scope_ids
    final = bool(all_bds) and not partial_by_design and bk.is_final(all_bds, term)
    if legacy:
        final, partial_by_design = True, False
    table["status"] = "FINAL" if final else "INTERIM"
    if not final:
        shown = ", ".join(c["name"] for c in table["components"])
        table["status_note"] = ("Provisional: this is the result so far, not the final term result. " +
                                (f"It shows only {shown}." if partial_by_design else "Some examination sets are not finished yet."))
    else:
        table["status_note"] = ""
    rows = []
    subjects = set()
    for p in pupils:
        level, stream_name = _placement_label(p, term)
        cells, finals = {}, []
        for sub_id, (s, bd) in per_pupil[p.id].items():
            subjects.add(s.name)
            tr = data.term_results.get((p.id, sub_id))
            if bd is None:     # the old continuous + exam result
                cells[s.name] = {"set_cells": [{"set_type": "continuous", "name": "Continuous", "state": "complete", "state_label": "Done", "percentage": _f(tr.continuous_score), "weight": None, "contribution": None, "raw": None, "max": None, "ongoing": False},
                                               {"set_type": "exam", "name": "Exam", "state": "complete", "state_label": "Done", "percentage": _f(tr.exam_score), "weight": None, "contribution": None, "raw": None, "max": None, "ongoing": False}],
                                 "value": _f(tr.final_score), "earned": None, "weight_assessed": None, "total_weight": None, "normalised": _f(tr.final_score), "grade": tr.grade_label, "subject_position": tr.class_position, "missing": tr.missing_marks}
                finals.append(_f(tr.final_score))
                continue
            shown = [c for c in bd["components"] if c["set_type"] in scope_ids]
            iv = bk.interim(bd, only=scope_ids) if not final else None
            if final:
                value, earned, assessed, normalised = bd["final"], bd["earned"], bd["weight_assessed"], bd["normalised"]
            else:
                value, earned, assessed, normalised = iv["value"], iv["earned"], iv["weight_assessed"], iv["value"]
            cells[s.name] = {"set_cells": [_cell(c) for c in shown], "value": _f(value), "earned": _f(earned), "weight_assessed": _f(assessed),
                             "total_weight": _f(bd["total_weight"] if final else iv["weight_in_scope"]) if bd["weighted"] else None,
                             # An interim report still shows a grade: the grade of the result so far, from the same grading scale the final
                             # grade uses. It is provisional and may change as the remaining sets are completed.
                             "normalised": _f(normalised), "grade": bd["grade"] if final else _grade(data, p, sub_id, value), "subject_position": bd["subject_position"] if final else None,
                             "weighted": bd["weighted"], "method": bd["scheme"]["method"], "missing": sum(c["missing_marks"] for c in bd["components"])}
            finals.append(_f(value))
        rows.append({"pupil": str(p.id), "admission_number": p.admission_number, "name": p.full_name, "class_name": level, "stream": stream_name, "cells": cells,
                     "average": _mean(finals), "total": round(sum(v for v in finals if v is not None), 2) if any(v is not None for v in finals) else None})
    _rank(rows)
    names = sorted(subjects)
    table["subjects"] = names
    table["pending"] = _pending_term(per_pupil, scope_ids)
    extras = _extras(pupils, term, table["fields"]) if table["scope"] == "pupil" else {}
    table["extras"] = extras
    if table["scope"] == "pupil":
        r = rows[0]
        table["rows"] = [{"subject": n, **r["cells"][n]} for n in names if n in r["cells"]]
        table["summary"] = {"average": r["average"], "class_position": None, "subjects": len(table["rows"])}
    else:
        table["rows"] = rows
        table["summary"] = {"pupils": len(rows), "average": _mean([r["average"] for r in rows]), "means": {n: _mean([r["cells"][n]["value"] for r in rows if n in r["cells"]]) for n in names}}
    if table["scope"] == "pupil":
        table["summary"]["class_position"] = _class_position(data, term, pupils[0])


def _pending_term(per_pupil, scope_ids) -> list:
    counts: dict = {}
    for subs in per_pupil.values():
        for s, bd in subs.values():
            if bd is None:
                continue
            for c in bd["components"]:
                if c["included"] and c["set_type"] in scope_ids and c["state"] != "complete":
                    counts.setdefault((c["name"], c["state"]), set()).add(s.name)
    return [{"name": n, "state": st, "label": bk.STATE_LABEL[st], "subjects": sorted(subs)} for (n, st), subs in sorted(counts.items())]


def _extras(pupils, term, fields) -> dict:
    p = pupils[0]
    remark = TermRemark.objects.filter(pupil=p, term=term).first()
    out = {}
    if fields.get("attendance"):
        out["attendance"] = _f(_term_attendance_percent(p, term))
    if fields.get("conduct") and remark:
        out["conduct"] = remark.conduct
    if fields.get("class_comment") and remark:
        out["class_comment"] = remark.class_teacher_comment
    if fields.get("head_comment") and remark:
        out["head_comment"] = remark.head_teacher_comment
    if fields.get("promotion"):
        from apps.assessments.models import PromotionDecision

        d = PromotionDecision.objects.filter(pupil=p, academic_year=term.academic_year).first()
        if d:
            out["promotion"] = d.get_decision_display() if hasattr(d, "get_decision_display") else d.decision
    return out


def _class_position(data, term, pupil):
    from apps.assessments.models import TermResult

    level = data.placement.get(pupil.id, (None, None))[0]
    mates = _roster(term, None, ClassLevel.objects.filter(id=level).first()) if level else []
    if not mates:
        return None
    rows = TermResult.objects.filter(term=term, pupil__in=mates, final_score__isnull=False)
    by: dict = {}
    for r in rows:
        by.setdefault(r.pupil_id, []).append(float(r.final_score))
    avg = {p.id: (round(mean(by[p.id]), 1) if p.id in by else None) for p in mates}
    return _dense_positions(avg).get(pupil.id)


def _rank(rows):
    pos = _dense_positions({r["pupil"]: r["average"] for r in rows})
    for r in rows:
        r["position"] = pos[r["pupil"]]


def _sections(table):
    """Consolidated report: keep each stream together, with the stream's own average, and the position across the whole class."""
    if table["scope"] != "consolidated" or table["view"] == "x":
        return
    rows = table["rows"]
    value = (lambda r, n: (r["cells"].get(n) or {}).get("percentage")) if table["view"] == "set" else (lambda r, n: (r["cells"].get(n) or {}).get("value"))
    order = sorted({r["stream"] for r in rows}, key=lambda s: (s == "", s))
    table["rows"] = sorted(rows, key=lambda r: (order.index(r["stream"]), r["position"] is None, r["position"] or 0, r["name"]))
    table["sections"] = [{"stream": s or "No stream", "pupils": sum(1 for r in rows if r["stream"] == s),
                          "average": _mean([r["average"] for r in rows if r["stream"] == s]),
                          "means": {n: _mean([value(r, n) for r in rows if r["stream"] == s]) for n in table["subjects"]}} for s in order]
