"""
Bridges the application-level tenant context (apps.core.tenant_context)
into the PostgreSQL session variable that every RLS policy checks
(`app.current_school_id`). This is what makes tenant isolation a
database-enforced guarantee rather than just an ORM convention — see
Part 9 of the blueprint ("How isolation is enforced, at every layer").

NOTE on connection pooling: this uses session-level `set_config(...,
is_local=false)`, which is correct for Django's default per-request
connection lifecycle (CONN_MAX_AGE=0). If PgBouncer transaction-mode
pooling is introduced later (Part 14, ~100-school stage), this must be
switched to `is_local=true` inside an explicit `transaction.atomic()`
per request, since a pooled connection can be handed to a different
tenant's request between transactions.
"""

from __future__ import annotations

from typing import Optional

from django.db import connection

from apps.core.tenant_context import get_current_school_id


def sync_db_session_tenant(school_id: Optional[str]) -> None:
    """Sets (or clears) the RLS session variable on the current DB connection."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('app.current_school_id', %s, false)",
            [school_id or ""],
        )


def sync_db_session_from_context() -> None:
    sync_db_session_tenant(get_current_school_id())


def reset_db_session_tenant() -> None:
    sync_db_session_tenant(None)
