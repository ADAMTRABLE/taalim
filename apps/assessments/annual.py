"""Year-end results: combine the terms, rank the class, suggest promotion, record the decision."""
from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.assessments.models import AnnualResult, PromotionDecision, ResultPolicy, TermResult
from apps.assessments.services import _resolve_grade
from apps.core.audit import log_change
from apps.pupils.models import Enrollment

Q2 = Decimal("0.01")


def get_policy(school_id) -> ResultPolicy:
    policy, _ = ResultPolicy.objects.get_or_create(school_id=school_id)
    return policy


def update_policy(*, policy: ResultPolicy, actor, data: dict) -> ResultPolicy:
    method = data.get("annual_method", policy.annual_method)
    weights = data.get("term_weights", policy.term_weights) or {}
    if method == ResultPolicy.AnnualMethod.WEIGHTED:
        try:
            clean = {str(int(k)): Decimal(str(v)) for k, v in weights.items()}
        except (ValueError, ArithmeticError):
            raise ValidationError("Term weights must be numbers, one per term.")
        if not clean or any(v < 0 for v in clean.values()):
            raise ValidationError("Give a weight for each term.")
        if sum(clean.values()) != 100:
            raise ValidationError(f"The term weights add up to {sum(clean.values()):g}%. They must add up to exactly 100%.")
        data = {**data, "term_weights": {k: float(v) for k, v in clean.items()}}
    for field in ("promotion_min_average", "promotion_subject_min"):
        if field in data and not (0 <= Decimal(str(data[field])) <= 100):
            raise ValidationError("Promotion marks must be between 0 and 100.")
    before = {"annual_method": policy.annual_method, "term_weights": policy.term_weights}
    required = data.pop("promotion_required_subjects", None)
    for k, v in data.items():
        setattr(policy, k, v)
    policy.save()
    if required is not None:
        policy.promotion_required_subjects.set(required)
    log_change(actor=actor, action="update", table_name="result_policy", record_id=str(policy.id), previous_value=before,
               new_value={"annual_method": policy.annual_method, "term_weights": policy.term_weights}, school_id=policy.school_id)
    return policy


def _level_enrollments(year: AcademicYear, level: ClassLevel):
    return Enrollment.objects.filter(academic_year=year).filter(Q(class_level=level) | Q(stream__class_level=level)).select_related("pupil")


def _combine(method: str, scores: dict[str, Decimal], weights: dict[str, float]):
    """-> (final, average on a 0-100 scale)"""
    vals = list(scores.values())
    avg = (sum(vals) / len(vals)).quantize(Q2)
    if method == ResultPolicy.AnnualMethod.TOTAL:
        return sum(vals).quantize(Q2), avg
    if method == ResultPolicy.AnnualMethod.WEIGHTED:
        present = {k: Decimal(str(weights.get(k, 0))) for k in scores}
        wsum = sum(present.values())
        if wsum <= 0:
            return avg, avg
        w = (sum(scores[k] * present[k] for k in scores) / wsum).quantize(Q2)
        return w, w
    return avg, avg


@transaction.atomic
def compute_annual_results(*, academic_year: AcademicYear, class_level: ClassLevel, actor) -> int:
    policy = get_policy(academic_year.school_id)
    if policy.annual_method == ResultPolicy.AnnualMethod.NONE:
        raise ValidationError("Annual results are turned off for your school. Choose a method in the policy first.")
    terms = list(Term.objects.filter(academic_year=academic_year).order_by("sequence"))
    if not terms:
        raise ValidationError("This academic year has no terms.")
    seq_by_term = {t.id: str(t.sequence) for t in terms}
    decided = set(PromotionDecision.objects.filter(academic_year=academic_year).values_list("pupil_id", flat=True))
    pupils = {e.pupil_id: e.pupil for e in _level_enrollments(academic_year, class_level)}
    rows = TermResult.objects.filter(pupil_id__in=pupils, term__in=terms, final_score__isnull=False)
    per: dict[tuple, dict[str, Decimal]] = {}
    for r in rows:
        per.setdefault((r.pupil_id, r.subject_id), {})[seq_by_term[r.term_id]] = r.final_score
    count = 0
    for (pupil_id, subject_id), scores in per.items():
        if pupil_id in decided:
            continue  # promotion already decided: the year's results are history
        final, avg = _combine(policy.annual_method, scores, policy.term_weights)
        scale, label, points = _resolve_grade(school_id=academic_year.school_id, final_score=avg, subject_id=subject_id,
                                              class_level_id=class_level.id, on_date=terms[-1].start_date)
        AnnualResult.objects.update_or_create(
            pupil_id=pupil_id, academic_year=academic_year, subject_id=subject_id,
            defaults={"school_id": academic_year.school_id, "term_scores": {k: float(v) for k, v in scores.items()}, "terms_counted": len(scores),
                      "method": policy.annual_method, "final_score": final, "average_score": avg, "grade_label": label, "points": points, "grading_scale": scale},
        )
        count += 1
    log_change(actor=actor, action="update", table_name="annual_result", record_id=str(class_level.id),
               new_value={"year": str(academic_year.id), "rows": count, "method": policy.annual_method}, school_id=academic_year.school_id)
    return count


