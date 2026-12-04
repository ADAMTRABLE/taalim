"""
Platform Super Administrator operations on schools (Part 9's scoped cross-tenant exception).

Every school is an independent tenant. Nothing here lets one school see another's data; these functions
only let the platform administrator create a school, and open one school at a time as if signed in to it.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Optional

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import UserAccount
from apps.core.audit import log_change
from apps.core.db import sync_db_session_tenant
from apps.core.tenant_context import (
    get_current_school_id,
    is_platform_admin_context,
    mark_platform_admin_context,
    set_current_school_id,
    unmark_platform_admin_context,
)
from apps.tenancy.models import School, SchoolConfig


@contextmanager
def platform_admin_in_school(school_id):
    """
    Temporarily puts the current request into one school's tenant context, flagged as a platform-admin
    cross-tenant operation so audit rows get `is_cross_tenant=True`. Needed because Row-Level Security
    refuses to write tenant rows (users, audit entries) unless the session is set to that same school.
    Always restores whatever context was active before.
    """
    previous_school = get_current_school_id()
    was_platform_context = is_platform_admin_context()
    set_current_school_id(school_id)
    sync_db_session_tenant(str(school_id))
    mark_platform_admin_context()
    try:
        yield
    finally:
        set_current_school_id(previous_school)
        sync_db_session_tenant(previous_school)
        if not was_platform_context:
            unmark_platform_admin_context()


@transaction.atomic
def provision_school(*, actor: UserAccount, school_data: dict, admin: Optional[dict] = None) -> School:
    """
    Creates a school, its configuration row and — when `admin` is given — the school's first School
    Administrator account, all in one transaction (a half-provisioned school is never left behind).

    `admin` is {"username_or_phone", "password", "email"}. The password is validated against the project's
    password rules before anything is written.
    """
    if admin:
        validate_password(admin["password"])

    school = School.objects.create(created_by=actor, **school_data)
    SchoolConfig.objects.create(school=school, created_by=actor)

    with platform_admin_in_school(school.id):
        if admin:
            UserAccount.objects.create_user(
                username_or_phone=admin["username_or_phone"],
                password=admin["password"],
                email=admin.get("email", ""),
                school=school,
                role=UserAccount.Role.SCHOOL_ADMIN,
            )
        log_change(
            actor=actor,
            action="create",
            table_name="school",
            record_id=str(school.id),
            new_value={
                "name": school.name,
                "short_code": school.short_code,
                "first_admin": admin["username_or_phone"] if admin else None,
            },
            school_id=str(school.id),
        )
    return school


def issue_school_session(*, actor: UserAccount, school: School) -> dict:
    """
    Opens `school` for the platform administrator: returns a token pair that makes every following request
    behave as that school's administrator, confined to that school. It is the platform administrator's own
    identity (same user id), so the audit trail keeps showing who really acted.

    The claims below only tell the front end what to show. The server never reads `role` from a token: it
    loads the user from the database and re-checks that they are a platform administrator and that the school
    is still available on every request (see apps.accounts.authentication).
    """
    refresh = RefreshToken.for_user(actor)
    refresh["school_id"] = str(school.id)
    refresh["role"] = UserAccount.Role.SCHOOL_ADMIN
    refresh["acting_school_id"] = str(school.id)
    refresh["acting_school_name"] = school.name
    refresh["acting_school_code"] = school.short_code
    refresh["acting_as_platform_admin"] = True

    with platform_admin_in_school(school.id):
        log_change(
            actor=actor,
            action="update",
            table_name="school",
            record_id=str(school.id),
            new_value={"event": "platform_admin_opened_school"},
            school_id=str(school.id),
        )

    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def set_school_status(*, actor: UserAccount, school: School, new_status: str) -> School:
    """
    Suspends, reactivates or archives a school. Takes effect immediately: sign-in is refused and
    existing tokens stop working on their next request (see apps.accounts.authentication).
    Nothing is deleted — an archived school keeps all its data and can be reactivated.
    """
    if new_status not in School.Status.values:
        raise ValueError(f"Unknown school status: {new_status}")
    old_status = school.status
    if old_status == new_status:
        return school
    school.status = new_status
    school.updated_by = actor
    school.save(update_fields=["status", "updated_by", "updated_at"])
    with platform_admin_in_school(school.id):
        log_change(
            actor=actor,
            action="update",
            table_name="school",
            record_id=str(school.id),
            previous_value={"status": old_status},
            new_value={"status": new_status, "event": "platform_admin_changed_status"},
            school_id=str(school.id),
        )
    return school


def platform_overview() -> dict:
    """
    What the platform administrator sees on the home dashboard: the schools on the platform and how
    big and how active each one is. Only COUNTS leave a school — never names, marks, fees or other
    records. Each school is counted inside its own tenant context because Row-Level Security would
    otherwise hide its rows.
    """
    # Imported here: these apps import from apps.tenancy, so module-level imports would be circular.
    from django.db.models import Max

    from apps.pupils.models import Pupil
    from apps.staff.models import Staff

    parent_and_pupil_roles = (UserAccount.Role.PARENT, UserAccount.Role.PUPIL)
    rows = []
    for school in School.objects.all().order_by("name"):
        with platform_admin_in_school(school.id):
            accounts = UserAccount.objects.filter(school_id=school.id)
            last_login = accounts.aggregate(latest=Max("last_login_at"))["latest"]
            rows.append(
                {
                    "id": str(school.id),
                    "name": school.name,
                    "short_code": school.short_code,
                    "status": school.status,
                    "subscription_tier": school.subscription_tier,
                    "created_at": school.created_at,
                    "pupils": Pupil.objects.filter(school_id=school.id, status=Pupil.Status.ACTIVE).count(),
                    "staff": Staff.objects.filter(school_id=school.id).count(),
                    "staff_accounts": accounts.exclude(role__in=parent_and_pupil_roles).count(),
                    "parent_accounts": accounts.filter(role=UserAccount.Role.PARENT).count(),
                    "last_sign_in": last_login,
                }
            )

    by_status = {value: 0 for value in School.Status.values}
    by_tier: dict[str, int] = {}
    for row in rows:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
        by_tier[row["subscription_tier"]] = by_tier.get(row["subscription_tier"], 0) + 1
    return {
        "totals": {
            "schools": len(rows),
            **by_status,
            "pupils": sum(r["pupils"] for r in rows),
            "staff": sum(r["staff"] for r in rows),
            "parent_accounts": sum(r["parent_accounts"] for r in rows),
        },
        "tiers": [{"tier": tier, "count": count} for tier, count in sorted(by_tier.items())],
        "schools": rows,
    }
