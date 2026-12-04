"""
Platform administrator tools for roles and permissions: change what a built-in role may do (for every
school or one school), and compose new roles from permission flags. Every change is audited and clears
the permission cache so it applies at once.
"""
from __future__ import annotations

import secrets
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count

from apps.accounts.models import UserAccount
from apps.core.audit import log_platform_change
from apps.core.models import PermissionFlag, PlatformRole, RolePermissionOverride
from apps.core.db import sync_db_session_tenant
from apps.core.permissions import DEFAULT_ROLE_MODULE_ACTIONS, bump_grants_cache, effective_role_grants
from apps.core.tenant_context import get_current_school_id, set_current_school_id
from apps.tenancy.models import School

R = UserAccount.Role

# Roles whose grants the platform administrator may edit (parents, pupils and the platform role itself are not).
EDITABLE_ROLES = [r for r in DEFAULT_ROLE_MODULE_ACTIONS if r not in (R.PARENT, R.PUPIL, R.PLATFORM_SUPER_ADMIN)]
# Grants a school cannot be left without, or nobody could manage accounts or approval chains again.
PROTECTED = {R.SCHOOL_ADMIN: {("staff", "edit"), ("approvals", "edit")}}


@contextmanager
def as_school(school_id):
    """Run a block bound to one school, then restore whatever was bound before (row-level security hides every other school)."""
    previous = get_current_school_id()
    school_id = str(school_id)
    set_current_school_id(school_id)
    sync_db_session_tenant(school_id)
    try:
        yield
    finally:
        set_current_school_id(previous)
        sync_db_session_tenant(previous)


def platform_role_usage() -> dict[str, int]:
    """How many accounts use each platform role, summed across every school (one school at a time, as RLS requires)."""
    totals: dict[str, int] = {}
    for sid in School.objects.values_list("id", flat=True):
        with as_school(sid):
            for row in UserAccount.objects.filter(platform_role__isnull=False).values("platform_role").annotate(n=Count("id")):
                totals[str(row["platform_role"])] = totals.get(str(row["platform_role"]), 0) + row["n"]
    return totals


def _key(module, action) -> str:
    return f"{module}.{action}"


def _parse(keys) -> set[tuple[str, str]]:
    out = set()
    valid = set(PermissionFlag.objects.values_list("module", "action"))
    for k in keys or []:
        m, _, a = str(k).partition(".")
        if (m, a) not in valid:
            raise ValidationError(f"Unknown permission '{k}'.")
        out.add((m, a))
    return out


def catalog() -> dict:
    flags = list(PermissionFlag.objects.order_by("module", "action"))
    roles = []
    for role in EDITABLE_ROLES:
        defaults = set(DEFAULT_ROLE_MODULE_ACTIONS.get(role, set()))
        glob = list(RolePermissionOverride.objects.filter(role=role, school__isnull=True))
        roles.append({
            "role": str(role.value), "label": role.label,
            "defaults": sorted(_key(*p) for p in defaults),
            "grants": sorted(_key(o.module, o.action) for o in glob if o.effect == "grant"),
            "revokes": sorted(_key(o.module, o.action) for o in glob if o.effect == "revoke"),
            "effective": sorted(_key(*p) for p in effective_role_grants(role.value, None)),
        })
    return {
        "modules": [{"key": k, "label": l} for k, l in PermissionFlag.Module.choices],
        "actions": [{"key": k, "label": l} for k, l in PermissionFlag.Action.choices],
        "flags": [_key(f.module, f.action) for f in flags],
        "builtin_roles": roles,
        "platform_roles": platform_roles_list(),
    }


def school_role_overrides(school_id) -> dict:
    rows = RolePermissionOverride.objects.filter(school_id=school_id)
    out: dict[str, dict] = {}
    for o in rows:
        d = out.setdefault(o.role, {"grants": [], "revokes": []})
        d["grants" if o.effect == "grant" else "revokes"].append(_key(o.module, o.action))
    return out


@transaction.atomic
def set_role_overrides(*, actor, role: str, school_id, grants, revokes, note: str = "") -> dict:
    """Replace the platform overrides for one built-in role, for all schools (school_id None) or one school."""
    if role not in [r.value for r in EDITABLE_ROLES]:
        raise ValidationError("That role cannot be edited.")
    g, r_ = _parse(grants), _parse(revokes)
    if g & r_:
        raise ValidationError("A permission cannot be both granted and revoked.")
    defaults = set(DEFAULT_ROLE_MODULE_ACTIONS.get(role, set()))
    # Only keep real changes: granting what the role already has, or revoking what it never had, is a no-op.
    g, r_ = g - defaults, r_ & defaults
    blocked = r_ & PROTECTED.get(role, set())
    if blocked:
        raise ValidationError("That permission cannot be removed from this role: " + ", ".join(sorted(_key(*p) for p in blocked)) + ".")
    qs = RolePermissionOverride.objects.filter(role=role, school_id=school_id)
    before = {"grants": sorted(_key(o.module, o.action) for o in qs if o.effect == "grant"),
              "revokes": sorted(_key(o.module, o.action) for o in qs if o.effect == "revoke")}
    qs.delete()
    RolePermissionOverride.objects.bulk_create(
        [RolePermissionOverride(role=role, school_id=school_id, module=m, action=a, effect="grant", note=note[:300], created_by=actor) for m, a in g]
        + [RolePermissionOverride(role=role, school_id=school_id, module=m, action=a, effect="revoke", note=note[:300], created_by=actor) for m, a in r_]
    )
    after = {"grants": sorted(_key(*p) for p in g), "revokes": sorted(_key(*p) for p in r_)}
    if before != after:
        log_platform_change(actor=actor, action="update", subject="role_permission_override", record_id=f"{role}:{school_id or 'all'}",
                            previous_value=before, new_value=after, school_id=str(school_id) if school_id else None, note=note)
    bump_grants_cache()
    return {"role": role, "school": str(school_id) if school_id else None, **after}


