"""School administration: who can sign in and what they can do; custom roles; school settings."""
from __future__ import annotations

import secrets

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.core.models import CustomRole, PermissionFlag, PlatformRole
from apps.core.permissions import DEFAULT_ROLE_MODULE_ACTIONS, effective_role_grants

R = UserAccount.Role
STAFF_ROLES = [
    R.SCHOOL_ADMIN, R.HEAD_TEACHER, R.DEPUTY_HEAD_TEACHER, R.DIRECTOR_OF_STUDIES, R.TEACHER, R.CLASS_TEACHER,
    R.BURSAR, R.REGISTRAR, R.LIBRARIAN, R.STORE_OFFICER, R.OTHER_STAFF,
]
STAFF_ROLE_VALUES = [r.value for r in STAFF_ROLES]


def staff_accounts(school_id):
    return (
        UserAccount.objects.filter(school_id=school_id, role__in=STAFF_ROLE_VALUES)
        .select_related("custom_role", "platform_role")
        .order_by("username_or_phone")
    )


def _other_active_admin_exists(school_id, excluding_id) -> bool:
    return UserAccount.objects.filter(
        school_id=school_id, role=R.SCHOOL_ADMIN, is_active=True
    ).exclude(id=excluding_id).exists()


def _snapshot(u: UserAccount) -> dict:
    return {"role": u.role, "custom_role": str(u.custom_role_id) if u.custom_role_id else None,
            "platform_role": str(u.platform_role_id) if u.platform_role_id else None, "is_active": u.is_active}


@transaction.atomic
def update_account(*, actor, target: UserAccount, role=None, custom_role_id="__keep__", platform_role_id="__keep__", is_active=None) -> UserAccount:
    if target.school_id != actor.school_id or target.role not in STAFF_ROLE_VALUES:
        raise ValidationError("That account cannot be managed here.")
    before = _snapshot(target)
    new_role = role if role is not None else target.role
    if new_role not in STAFF_ROLE_VALUES:
        raise ValidationError("Choose a staff role.")
    new_active = target.is_active if is_active is None else is_active
    if target.id == actor.id and (new_role != target.role or not new_active):
        raise ValidationError("You cannot change your own role or deactivate yourself; ask another administrator.")
    losing_admin = target.role == R.SCHOOL_ADMIN and target.is_active and (new_role != R.SCHOOL_ADMIN or not new_active)
    if losing_admin and not _other_active_admin_exists(target.school_id, target.id):
        raise ValidationError("The school must keep at least one active School Administrator.")
    custom = target.custom_role
    if custom_role_id != "__keep__":
        custom = None
        if custom_role_id:
            custom = CustomRole.objects.filter(id=custom_role_id, school_id=target.school_id).first()
            if custom is None:
                raise ValidationError("That custom role does not exist.")
    platform = target.platform_role
    if platform_role_id != "__keep__":
        platform = None
        if platform_role_id:
            platform = PlatformRole.objects.filter(id=platform_role_id, is_active=True).first()
            if platform is None:
                raise ValidationError("That role does not exist or is switched off.")
    if new_role == R.OTHER_STAFF and custom is None and platform is None:
        raise ValidationError("'Other staff' has no permissions of its own; pick a role for them.")
    target.role, target.custom_role, target.platform_role, target.is_active = new_role, custom, platform, new_active
    target.save(update_fields=["role", "custom_role", "platform_role", "is_active", "updated_at"])
    after = _snapshot(target)
    if after != before:
        log_change(actor=actor, action="update", table_name="user_account", record_id=target.id,
                   previous_value=before, new_value=after, school_id=str(target.school_id))
    return target


