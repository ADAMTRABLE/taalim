"""
The one function every mandatory-audit service call (Stage 4,
Assumption 17) uses to record a change. Called from *inside* the same
transaction as the write it documents, so the audit entry and the
change it describes commit or roll back together (Part 12).
"""

from __future__ import annotations

from typing import Any, Optional

from apps.core.models import AuditLog
from apps.core.tenant_context import get_current_school_id, is_platform_admin_context


def log_change(
    *,
    actor,
    action: str,
    table_name: str,
    record_id: str,
    previous_value: Optional[dict[str, Any]] = None,
    new_value: Optional[dict[str, Any]] = None,
    school_id: Optional[str] = None,
) -> AuditLog:
    return AuditLog.objects.create(
        school_id=school_id or get_current_school_id(),
        actor=actor,
        action=action,
        table_name=table_name,
        record_id=str(record_id),
        previous_value=previous_value,
        new_value=new_value,
        is_cross_tenant=is_platform_admin_context(),
    )


def log_platform_change(*, actor, action: str, subject: str, record_id, previous_value=None, new_value=None,
                        school_id=None, note: str = "") -> None:
    """
    Record a platform administrator's change. Always written to PlatformAuditLog; when it concerns one
    school it is also written to that school's own audit log (under that school's tenant context), so the
    school can see what the platform changed for it.
    """
    from apps.core.models import PlatformAuditLog
    from apps.core.tenant_context import get_current_school_id, set_current_school_id

    PlatformAuditLog.objects.create(
        actor=actor, school_id=school_id, action=action, subject=subject, record_id=str(record_id),
        previous_value=previous_value, new_value=new_value, note=note[:300],
    )
    if school_id:
        from apps.core.db import sync_db_session_tenant

        previous = get_current_school_id()
        set_current_school_id(school_id)
        sync_db_session_tenant(school_id)
        try:
            AuditLog.objects.create(
                school_id=school_id, actor=actor, action=action, table_name=subject, record_id=str(record_id)[:64],
                previous_value=previous_value, new_value={**(new_value or {}), "by_platform": True, "note": note[:300]},
                is_cross_tenant=True,
            )
        finally:
            set_current_school_id(previous)
            sync_db_session_tenant(previous)
