"""Moderation: spot marks and classes that need a second look before a session is signed off."""
from __future__ import annotations

from statistics import mean, median, pstdev

from apps.assessments.marks_import import roster
from apps.assessments.models import Assessment, AssessmentScore, ExamSession, ScoreHistory

OUTLIER_Z = 2.5
USUAL_GAP_POINTS = 20  # a class average this far from the subject's usual average is flagged


def assessment_report(assessment: Assessment) -> dict:
    pupils = roster(assessment)
    scores = {s.pupil_id: s for s in AssessmentScore.objects.filter(assessment=assessment)}
    names = {p.id: p for p in pupils}
    pct = lambda s: float(s.score) / assessment.max_score * 100
    entered = [(pid, s) for pid, s in scores.items() if s.status == "present" and pid in names]
    values = [pct(s) for _, s in entered]
    absent = sum(1 for s in scores.values() if s.status == "absent")
    excused = sum(1 for s in scores.values() if s.status == "excused")
    missing = [p for p in pupils if p.id not in scores]

    flags: list[str] = []
    if pupils and not scores:
        flags.append("No marks have been entered.")
    if values and all(v == 0 for v in values):
        flags.append("Every mark is zero.")
    if missing and scores:
        flags.append(f"{len(missing)} pupil{'s' if len(missing) != 1 else ''} have no mark yet.")
    outliers = []
    if len(values) >= 8 and pstdev(values) > 0:
        m, sd = mean(values), pstdev(values)
        for pid, s in entered:
            z = (pct(s) - m) / sd
            if abs(z) >= OUTLIER_Z:
                outliers.append({"pupil": names[pid].full_name, "admission_number": names[pid].admission_number, "score": float(s.score), "percent": round(pct(s), 1),
                                 "note": "far above the class" if z > 0 else "far below the class"})
        if outliers:
            flags.append(f"{len(outliers)} mark{'s' if len(outliers) != 1 else ''} stand far from the rest of the class.")
    usual = _usual_average(assessment)
    avg = mean(values) if values else None
    if avg is not None and usual is not None and abs(avg - usual) >= USUAL_GAP_POINTS:
        flags.append(f"The class average ({avg:.0f}%) is {abs(avg - usual):.0f} points {'above' if avg > usual else 'below'} the usual average for this subject ({usual:.0f}%).")
    changes = ScoreHistory.objects.filter(assessment=assessment).exclude(reason="").count()
    if changes:
        flags.append(f"{changes} mark change{'s' if changes != 1 else ''} made with a reason after entry.")
    return {
        "assessment": str(assessment.id), "name": assessment.name, "subject": assessment.subject.name,
        "pupils": len(pupils), "entered": len(entered), "absent": absent, "excused": excused, "missing": len(missing),
        "mean_percent": round(avg, 1) if avg is not None else None,
        "median_percent": round(median(values), 1) if values else None,
        "lowest_percent": round(min(values), 1) if values else None, "highest_percent": round(max(values), 1) if values else None,
        "outliers": outliers, "flags": flags,
    }


def _usual_average(assessment: Assessment):
    """Average percentage of the same subject's other assessments for the same class level, across the school's history."""
    level_id = assessment.class_level_id or (assessment.stream.class_level_id if assessment.stream_id else None)
    others = Assessment.objects.filter(subject_id=assessment.subject_id).exclude(pk=assessment.pk)
    others = [a for a in others if (a.class_level_id or (a.stream.class_level_id if a.stream_id else None)) == level_id]
    vals = [float(s.score) / a.max_score * 100 for a in others for s in a.scores.filter(status="present")]
    return mean(vals) if len(vals) >= 10 else None


def session_report(session: ExamSession) -> dict:
    items = [assessment_report(a) for a in session.assessments.select_related("subject", "stream").order_by("subject__name", "name")]
    return {"session": str(session.id), "name": session.name, "status": session.status, "assessments": items,
            "flagged": sum(1 for i in items if i["flags"])}
