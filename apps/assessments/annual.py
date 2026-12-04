"""Year-end results: combine the terms, rank the class, suggest promotion, record the decision."""
from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.academics_structure.models import AcademicYear, ClassLevel, Subject, Term
from apps.assessments.models import AnnualResult, ExamSetType, PromotionDecision, ResultPolicy, SetResult, TermResult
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
    basis = data.get("promotion_basis", policy.promotion_basis)
    if basis not in ResultPolicy.PromotionBasis.values:
        raise ValidationError("Unknown promotion basis.")
    set_type = data.get("promotion_set_type", policy.promotion_set_type)
    if basis == ResultPolicy.PromotionBasis.LAST_TERM_SET and (set_type is None or not set_type.is_active):
        raise ValidationError("Choose which exam set promotion is decided on.")
    if basis != ResultPolicy.PromotionBasis.LAST_TERM_SET:
        data = {**data, "promotion_set_type": None}
    for field in ("promotion_min_average", "promotion_subject_min"):
        if field in data and not (0 <= Decimal(str(data[field])) <= 100):
            raise ValidationError("Promotion marks must be between 0 and 100.")
    before = {"annual_method": policy.annual_method, "term_weights": policy.term_weights, "promotion_basis": policy.promotion_basis}
    required = data.pop("promotion_required_subjects", None)
    for k, v in data.items():
        setattr(policy, k, v)
    policy.save()
    if required is not None:
        policy.promotion_required_subjects.set(required)
    log_change(actor=actor, action="update", table_name="result_policy", record_id=str(policy.id), previous_value=before,
               new_value={"annual_method": policy.annual_method, "term_weights": policy.term_weights, "promotion_basis": policy.promotion_basis}, school_id=policy.school_id)
    return policy


