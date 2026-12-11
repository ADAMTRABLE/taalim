"""
Result schemes: how the school turns exam sets into a term result.

Three layers, each computed from the one below:
  marks (AssessmentScore)  ->  set result (one subject, one exam set, 0-100)  ->  term result (the scheme)
Without a scheme the old per-assessment weights still apply, so schools that have not set one up are unchanged.
"""
from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.assessments.models import Assessment, AssessmentScore, ExamSetType, ExamSession, ResultScheme, ResultSchemeComponent, SetResult

HUNDRED = Decimal("100")


# ---------- which scheme applies ----------

def resolve_scheme(*, school_id, class_level_id=None, on_date=None) -> ResultScheme | None:
    """The class level's own scheme if it has one in force, else the school-wide default, else None (old behaviour)."""
    base = ResultScheme.objects.filter(school_id=school_id, is_active=True).prefetch_related("components__set_type")
    if on_date is not None:
        base = base.filter(Q(effective_from__isnull=True) | Q(effective_from__lte=on_date))
    ordering = ("-effective_from", "-created_at")  # nulls sort first ascending, so the newest dated scheme wins
    for qs in ((base.filter(class_level_id=class_level_id) if class_level_id else None), base.filter(class_level__isnull=True)):
        if qs is None:
            continue
        found = sorted(qs, key=lambda s: (s.effective_from is not None, s.effective_from or 0, s.created_at), reverse=True)
        if found:
            return found[0]
    return None


# ---------- set results (marks -> 0-100 per exam set) ----------

def set_score_for(*, pupil, assessments: list[Assessment], scores: dict) -> tuple[Decimal | None, int]:
    """
    One pupil's score for one subject in one exam set, as a percentage, plus how many marks are missing.
    Paper weights inside a set are relative (they need not add to 100). Absent counts as 0, excused papers
    are left out and the rest scaled up, a paper with no mark yet counts as 0 and is flagged missing.
    """
    if not assessments:
        return None, 0
    total_w = sum(Decimal(a.weight_percent) for a in assessments)
    if total_w <= 0:
        return None, 0
    earned = Decimal("0")
    excused_w = Decimal("0")
    missing = 0
    for a in assessments:
        sc = scores.get(a.id)
        if sc is None:
            missing += 1
            continue
        if sc.status == AssessmentScore.Status.EXCUSED:
            excused_w += Decimal(a.weight_percent)
            continue
        mark = sc.score if sc.status == AssessmentScore.Status.PRESENT else Decimal("0")
        earned += (mark / a.max_score) * Decimal(a.weight_percent)
    live_w = total_w - excused_w
    if live_w <= 0:
        return None, missing
    return (earned / live_w * HUNDRED).quantize(Decimal("0.01")), missing


def combine(scheme: ResultScheme, by_type: dict, only=None) -> Decimal | None:
    """
    Turn {set type id: score or None} into the term score, by the scheme's method. None if nothing was sat.
    `only` (a set of exam set ids) narrows the scheme to those sets, for an interim report that shows just some of them;
    the same arithmetic and the same missing-set rule apply to what is left.
    """
    comps = [c for c in scheme.components.all() if c.included and (only is None or c.set_type_id in only)]
    if not comps:
        return None
    present = [(c, by_type.get(c.set_type_id)) for c in comps]
    sat = [(c, s) for c, s in present if s is not None]
    if not sat:
        return None
    if scheme.method == ResultScheme.Method.AVERAGE:
        pool = [s for _, s in sat] + ([Decimal("0")] * (len(present) - len(sat)) if scheme.missing_rule == ResultScheme.MissingRule.ZERO else [])
        return (sum(pool) / len(pool)).quantize(Decimal("0.01"))
    if scheme.method == ResultScheme.Method.BEST_N:
        n = max(1, scheme.best_n or 1)
        best = sorted((s for _, s in sat), reverse=True)[:n]
        divisor = n if scheme.missing_rule == ResultScheme.MissingRule.ZERO else len(best)
        return (sum(best) / divisor).quantize(Decimal("0.01"))
    # weighted
    if scheme.missing_rule == ResultScheme.MissingRule.ZERO:
        total_w = sum(Decimal(c.weight_percent) for c, _ in present)
        got = sum(Decimal(c.weight_percent) * s for c, s in sat)
    else:
        total_w = sum(Decimal(c.weight_percent) for c, _ in sat)
        got = sum(Decimal(c.weight_percent) * s for c, s in sat)
    if total_w <= 0:
        return None
    return (got / total_w).quantize(Decimal("0.01"))


