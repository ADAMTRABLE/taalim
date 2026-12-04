"""Re-mark requests: the only way a mark changes after its term has been closed."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.assessments.models import Assessment, AssessmentScore, RemarkRequest, TermResult
from apps.assessments.services import assert_can_enter, enter_scores, is_academic_admin, reopen_term_result
from apps.core.audit import log_change
from apps.pupils.models import Pupil


@transaction.atomic
def request_remark(*, actor, assessment: Assessment, pupil: Pupil, new_score, reason: str) -> RemarkRequest:
    if assessment.term.status != "closed":
        raise ValidationError("This term is still open, so change the mark directly instead of asking for a re-mark.")
    assert_can_enter(actor=actor, assessment=assessment, pupil=pupil, reason=reason)  # the subject teacher, or on their behalf with a reason
    if not (reason or "").strip():
        raise ValidationError("Say why the mark should change.")
    try:
        new = Decimal(str(new_score))
    except (InvalidOperation, TypeError):
        raise ValidationError("Enter the corrected mark as a number.")
    if new < 0 or new > assessment.max_score:
        raise ValidationError(f"The mark must be between 0 and {assessment.max_score}.")
    if RemarkRequest.objects.filter(assessment=assessment, pupil=pupil, status="requested").exists():
        raise ValidationError("There is already an open request for this pupil and assessment.")
    old = AssessmentScore.objects.filter(assessment=assessment, pupil=pupil).first()
    if old and old.score == new:
        raise ValidationError("That is already the recorded mark.")
    req = RemarkRequest.objects.create(
        school_id=assessment.school_id, assessment=assessment, pupil=pupil, old_score=old.score if old else None,
        new_score=new, reason=reason.strip(), requested_by=actor, created_by=actor,
    )
    log_change(actor=actor, action="create", table_name="remark_request", record_id=req.id, previous_value=None,
               new_value={"old": str(req.old_score), "new": str(new), "reason": req.reason[:300]}, school_id=str(assessment.school_id))
    from apps.approvals import services as approvals

    if not approvals.open_for_record(actor=actor, key="assessments.remark_request", record_id=req.id,
                                     summary=f"Re-mark {pupil.full_name}: {req.old_score if req.old_score is not None else '-'} to {new} ({assessment.name})"):
        req = decide(actor=actor, req=req, approve=True, note="Approval is switched off for this school.", via_engine=True)
    return req


@transaction.atomic
def decide(*, actor, req: RemarkRequest, approve: bool, note: str = "", via_engine: bool = False) -> RemarkRequest:
    if req.status != "requested":
        raise ValidationError("This request has already been decided.")
    if not via_engine:
        from apps.approvals import services as approvals

        if approvals.route_decision(actor=actor, key="assessments.remark_request", record_id=req.id, approve=approve, note=note):
            req.refresh_from_db()
            return req
        if not is_academic_admin(actor):
            raise PermissionDenied("Only the head teacher, director of studies or school administrator can decide a re-mark request.")
    if req.requested_by_id == actor.id and not via_engine and actor.role != "school_admin":
        raise ValidationError("You cannot approve your own request; ask another approver.")
    if not approve and not (note or "").strip():
        raise ValidationError("Say why the request is declined.")
    req.status = "approved" if approve else "rejected"
    req.decided_by, req.decided_at, req.decision_note = actor, timezone.now(), (note or "").strip()
    req.save(update_fields=["status", "decided_by", "decided_at", "decision_note", "updated_at"])
    if approve:
        locked = TermResult.objects.filter(pupil=req.pupil, subject=req.assessment.subject, term=req.assessment.term, is_locked=True).first()
        if locked:
            reopen_term_result(term_result=locked, actor=actor)
        enter_scores(assessment=req.assessment, pupil=req.pupil, score=req.new_score, actor=actor,
                     reason=f"Re-mark approved: {req.reason}"[:300], via_remark=True)
    log_change(actor=actor, action="update", table_name="remark_request", record_id=req.id,
               previous_value={"status": "requested"}, new_value={"status": req.status, "note": req.decision_note[:300]},
               school_id=str(req.school_id))
    return req


def row(r: RemarkRequest) -> dict:
    return {
        "id": str(r.id), "assessment": str(r.assessment_id), "assessment_name": getattr(r.assessment, "name", ""),
        "subject": r.assessment.subject.name, "term": r.assessment.term.name,
        "pupil": str(r.pupil_id), "pupil_name": f"{r.pupil.first_name} {r.pupil.last_name}",
        "old_score": str(r.old_score) if r.old_score is not None else None, "new_score": str(r.new_score),
        "reason": r.reason, "status": r.status, "requested_by": r.requested_by.username_or_phone,
        "decided_by": r.decided_by.username_or_phone if r.decided_by_id else "", "decision_note": r.decision_note,
        "created_at": r.created_at,
    }
