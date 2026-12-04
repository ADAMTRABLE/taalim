"""Submitting, deciding and configuring approvals. Multi-step and audit-sensitive, so it lives here, not in views."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import UserAccount
from apps.approvals import registry
from apps.approvals.models import ApprovalDecision, ApprovalPolicy, ApprovalRequest, SchoolApprovalSwitch
from apps.core.audit import log_change, log_platform_change
from apps.core.models import PlatformRole

R = UserAccount.Role
CHAIN_ROLES = [r.value for r in (R.SCHOOL_ADMIN, R.HEAD_TEACHER, R.DEPUTY_HEAD_TEACHER, R.DIRECTOR_OF_STUDIES, R.BURSAR, R.REGISTRAR,
                                 R.CLASS_TEACHER, R.TEACHER, R.LIBRARIAN, R.STORE_OFFICER)]
MAX_STEPS = 4


@dataclass
class Outcome:
    executed: bool
    request: ApprovalRequest | None = None
    result: Any = None

    def payload(self) -> dict:
        r = self.request
        return {"approval_request": str(r.id) if r else None, "status": r.status if r else "executed",
                "message": "Sent for approval." if r and r.status == "pending" else "Done."}


# ---------- switch (platform) and chain (school) ----------

def is_enabled(school_id, key: str) -> bool:
    row = SchoolApprovalSwitch.objects.filter(school_id=school_id, action_key=key).first()
    return registry.get(key).default_enabled if row is None else row.enabled


def effective_chain(key: str) -> list[dict]:
    """The school's chain for this action (current school context), or the platform default."""
    policy = ApprovalPolicy.objects.filter(action_key=key).first()
    if policy and policy.chain:
        return policy.chain
    return [{"roles": roles} for roles in registry.get(key).default_chain]


def _tokens(user: UserAccount) -> set[str]:
    return {user.role} | ({f"custom:{user.platform_role_id}"} if user.platform_role_id else set())


def _eligible(user: UserAccount, step: dict) -> bool:
    return bool(_tokens(user) & set(step["roles"]))


def _others_eligible(school_id, step: dict, excluding_id) -> bool:
    builtin = [t for t in step["roles"] if not t.startswith("custom:")]
    custom = [t.split(":", 1)[1] for t in step["roles"] if t.startswith("custom:")]
    q = Q(role__in=builtin) | (Q(platform_role_id__in=custom) if custom else Q(pk__in=[]))
    return UserAccount.objects.filter(school_id=school_id, is_active=True).filter(q).exclude(id=excluding_id).exists()


def _validate_chain(chain) -> list[dict]:
    if not isinstance(chain, list) or not chain:
        raise ValidationError("Add at least one approval step.")
    if len(chain) > MAX_STEPS:
        raise ValidationError(f"A chain can have at most {MAX_STEPS} steps.")
    clean = []
    for step in chain:
        roles = step.get("roles") if isinstance(step, dict) else step
        roles = list(dict.fromkeys(roles or []))
        if not roles:
            raise ValidationError("Each step needs at least one approver role.")
        for t in roles:
            if t.startswith("custom:"):
                if not PlatformRole.objects.filter(id=t.split(":", 1)[1], is_active=True).exists():
                    raise ValidationError("One of the roles in the chain no longer exists.")
            elif t not in CHAIN_ROLES:
                raise ValidationError(f"“{t}” cannot approve requests.")
        clean.append({"roles": roles})
    return clean


@transaction.atomic
def set_policy(*, actor: UserAccount, key: str, chain) -> ApprovalPolicy:
    registry.get(key)
    clean = _validate_chain(chain)
    policy = ApprovalPolicy.objects.filter(action_key=key).first()
    before = policy.chain if policy else effective_chain(key)
    if policy is None:
        policy = ApprovalPolicy.objects.create(school_id=actor.school_id, action_key=key, chain=clean, created_by=actor)
    else:
        policy.chain = clean
        policy.save(update_fields=["chain", "updated_at"])
    log_change(actor=actor, action="update", table_name="approval_policy", record_id=policy.id,
               previous_value={"action": key, "chain": before}, new_value={"action": key, "chain": clean}, school_id=str(actor.school_id))
    return policy


@transaction.atomic
def set_switch(*, actor: UserAccount, school_id, key: str, enabled: bool, reason: str) -> SchoolApprovalSwitch:
    """Platform administrator only (the view enforces it): switch approval on or off for one school's action."""
    registry.get(key)
    if not (reason or "").strip():
        raise ValidationError("Say why: the school's request or ticket reference.")
    row = SchoolApprovalSwitch.objects.filter(school_id=school_id, action_key=key).first()
    before = {"enabled": row.enabled if row else registry.get(key).default_enabled}
    if row is None:
        row = SchoolApprovalSwitch.objects.create(school_id=school_id, action_key=key, enabled=enabled, reason=reason.strip()[:300], changed_by=actor)
    else:
        row.enabled, row.reason, row.changed_by = enabled, reason.strip()[:300], actor
        row.save()
    log_platform_change(actor=actor, action="update", subject="approval_switch", record_id=key, previous_value=before,
                        new_value={"action": key, "enabled": enabled}, school_id=str(school_id), note=reason)
    return row