def overview(*, academic_year: AcademicYear, class_level: ClassLevel) -> dict:
    policy = get_policy(academic_year.school_id)
    n_terms = Term.objects.filter(academic_year=academic_year).count()
    required = set(policy.promotion_required_subjects.values_list("id", flat=True))
    enrollments = list(_level_enrollments(academic_year, class_level))
    pupils = {e.pupil_id: e.pupil for e in enrollments}
    results = AnnualResult.objects.filter(academic_year=academic_year, pupil_id__in=pupils).select_related("subject")
    decisions = {d.pupil_id: d for d in PromotionDecision.objects.filter(academic_year=academic_year, pupil_id__in=pupils)}
    by_pupil: dict = {}
    for r in results:
        by_pupil.setdefault(r.pupil_id, []).append(r)
    out = []
    for pid, pupil in pupils.items():
        subs = by_pupil.get(pid, [])
        overall = (sum(s.average_score for s in subs) / len(subs)).quantize(Q2) if subs else None
        reasons = []
        if overall is None:
            suggestion = "no_results"
            reasons.append("No annual result has been calculated for this pupil.")
        else:
            suggestion = "promote"
            if overall < policy.promotion_min_average:
                suggestion = "review"; reasons.append(f"Overall average {overall} is below the required {policy.promotion_min_average:g}.")
            have = {s.subject_id: s for s in subs}
            for sid in required:
                s = have.get(sid)
                name = (s.subject.name if s else Subject.objects.get(pk=sid).name)
                if not s:
                    suggestion = "review"; reasons.append(f"No result in required subject {name}.")
                elif s.average_score < policy.promotion_subject_min:
                    suggestion = "review"; reasons.append(f"{name} is {s.average_score}, below the required {policy.promotion_subject_min:g}.")
            if any(s.terms_counted < n_terms for s in subs):
                reasons.append("Some subjects are missing results for one or more terms.")
        d = decisions.get(pid)
        out.append({
            "pupil": str(pid), "name": pupil.full_name, "admission_number": pupil.admission_number,
            "subjects": [{"subject": s.subject.name, "terms": s.terms_counted, "term_scores": s.term_scores, "final_score": float(s.final_score), "average": float(s.average_score), "grade": s.grade_label}
                         for s in sorted(subs, key=lambda x: x.subject.name)],
            "overall_average": float(overall) if overall is not None else None, "position": None,
            "suggestion": suggestion, "reasons": reasons,
            "decision": d.decision if d else None, "decision_reason": d.reason if d else "",
        })
    ranked = sorted({r["overall_average"] for r in out if r["overall_average"] is not None}, reverse=True)
    for r in out:
        if r["overall_average"] is not None:
            r["position"] = ranked.index(r["overall_average"]) + 1
    out.sort(key=lambda r: (r["position"] is None, r["position"] or 0, r["name"]))
    return {"method": policy.annual_method, "terms_in_year": n_terms, "pupils": out}


@transaction.atomic
def record_decision(*, pupil, academic_year: AcademicYear, decision: str, reason: str, actor) -> PromotionDecision:
    if decision not in PromotionDecision.Decision.values:
        raise ValidationError("Unknown decision.")
    if decision != PromotionDecision.Decision.PROMOTE and not (reason or "").strip():
        raise ValidationError("Give a reason when a pupil is not simply promoted.")
    if not AnnualResult.objects.filter(pupil=pupil, academic_year=academic_year).exists():
        raise ValidationError("Calculate the annual results before deciding promotion.")
    obj, created = PromotionDecision.objects.update_or_create(
        pupil=pupil, academic_year=academic_year,
        defaults={"school_id": academic_year.school_id, "decision": decision, "reason": (reason or "").strip()[:300], "decided_by": actor},
    )
    log_change(actor=actor, action="create" if created else "update", table_name="promotion_decision", record_id=str(obj.id),
               new_value={"decision": decision, "reason": obj.reason}, school_id=academic_year.school_id)
    return obj