def _promotion_score(*, policy: ResultPolicy, avg, scores: dict, last_seq: str, set_scores: list) -> Decimal | None:
    """The mark promotion is judged on for one pupil in one subject, by the school's chosen basis (None = nothing to judge on)."""
    B = ResultPolicy.PromotionBasis
    if policy.promotion_basis == B.LAST_TERM:
        return scores.get(last_seq)
    if policy.promotion_basis == B.LAST_TERM_SET:
        vals = [sc for sc, in_last, set_type_id in set_scores if in_last and set_type_id == policy.promotion_set_type_id]
        return (sum(vals) / len(vals)).quantize(Q2) if vals else None
    if policy.promotion_basis == B.BEST_SET:
        vals = [sc for sc, _, _ in set_scores]
        return max(vals) if vals else None
    return avg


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
    last_term = terms[-1]
    set_by_key: dict[tuple, list] = {}
    if policy.promotion_basis in (ResultPolicy.PromotionBasis.LAST_TERM_SET, ResultPolicy.PromotionBasis.BEST_SET):
        for sr in SetResult.objects.filter(pupil_id__in=pupils, term__in=terms, score__isnull=False).select_related("session"):
            set_by_key.setdefault((sr.pupil_id, sr.subject_id), []).append((sr.score, sr.term_id == last_term.id, sr.session.set_type_id))
    count = 0
    for (pupil_id, subject_id), scores in per.items():
        if pupil_id in decided:
            continue  # promotion already decided: the year's results are history
        final, avg = _combine(policy.annual_method, scores, policy.term_weights)
        promo = _promotion_score(policy=policy, avg=avg, scores=scores, last_seq=str(last_term.sequence), set_scores=set_by_key.get((pupil_id, subject_id), []))
        scale, label, points = _resolve_grade(school_id=academic_year.school_id, final_score=avg, subject_id=subject_id,
                                              class_level_id=class_level.id, on_date=terms[-1].start_date)
        AnnualResult.objects.update_or_create(
            pupil_id=pupil_id, academic_year=academic_year, subject_id=subject_id,
            defaults={"school_id": academic_year.school_id, "term_scores": {k: float(v) for k, v in scores.items()}, "terms_counted": len(scores),
                      "method": policy.annual_method, "final_score": final, "average_score": avg, "grade_label": label, "points": points, "grading_scale": scale,
                      "promotion_score": promo},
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
    basis_label = ResultPolicy.PromotionBasis(policy.promotion_basis).label if policy.promotion_basis != ResultPolicy.PromotionBasis.ANNUAL else "the year's result"
    if policy.promotion_basis == ResultPolicy.PromotionBasis.LAST_TERM_SET and policy.promotion_set_type_id:
        basis_label = f"the {policy.promotion_set_type.name} exam in the last term"

    def judged(s):  # the mark promotion is decided on; rows made before a basis existed fall back to the year's average
        if policy.promotion_basis == ResultPolicy.PromotionBasis.ANNUAL:
            return s.promotion_score if s.promotion_score is not None else s.average_score
        return s.promotion_score

    for pid, pupil in pupils.items():
        subs = by_pupil.get(pid, [])
        judged_subs = [s for s in subs if judged(s) is not None]
        overall = (sum(judged(s) for s in judged_subs) / len(judged_subs)).quantize(Q2) if judged_subs else None
        reasons = []
        if overall is None:
            suggestion = "no_results"
            reasons.append("No annual result has been calculated for this pupil." if not subs else f"There are no marks for {basis_label} to decide promotion on.")
        else:
            suggestion = "promote"
            if overall < policy.promotion_min_average:
                suggestion = "review"; reasons.append(f"Overall average {overall} ({basis_label}) is below the required {policy.promotion_min_average:g}.")
            have = {s.subject_id: s for s in judged_subs}
            for sid in required:
                s = have.get(sid)
                name = (s.subject.name if s else Subject.objects.get(pk=sid).name)
                if not s:
                    suggestion = "review"; reasons.append(f"No result in required subject {name}.")
                elif judged(s) < policy.promotion_subject_min:
                    suggestion = "review"; reasons.append(f"{name} is {judged(s)}, below the required {policy.promotion_subject_min:g}.")
            if any(s.terms_counted < n_terms for s in subs):
                reasons.append("Some subjects are missing results for one or more terms.")
        d = decisions.get(pid)
        out.append({
            "pupil": str(pid), "name": pupil.full_name, "admission_number": pupil.admission_number,
            "subjects": [{"subject": s.subject.name, "terms": s.terms_counted, "term_scores": s.term_scores, "final_score": float(s.final_score), "average": float(s.average_score), "grade": s.grade_label,
                          "promotion_score": float(judged(s)) if judged(s) is not None else None}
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
    return {"method": policy.annual_method, "promotion_basis": policy.promotion_basis, "promotion_basis_label": basis_label, "terms_in_year": n_terms, "pupils": out}


@transaction.atomic
def record_decision(*, pupil, academic_year: AcademicYear, decision: str, reason: str, actor) -> PromotionDecision:
    if decision not in PromotionDecision.Decision.values:
        raise ValidationError("Unknown decision.")
    if decision != PromotionDecision.Decision.PROMOTE and not (reason or "").strip():
        raise ValidationError("Give a reason when a pupil is not simply promoted.")
    if pupil.status != "active":
        raise ValidationError(f"{pupil.full_name} is {pupil.get_status_display().lower()}, so no promotion decision applies.")
    if not AnnualResult.objects.filter(pupil=pupil, academic_year=academic_year).exists():
        raise ValidationError("Calculate the annual results before deciding promotion.")
    obj, created = PromotionDecision.objects.update_or_create(
        pupil=pupil, academic_year=academic_year,
        defaults={"school_id": academic_year.school_id, "decision": decision, "reason": (reason or "").strip()[:300], "decided_by": actor},
    )
    log_change(actor=actor, action="create" if created else "update", table_name="promotion_decision", record_id=str(obj.id),
               new_value={"decision": decision, "reason": obj.reason}, school_id=academic_year.school_id)
    return obj