def compute_for_pupil(*, scheme: ResultScheme, pupil, subject_id, term, expected: list[Assessment]) -> dict:
    """
    Builds and stores the pupil's SetResults for this subject and term, then combines them.
    Returns {"final": Decimal|None, "missing": int, "set_scores": {set name: score}}.
    """
    comp_types = {c.set_type_id: c for c in scheme.components.all() if c.included}
    sessions = list(ExamSession.objects.filter(term=term, set_type_id__in=comp_types.keys()).select_related("set_type"))
    by_session: dict = {s.id: [] for s in sessions}
    for a in expected:
        if a.session_id in by_session:
            by_session[a.session_id].append(a)
    scores = {sc.assessment_id: sc for sc in AssessmentScore.objects.filter(pupil=pupil, assessment__in=expected)}

    per_type: dict = {}
    names: dict = {}
    missing_total = 0
    for session in sessions:
        score, missing = set_score_for(pupil=pupil, assessments=by_session[session.id], scores=scores)
        missing_total += missing
        SetResult.objects.update_or_create(
            pupil=pupil, subject_id=subject_id, session=session,
            defaults={"term": term, "score": score, "missing_marks": missing, "school_id": pupil.school_id},
        )
        if score is not None:
            per_type.setdefault(session.set_type_id, []).append(score)
            names[session.set_type_id] = session.set_type.name
    by_type = {tid: (sum(v) / len(v)).quantize(Decimal("0.01")) for tid, v in per_type.items()}
    return {"final": combine(scheme, by_type), "missing": missing_total,
            "set_scores": {names[tid]: str(score) for tid, score in by_type.items()}}


# ---------- setup: exam set types and schemes ----------

def _validate_scheme(*, method, best_n, components) -> None:
    included = [c for c in components if c["included"]]
    if not included:
        raise ValidationError("Choose at least one exam set to count.")
    if method == ResultScheme.Method.WEIGHTED:
        total = sum(Decimal(str(c["weight_percent"])) for c in included)
        if any(Decimal(str(c["weight_percent"])) < 0 for c in included):
            raise ValidationError("A weight cannot be negative.")
        if total != HUNDRED:
            raise ValidationError(f"The weights add up to {total}%, not 100%.")
    if method == ResultScheme.Method.BEST_N:
        if not best_n or best_n < 1 or best_n > len(included):
            raise ValidationError(f"“Best N” must be between 1 and the number of sets counted ({len(included)}).")


@transaction.atomic
def save_scheme(*, actor, scheme: ResultScheme | None, name, class_level, effective_from, method, best_n, missing_rule, is_active, components) -> ResultScheme:
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the scheme a name.")
    if method not in ResultScheme.Method.values or missing_rule not in ResultScheme.MissingRule.values:
        raise ValidationError("Unknown method.")
    seen = set()
    clean = []
    for c in components:
        tid = str(c["set_type"])
        if tid in seen:
            raise ValidationError("Each exam set can appear only once.")
        seen.add(tid)
        if not ExamSetType.objects.filter(id=tid, is_active=True).exists():
            raise ValidationError("One of the exam sets does not exist or is switched off.")
        clean.append({"set_type": tid, "weight_percent": Decimal(str(c.get("weight_percent", 0))), "included": bool(c.get("included", True))})
    _validate_scheme(method=method, best_n=best_n, components=clean)
    school_id = actor.school_id
    clash = ResultScheme.objects.filter(school_id=school_id, class_level=class_level, effective_from=effective_from, is_active=True)
    if scheme:
        clash = clash.exclude(id=scheme.id)
    if is_active and clash.exists():
        raise ValidationError("There is already an active scheme for this class level from that date.")
    if scheme is None:
        scheme = ResultScheme.objects.create(school_id=school_id, name=name, class_level=class_level, effective_from=effective_from, method=method,
                                             best_n=best_n if method == ResultScheme.Method.BEST_N else None, missing_rule=missing_rule,
                                             is_active=is_active, created_by=actor)
    else:
        scheme.name, scheme.class_level, scheme.effective_from, scheme.method = name, class_level, effective_from, method
        scheme.best_n = best_n if method == ResultScheme.Method.BEST_N else None
        scheme.missing_rule, scheme.is_active = missing_rule, is_active
        scheme.save()
        scheme.components.all().delete()
    ResultSchemeComponent.objects.bulk_create([
        ResultSchemeComponent(school_id=school_id, scheme=scheme, set_type_id=c["set_type"], weight_percent=c["weight_percent"], included=c["included"])
        for c in clean])
    from apps.core.audit import log_change

    log_change(actor=actor, action="update", table_name="result_scheme", record_id=scheme.id, previous_value=None,
               new_value={"name": name, "method": method, "components": [{**c, "weight_percent": str(c["weight_percent"])} for c in clean]},
               school_id=str(school_id))
    return scheme
