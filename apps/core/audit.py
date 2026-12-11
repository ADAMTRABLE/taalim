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