def catalogue(school_id) -> dict:
    items = []
    for spec in registry.REGISTRY.values():
        policy = ApprovalPolicy.objects.filter(action_key=spec.key).first()
        items.append({"key": spec.key, "label": spec.label, "description": spec.description,
                      "enabled": is_enabled(school_id, spec.key), "chain": effective_chain(spec.key),
                      "custom_chain": bool(policy and policy.chain)})
    from apps.approvals.actions import BUILT_IN_FLOWS

    return {"actions": items, "built_in": BUILT_IN_FLOWS,
            "roles": [{"value": v, "label": UserAccount.Role(v).label} for v in CHAIN_ROLES],
            "platform_roles": [{"value": f"custom:{r.id}", "label": r.name} for r in PlatformRole.objects.filter(is_active=True)]}


def switches_for_school(school_id) -> list[dict]:
    rows = {s.action_key: s for s in SchoolApprovalSwitch.objects.filter(school_id=school_id)}
    return [{"key": spec.key, "label": spec.label, "enabled": rows[spec.key].enabled if spec.key in rows else spec.default_enabled,
             "explicit": spec.key in rows, "reason": rows[spec.key].reason if spec.key in rows else ""}
            for spec in registry.REGISTRY.values()]


# ---------- requests ----------

def _execute(req: ApprovalRequest, spec: registry.ActionSpec, approver: UserAccount | None = None) -> Any:
    """Run the action. A failure rolls back what the action half-did and is kept on the request, not lost."""
    try:
        with transaction.atomic():
            result = spec.execute(req.payload, approver if spec.kind == "record" and approver is not None else req.requested_by)
    except (ValidationError, PermissionDenied) as exc:
        if spec.kind == "record":
            raise  # the approver sees why at once and nothing is saved: the request stays waiting, and can be rejected with a note
        req.status, req.error = ApprovalRequest.Status.FAILED, " ".join(getattr(exc, "messages", None) or [str(exc)])
        req.finished_at = timezone.now()
        req.save(update_fields=["status", "error", "finished_at", "updated_at"])
        log_change(actor=req.requested_by, action="update", table_name="approval_request", record_id=req.id,
                   previous_value={"status": "pending"}, new_value={"status": "failed", "error": req.error[:300]}, school_id=str(req.school_id))
        return None
    req.status, req.result, req.finished_at = ApprovalRequest.Status.EXECUTED, spec.summarise(result), timezone.now()
    req.save(update_fields=["status", "result", "finished_at", "updated_at"])
    log_change(actor=req.requested_by, action="update", table_name="approval_request", record_id=req.id,
               previous_value={"status": "pending"}, new_value={"status": "executed"}, school_id=str(req.school_id))
    return result


@transaction.atomic
def submit(*, actor: UserAccount, key: str, payload: dict, summary: str) -> Outcome:
    """Run the action now if approval is off for this school; otherwise open a request and walk the chain."""
    spec = registry.get(key)
    if spec.precheck:
        spec.precheck(payload, actor)
    if not is_enabled(actor.school_id, key):
        result = spec.execute(payload, actor)
        log_change(actor=actor, action="create", table_name="approval_bypassed", record_id=uuid.uuid4(),
                   previous_value=None, new_value={"action": key, "summary": summary[:300], "approval": "switched off for this school"},
                   school_id=str(actor.school_id))
        return Outcome(executed=True, result=result)

    chain = effective_chain(key)
    req = ApprovalRequest.objects.create(school_id=actor.school_id, action_key=key, summary=summary[:300], payload=payload,
                                         chain=chain, requested_by=actor, created_by=actor)
    log_change(actor=actor, action="create", table_name="approval_request", record_id=req.id, previous_value=None,
               new_value={"action": key, "summary": summary[:300]}, school_id=str(actor.school_id))
    # A step nobody else can approve (a one-person role) is cleared by the requester, and recorded as such.
    while req.current_step < len(chain):
        step = chain[req.current_step]
        if _eligible(actor, step) and not _others_eligible(actor.school_id, step, actor.id):
            ApprovalDecision.objects.create(school_id=actor.school_id, request=req, step=req.current_step, decision="approve",
                                            decided_by=actor, note="Nobody else holds this role.", self_approved=True)
            req.current_step += 1
        else:
            break
    if req.current_step >= len(chain):
        req.save(update_fields=["current_step", "updated_at"])
        result = _execute(req, spec)
        return Outcome(executed=req.status == ApprovalRequest.Status.EXECUTED, request=req, result=result)
    req.save(update_fields=["current_step", "updated_at"])
    return Outcome(executed=False, request=req)


