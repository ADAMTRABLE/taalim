"""The actions wired to the approval engine. Imports are inside functions so apps load in any order."""
from django.core.exceptions import ValidationError

from apps.approvals.registry import ActionSpec, register


def _publish(payload, requester):
    from apps.academics_structure.models import ClassLevel, Stream, Term
    from apps.assessments.services import publish_report_cards

    term = Term.objects.get(id=payload["term"])
    stream = Stream.objects.get(id=payload["stream"]) if payload.get("stream") else None
    level = ClassLevel.objects.get(id=payload["class_level"]) if payload.get("class_level") else None
    from apps.assessments.models import ReportLayout

    layout = ReportLayout.objects.filter(id=payload["layout"]).first() if payload.get("layout") else None
    return publish_report_cards(term=term, actor=requester, stream=stream, class_level=level, allow_incomplete=payload.get("allow_incomplete", False), layout=layout)


def _reopen_session_precheck(payload, requester):
    from apps.assessments.models import ExamSession
    from apps.assessments.services import _REOPENS

    session = ExamSession.objects.get(id=payload["session"])
    if (session.status, payload["to"]) not in _REOPENS:
        raise ValidationError("That is not a reopening.")
    if not (payload.get("reason") or "").strip():
        raise ValidationError("Give a reason for reopening.")


def _reopen_session(payload, requester):
    from apps.assessments.models import ExamSession
    from apps.assessments.services import advance_session

    return advance_session(session=ExamSession.objects.get(id=payload["session"]), to=payload["to"], actor=requester, reason=payload.get("reason", ""))


def _reopen_term_precheck(payload, requester):
    from apps.academics_structure.models import Term

    if Term.objects.get(id=payload["term"]).status != "closed":
        raise ValidationError("This term is not closed.")
    if not (payload.get("reason") or "").strip():
        raise ValidationError("Give a reason for reopening a closed term.")


def _reopen_term(payload, requester):
    from apps.academics_structure.models import Term
    from apps.academics_structure.services import reopen_term

    return reopen_term(term=Term.objects.get(id=payload["term"]), actor=requester, reason=payload.get("reason", ""))


def _promotion_precheck(payload, requester):
    from apps.assessments.models import PromotionDecision

    if payload["decision"] not in PromotionDecision.Decision.values:
        raise ValidationError("Unknown decision.")
    if payload["decision"] != "promote" and not (payload.get("reason") or "").strip():
        raise ValidationError("Give a reason when a pupil is not simply promoted.")


def _promotion(payload, requester):
    from apps.academics_structure.models import AcademicYear
    from apps.assessments import annual
    from apps.pupils.models import Pupil

    return annual.record_decision(pupil=Pupil.objects.get(id=payload["pupil"]), academic_year=AcademicYear.objects.get(id=payload["academic_year"]),
                                  decision=payload["decision"], reason=payload.get("reason", ""), actor=requester)


register(ActionSpec(
    key="assessments.publish_report_cards", label="Publish report cards",
    description="Locks a class's results for the term and issues the report cards to parents.",
    execute=_publish, default_chain=[["director_of_studies"], ["head_teacher"]],
    summarise=lambda cards: {"report_cards": len(cards)},
))
register(ActionSpec(
    key="assessments.reopen_session", label="Reopen an exam session",
    description="Lets marks be changed again after marking was closed or the session was moderated.",
    execute=_reopen_session, precheck=_reopen_session_precheck, default_chain=[["head_teacher"]],
))
register(ActionSpec(
    key="academics.reopen_term", label="Reopen a closed term",
    description="Unfreezes a closed term so marks can change.",
    execute=_reopen_term, precheck=_reopen_term_precheck, default_chain=[["head_teacher"]],
))
register(ActionSpec(
    key="assessments.promotion_decision", label="Promotion decision",
    description="Records whether a pupil is promoted, repeats, or is promoted on trial.",
    execute=_promotion, precheck=_promotion_precheck, default_chain=[["director_of_studies"], ["head_teacher"]],
))

def _bursary(payload, actor):
    from apps.fees import bursaries
    from apps.fees.models import Bursary

    return bursaries.decide(actor=actor, bursary=Bursary.objects.get(id=payload["id"]), approve=True, note="", via_engine=True)


def _bursary_reject(payload, actor, note):
    from apps.fees import bursaries
    from apps.fees.models import Bursary

    return bursaries.decide(actor=actor, bursary=Bursary.objects.get(id=payload["id"]), approve=False, note=note, via_engine=True)


def _refund(payload, actor):
    from apps.payments import refunds
    from apps.payments.models import Refund

    return refunds.decide(actor=actor, refund=Refund.objects.get(id=payload["id"]), approve=True, note="", via_engine=True)


def _refund_reject(payload, actor, note):
    from apps.payments import refunds
    from apps.payments.models import Refund

    return refunds.decide(actor=actor, refund=Refund.objects.get(id=payload["id"]), approve=False, note=note, via_engine=True)


def _remark(payload, actor):
    from apps.assessments import remark_requests
    from apps.assessments.models import RemarkRequest

    return remark_requests.decide(actor=actor, req=RemarkRequest.objects.get(id=payload["id"]), approve=True, note="", via_engine=True)


def _remark_reject(payload, actor, note):
    from apps.assessments import remark_requests
    from apps.assessments.models import RemarkRequest

    return remark_requests.decide(actor=actor, req=RemarkRequest.objects.get(id=payload["id"]), approve=False, note=note, via_engine=True)


# These three used to carry their own hard-coded approval. They now run on the same switch and chain as everything else,
# switched ON by default with chains that match what they always did, so nothing changes until a school or the platform edits them.
register(ActionSpec(
    key="fees.bursary", label="Bursaries and discounts", description="Applies a discount to a pupil's fees once approved.",
    execute=_bursary, on_reject=_bursary_reject, kind="record", default_enabled=True, default_chain=[["school_admin", "head_teacher"]],
    self_approve_roles=("school_admin",), own_request_check_first=True,
))
register(ActionSpec(
    key="payments.refund", label="Refunds of unspent credit", description="Allows unspent credit to be paid back to a parent.",
    execute=_refund, on_reject=_refund_reject, kind="record", default_enabled=True, default_chain=[["school_admin", "head_teacher"]],
    self_approve_roles=(), self_approve_if_sole=False, own_request_check_first=True,
))
register(ActionSpec(
    key="assessments.remark_request", label="Re-marking after the term closes", description="Changes a mark of a closed term.",
    execute=_remark, on_reject=_remark_reject, kind="record", default_enabled=True,
    default_chain=[["school_admin", "head_teacher", "director_of_studies"]], self_approve_roles=("school_admin",),
))

# Kept so older clients still find the key; everything now runs on the engine. They are listed so the school sees the whole picture,
# but they do not use this engine's switch or chain yet.
BUILT_IN_FLOWS: list[dict] = []