@transaction.atomic
def reset_password(*, actor, target: UserAccount) -> str:
    if target.school_id != actor.school_id or target.role not in STAFF_ROLE_VALUES:
        raise ValidationError("That account cannot be managed here.")
    if target.id == actor.id:
        raise ValidationError("Use 'change my password' for your own account.")
    temp = secrets.token_urlsafe(9)
    target.set_password(temp)
    target.must_change_password = True
    target.save(update_fields=["password", "must_change_password", "updated_at"])
    log_change(actor=actor, action="update", table_name="user_account", record_id=target.id,
               previous_value=None, new_value={"password_reset": True}, school_id=str(target.school_id))
    return temp


@transaction.atomic
def change_own_password(*, user: UserAccount, old: str, new: str) -> None:
    if not user.check_password(old):
        raise ValidationError("Your current password is not right.")
    validate_password(new, user)
    user.set_password(new)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password", "updated_at"])
    log_change(actor=user, action="update", table_name="user_account", record_id=user.id,
               previous_value=None, new_value={"password_changed": True}, school_id=str(user.school_id))


def catalog(school_id=None) -> dict:
    flags = list(PermissionFlag.objects.order_by("module", "action"))
    modules = [{"key": k, "label": l} for k, l in PermissionFlag.Module.choices]
    actions = [{"key": k, "label": l} for k, l in PermissionFlag.Action.choices]
    builtin = []
    for role in STAFF_ROLES:
        if role == R.OTHER_STAFF:
            continue
        grants = sorted(f"{m}.{a}" for m, a in effective_role_grants(role.value, school_id))
        builtin.append({"role": role.value, "label": role.label, "grants": grants})
    return {
        "modules": modules, "actions": actions,
        "flags": [{"id": f.id, "key": f"{f.module}.{f.action}"} for f in flags],
        "builtin_roles": builtin,
        "staff_roles": [{"value": r.value, "label": r.label} for r in STAFF_ROLES],
        "platform_roles": [{"id": str(r.id), "name": r.name, "description": r.description,
                            "permissions": sorted(f"{p.module}.{p.action}" for p in r.permissions.all())}
                           for r in PlatformRole.objects.filter(is_active=True).prefetch_related("permissions")],
    }


def _role_dict(r: CustomRole) -> dict:
    return {"id": str(r.id), "name": r.name,
            "permissions": sorted(f"{p.module}.{p.action}" for p in r.permissions.all()),
            "users": r.user_accounts.count()}


def list_custom_roles(school_id):
    return [_role_dict(r) for r in CustomRole.objects.filter(school_id=school_id).prefetch_related("permissions").order_by("name")]


def _flags_for(keys):
    out = []
    for k in keys:
        m, _, a = str(k).partition(".")
        f = PermissionFlag.objects.filter(module=m, action=a).first()
        if f is None:
            raise ValidationError(f"Unknown permission '{k}'.")
        out.append(f)
    return out


@transaction.atomic
def save_custom_role(*, actor, role: CustomRole | None, name: str, permissions: list[str]) -> CustomRole:
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the role a name.")
    clash = CustomRole.objects.filter(school_id=actor.school_id, name__iexact=name)
    if role:
        clash = clash.exclude(id=role.id)
    if clash.exists():
        raise ValidationError("A role with that name already exists.")
    flags = _flags_for(permissions)
    before = _role_dict(role) if role else None
    if role is None:
        role = CustomRole.objects.create(school_id=actor.school_id, name=name, created_by=actor)
    else:
        role.name = name
        role.updated_by = actor
        role.save(update_fields=["name", "updated_by", "updated_at"])
    role.permissions.set(flags)
    log_change(actor=actor, action="update" if before else "create", table_name="custom_role", record_id=role.id,
               previous_value=before, new_value=_role_dict(role), school_id=str(actor.school_id))
    return role


@transaction.atomic
def delete_custom_role(*, actor, role: CustomRole) -> None:
    n = role.user_accounts.count()
    if n:
        raise ValidationError(f"{n} account(s) still use this role. Move them to another role first.")
    snap = _role_dict(role)
    rid = role.id
    role.delete()
    log_change(actor=actor, action="delete", table_name="custom_role", record_id=rid,
               previous_value=snap, school_id=str(actor.school_id))