def platform_role_dict(r: PlatformRole, usage: dict | None = None) -> dict:
    usage = platform_role_usage() if usage is None else usage
    return {"id": str(r.id), "name": r.name, "description": r.description, "is_active": r.is_active,
            "permissions": sorted(_key(p.module, p.action) for p in r.permissions.all()), "users": usage.get(str(r.id), 0)}


def platform_roles_list() -> list[dict]:
    usage = platform_role_usage()
    return [platform_role_dict(r, usage) for r in PlatformRole.objects.prefetch_related("permissions")]


@transaction.atomic
def save_platform_role(*, actor, role: PlatformRole | None, name: str, description: str, permissions, is_active: bool = True) -> PlatformRole:
    name = (name or "").strip()
    if not name:
        raise ValidationError("Give the role a name.")
    clash = PlatformRole.objects.filter(name__iexact=name)
    if role:
        clash = clash.exclude(id=role.id)
    if clash.exists() or name.lower() in {str(x.label).lower() for x in R}:
        raise ValidationError("A role with that name already exists.")
    flags = _parse(permissions)
    before = platform_role_dict(role) if role else None
    if role is None:
        role = PlatformRole.objects.create(name=name, description=description[:300], is_active=is_active, created_by=actor)
    else:
        role.name, role.description, role.is_active = name, description[:300], is_active
        role.save()
    role.permissions.set([PermissionFlag.objects.get(module=m, action=a) for m, a in flags])
    log_platform_change(actor=actor, action="update" if before else "create", subject="platform_role", record_id=role.id,
                        previous_value=before, new_value=platform_role_dict(role))
    return role


@transaction.atomic
def delete_platform_role(*, actor, role: PlatformRole) -> None:
    n = platform_role_usage().get(str(role.id), 0)
    if n:
        raise ValidationError(f"{n} account{'s' if n != 1 else ''} still use this role. Deactivate it instead, or move them first.")
    snap = platform_role_dict(role)
    rid = role.id
    role.delete()
    log_platform_change(actor=actor, action="delete", subject="platform_role", record_id=rid, previous_value=snap, new_value=None)


# --- Schools: provisioning and support sessions -------------------------------------------------------------------

def create_first_admin(*, school: School, username_or_phone: str, password: str = "", email: str = "") -> tuple[UserAccount, str]:
    """
    The first School Administrator of a new school, so the school can sign in and set itself up.

    Returns the account and the temporary password when one had to be generated (shown once, never stored).
    A password the platform administrator typed is checked against the usual password rules.
    """
    username_or_phone = (username_or_phone or "").strip()
    if not username_or_phone:
        raise ValidationError("Give the school administrator a username or phone number.")
    if len(username_or_phone) > 32:
        raise ValidationError("The username or phone number is too long (32 characters at most).")
    generated = ""
    if password:
        validate_password(password)
    else:
        password = generated = secrets.token_urlsafe(9)
    with as_school(school.id):
        if UserAccount.objects.filter(school=school, username_or_phone=username_or_phone).exists():
            raise ValidationError("That username is already used at this school.")
        user = UserAccount.objects.create_user(
            username_or_phone, password, school=school, role=UserAccount.Role.SCHOOL_ADMIN, email=email or "",
            must_change_password=True,
        )
    return user, generated


def open_school(*, actor: UserAccount, school: School, reason: str = "") -> dict:
    """
    Let the platform administrator work inside one school (support, set-up, checking a report).

    Returns a short-lived access token for that school. It is the platform administrator's own identity with the
    school bound: everything they do there is recorded under their name, and the school's audit log shows that the
    platform opened it. There is no refresh token; when it runs out they are back on the platform page.
    """
    from rest_framework_simplejwt.tokens import AccessToken

    if not actor.is_platform_super_admin:
        raise ValidationError("Only the platform administrator can open a school.")
    minutes = int(getattr(settings, "SUPPORT_SESSION_MINUTES", 60))
    token = AccessToken.for_user(actor)
    token.set_exp(lifetime=timedelta(minutes=minutes))
    token["school_id"] = str(school.id)
    token["role"] = actor.role
    token["support_session"] = True
    token["school_name"] = school.name
    log_platform_change(
        actor=actor, action="open_school", subject="school", record_id=school.id, school_id=str(school.id),
        new_value={"school": school.name, "minutes": minutes}, note=reason or "Opened by the platform administrator",
    )
    return {
        "access": str(token), "expires_in": minutes * 60,
        "school": {"id": str(school.id), "name": school.name, "short_code": school.short_code},
    }
