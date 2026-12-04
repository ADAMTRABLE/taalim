from __future__ import annotations

import secrets

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.guardians.models import Guardian, PupilGuardian
from apps.pupils.models import Pupil


@transaction.atomic
def create_portal_account(*, guardian: Guardian, actor, password: str | None = None) -> tuple[UserAccount, str]:
    """
    Gives a guardian a login. The username is the guardian's phone number
    (parents know it by heart and the school already holds it). Returns the
    account and the password in plain text so staff can hand it over once;
    it is not stored anywhere in readable form.
    """
    if guardian.user_account_id:
        raise ValidationError("This guardian already has a portal account.")
    if not guardian.phone:
        raise ValidationError("Add a phone number to this guardian first — it is used as the login name.")
    if UserAccount.objects.filter(school_id=guardian.school_id, username_or_phone=guardian.phone).exists():
        raise ValidationError("An account with this phone number already exists in this school.")

    generated = password is None
    password = password or secrets.token_urlsafe(9)
    if not generated:
        try:
            validate_password(password)
        except ValidationError as exc:
            raise ValidationError(list(exc.messages)) from exc

    account = UserAccount.objects.create_user(
        username_or_phone=guardian.phone,
        password=password,
        school=guardian.school,
        role=UserAccount.Role.PARENT,
        email=guardian.email or "",
    )
    guardian.user_account = account
    guardian.save(update_fields=["user_account", "updated_at"])
    log_change(
        actor=actor, action="create", table_name="user_account", record_id=str(account.id),
        new_value={"role": "parent", "guardian": str(guardian.id)}, school_id=guardian.school_id,
    )
    return account, password


def change_own_password(*, user: UserAccount, current_password: str, new_password: str) -> None:
    if not user.check_password(current_password):
        raise ValidationError("Your current password is not correct.")
    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        raise ValidationError(list(exc.messages)) from exc
    if current_password == new_password:
        raise ValidationError("Choose a password that is different from the current one.")
    user.set_password(new_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    log_change(
        actor=user, action="update", table_name="user_account", record_id=str(user.id),
        new_value={"password_changed": True}, school_id=user.school_id,
    )


def links_for(user: UserAccount):
    """The guardian's own pupil links — the only door to a pupil's data."""
    return PupilGuardian.objects.filter(guardian__user_account_id=user.id).select_related("pupil", "guardian")


def linked_pupil_or_none(user: UserAccount, pupil_id) -> PupilGuardian | None:
    return links_for(user).filter(pupil_id=pupil_id).first()