@transaction.atomic
def decide(*, actor: UserAccount, req: ApprovalRequest, approve: bool, note: str = "") -> ApprovalRequest:
    if req.status != ApprovalRequest.Status.PENDING:
        raise ValidationError("This request has already been decided.")
    step = req.chain[req.current_step]
    spec = registry.get(req.action_key)
    is_requester = req.requested_by_id == actor.id
    self_approved = False

    def own_request_rule() -> bool:
        if actor.role in spec.self_approve_roles or (spec.self_approve_if_sole and not _others_eligible(req.school_id, step, actor.id)):
            return True
        raise ValidationError("You cannot approve your own request; another approver will.")

    if is_requester and spec.own_request_check_first:
        self_approved = own_request_rule()
    if not _eligible(actor, step):
        raise PermissionDenied("This step is for someone else.")
    if is_requester and not spec.own_request_check_first:
        self_approved = own_request_rule()
    if not approve and not (note or "").strip():
        raise ValidationError("Say why the request is declined.")
    ApprovalDecision.objects.create(school_id=req.school_id, request=req, step=req.current_step, decision="approve" if approve else "reject",
                                    decided_by=actor, note=(note or "").strip(), self_approved=self_approved)
    if not approve:
        req.status, req.finished_at = ApprovalRequest.Status.REJECTED, timezone.now()
        req.save(update_fields=["status", "finished_at", "updated_at"])
        log_change(actor=actor, action="update", table_name="approval_request", record_id=req.id,
                   previous_value={"status": "pending"}, new_value={"status": "rejected", "note": note[:300]}, school_id=str(req.school_id))
        if spec.kind == "record" and spec.on_reject:
            spec.on_reject(req.payload, actor, (note or "").strip())  # the waiting record is rejected too
        return req
    req.current_step += 1
    log_change(actor=actor, action="update", table_name="approval_request", record_id=req.id,
               previous_value={"step": req.current_step - 1}, new_value={"step": req.current_step, "approved_by": str(actor.id)}, school_id=str(req.school_id))
    if req.current_step >= len(req.chain):
        req.save(update_fields=["current_step", "updated_at"])
        _execute(req, spec, approver=actor)
    else:
        req.save(update_fields=["current_step", "updated_at"])
    return req


@transaction.atomic
def cancel(*, actor: UserAccount, req: ApprovalRequest) -> ApprovalRequest:
    from apps.core.permissions import role_has_permission

    if req.status != ApprovalRequest.Status.PENDING:
        raise ValidationError("Only a request that is still waiting can be cancelled.")
    if req.requested_by_id != actor.id and not role_has_permission(actor, "approvals", "edit"):
        raise PermissionDenied("Only the person who asked can cancel it.")
    req.status, req.finished_at = ApprovalRequest.Status.CANCELLED, timezone.now()
    req.save(update_fields=["status", "finished_at", "updated_at"])
    log_change(actor=actor, action="update", table_name="approval_request", record_id=req.id,
               previous_value={"status": "pending"}, new_value={"status": "cancelled"}, school_id=str(req.school_id))
    return req


def waiting_for(user: UserAccount):
    return [r for r in ApprovalRequest.objects.filter(status=ApprovalRequest.Status.PENDING).select_related("requested_by")
            if r.current_step < len(r.chain) and _eligible(user, r.chain[r.current_step])]


# ---------- record approvals: bursaries, refunds, re-marks ----------

def pending_for_record(key: str, record_id) -> ApprovalRequest | None:
    return ApprovalRequest.objects.filter(action_key=key, status=ApprovalRequest.Status.PENDING, payload__id=str(record_id)).first()


def open_for_record(*, actor: UserAccount, key: str, record_id, summary: str) -> bool:
    """
    Called right after a bursary / refund / re-mark record is created in REQUESTED. Returns True when the record
    now waits in an approval chain, or False when approval is switched off for this school (the caller then
    approves the record on the spot; the bypass is audited here).
    """
    spec = registry.get(key)
    if not is_enabled(actor.school_id, key):
        log_change(actor=actor, action="create", table_name="approval_bypassed", record_id=uuid.uuid4(), previous_value=None,
                   new_value={"action": key, "summary": summary[:300], "approval": "switched off for this school"}, school_id=str(actor.school_id))
        return False
    chain = effective_chain(key)
    req = ApprovalRequest.objects.create(school_id=actor.school_id, action_key=key, summary=summary[:300], payload={"id": str(record_id)},
                                         chain=chain, requested_by=actor, created_by=actor)
    log_change(actor=actor, action="create", table_name="approval_request", record_id=req.id, previous_value=None,
               new_value={"action": key, "summary": summary[:300]}, school_id=str(actor.school_id))
    return True


def route_decision(*, actor: UserAccount, key: str, record_id, approve: bool, note: str) -> bool:
    """
    Used at the start of a record's own decide(): when the record is waiting in a chain, the decision goes through
    the chain (so the school's steps cannot be skipped). Returns True when it did; False means decide directly.
    """
    req = pending_for_record(key, record_id)
    if req is None:
        return False
    decide(actor=actor, req=req, approve=approve, note=note)
    return True
