"""
Password resets and contact changes for parents, handled by school staff.

There is no SMS vendor yet, so a parent cannot be sent a reset code. Instead a parent who is locked out
asks the school, a staff member sees the request and hands over a one-time temporary password, and the
parent must replace it the moment they sign in. The public "forgot password" endpoint says the same thing
whether or not the phone number is known, so it cannot be used to find out who has an account.
"""
from __future__ import annotations

import re
import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts import lockout
from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import set_current_school_id
from apps.guardians.models import Guardian, ParentRequest
from apps.pupils import profile as pupil_profile
from apps.tenancy.models import School

R = ParentRequest


def digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def same_phone(a: str, b: str) -> bool:
    a, b = digits(a), digits(b)
    return len(a) >= 9 and len(b) >= 9 and a[-9:] == b[-9:]


def submit_forgot_password(school_code: str, phone: str) -> None:
    """Records a reset request if (and only if) the phone belongs to a portal account. Never reveals which."""
    school = School.objects.filter(short_code=(school_code or "").strip().lower()).first()
    if not school or len(digits(phone)) < 9:
        return
    set_current_school_id(str(school.id)); sync_db_session_tenant(str(school.id))
    try:
        for g in Guardian.objects.filter(user_account__isnull=False, user_account__is_active=True).select_related("user_account"):
            if same_phone(g.phone, phone):
                if not R.objects.filter(guardian=g, kind=R.Kind.PASSWORD_RESET, status=R.Status.OPEN).exists():
                    R.objects.create(school=school, guardian=g, kind=R.Kind.PASSWORD_RESET)
                return
    finally:
        set_current_school_id(None); sync_db_session_tenant(None)


@transaction.atomic
def issue_temporary_password(*, actor, guardian: Guardian, request: R | None = None) -> tuple[str, str]:
    """Returns (username, temporary password). Shown once; the parent must change it at first sign-in."""
    account = guardian.user_account
    if account is None:
        raise ValidationError("This guardian has no portal account yet. Create one first.")
    password = secrets.token_urlsafe(9)
    account.set_password(password)
    account.must_change_password = True
    account.save(update_fields=["password", "must_change_password"])
    lockout.clear(guardian.school.short_code, account.username_or_phone)
    log_change(actor=actor, action="update", table_name="user_account", record_id=str(account.id),
               new_value={"password": "temporary password issued"}, school_id=str(guardian.school_id))
    if request is not None:
        _close(request, actor, R.Status.DONE, "Temporary password issued")
    else:
        R.objects.filter(guardian=guardian, kind=R.Kind.PASSWORD_RESET, status=R.Status.OPEN).update(
            status=R.Status.DONE, handled_by=actor, handled_at=timezone.now(), handled_note="Temporary password issued")
    return account.username_or_phone, password


def _close(req: R, actor, status: str, note: str) -> None:
    req.status, req.handled_by, req.handled_at, req.handled_note = status, actor, timezone.now(), note[:300]
    req.save()


def request_phone_change(*, user: UserAccount, guardian: Guardian, new_phone: str) -> R:
    new_phone = new_phone.strip()
    if len(digits(new_phone)) < 9:
        raise ValidationError("Enter the full new phone number.")
    if same_phone(new_phone, guardian.phone):
        raise ValidationError("That is already your number.")
    if R.objects.filter(guardian=guardian, kind=R.Kind.PHONE_CHANGE, status=R.Status.OPEN).exists():
        raise ValidationError("You already asked for a change. The school will confirm it soon.")
    req = R.objects.create(school_id=guardian.school_id, guardian=guardian, kind=R.Kind.PHONE_CHANGE, new_phone=new_phone, created_by=user)
    log_change(actor=user, action="create", table_name="parent_request", record_id=str(req.id),
               new_value={"kind": "phone_change", "new_phone": new_phone}, school_id=str(guardian.school_id))
    return req


@transaction.atomic
def resolve_request(*, actor, req: R, approve: bool, note: str = "") -> tuple[R, dict]:
    """Staff decision. Approving a reset issues the password (returned once); approving a phone change moves the login."""
    if req.status != R.Status.OPEN:
        raise ValidationError("This request has already been dealt with.")
    out: dict = {}
    g = req.guardian
    if not approve:
        if not note.strip():
            raise ValidationError("Say why the request is declined.")
        _close(req, actor, R.Status.REJECTED, note)
        return req, out
    if req.kind == R.Kind.PASSWORD_RESET:
        user, pw = issue_temporary_password(actor=actor, guardian=g, request=req)
        out = {"username": user, "password": pw}
    else:
        clash = UserAccount.objects.filter(school_id=g.school_id).exclude(pk=g.user_account_id)
        if any(same_phone(u.username_or_phone, req.new_phone) for u in clash) or Guardian.objects.filter(school_id=g.school_id).exclude(pk=g.pk).filter(phone=req.new_phone).exists():
            raise ValidationError("Another account in this school already uses that number.")
        before = g.phone
        g.phone = req.new_phone; g.updated_by = actor; g.save()
        if g.user_account_id:
            g.user_account.username_or_phone = req.new_phone
            g.user_account.save(update_fields=["username_or_phone"])
        log_change(actor=actor, action="update", table_name="guardian", record_id=str(g.id), previous_value={"phone": before},
                   new_value={"phone": req.new_phone}, school_id=str(g.school_id))
        _close(req, actor, R.Status.DONE, note or "Phone number changed")
        out = {"username": req.new_phone}
    return req, out


def update_own_email(*, user: UserAccount, guardian: Guardian, email: str) -> Guardian:
    from django.core.validators import validate_email
    email = email.strip()
    if email:
        try:
            validate_email(email)
        except ValidationError:
            raise ValidationError("That email address does not look right.")
    before = guardian.email
    guardian.email = email; guardian.updated_by = user; guardian.save()
    if user.email != email:
        user.email = email; user.save(update_fields=["email"])
    log_change(actor=user, action="update", table_name="guardian", record_id=str(guardian.id), previous_value={"email": before},
               new_value={"email": email}, school_id=str(guardian.school_id))
    return guardian


EMERGENCY_FIELDS = ["emergency_name", "emergency_phone", "emergency_relationship", "emergency2_name", "emergency2_phone", "emergency2_relationship"]


def update_child_emergency(*, user: UserAccount, pupil, data: dict) -> None:
    pupil_profile.update_profile(actor=user, pupil=pupil, data={k: v for k, v in data.items() if k in EMERGENCY_FIELDS})
