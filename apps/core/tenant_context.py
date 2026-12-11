"""
Holds the "current tenant" for the duration of a request/task.

This is deliberately NOT populated from anything client-supplied (no
header, no query param, no request body field) — per Part 9 of the
blueprint, tenant context is resolved exactly once, from the
authenticated user's own `school_id`, and nothing else may override it.

Implemented with contextvars rather than plain thread-locals so it
behaves correctly under both WSGI (thread-per-request) and any future
ASGI/async views.
"""

from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Optional
from uuid import UUID

_current_school_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_school_id", default=None
)
_is_platform_admin_context: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "is_platform_admin_context", default=False
)


def set_current_school_id(school_id: Optional[UUID | str]) -> None:
    _current_school_id.set(str(school_id) if school_id else None)


def get_current_school_id() -> Optional[str]:
    return _current_school_id.get()


def clear_tenant_context() -> None:
    _current_school_id.set(None)
    _is_platform_admin_context.set(False)


def mark_platform_admin_context() -> None:
    """
    Flags the current context as a Platform Super Administrator
    cross-tenant operation. Set ONLY by the dedicated platform-admin
    service layer (apps.tenancy.services.platform_admin_*), never by
    ordinary request handling. Every read made under this flag must be
    written to the audit log with is_cross_tenant=True (Part 9).
    """
    _is_platform_admin_context.set(True)


def unmark_platform_admin_context() -> None:
    """Undoes mark_platform_admin_context() — used when a scoped block ends and the caller wasn't already in one."""
    _is_platform_admin_context.set(False)


def is_platform_admin_context() -> bool:
    return _is_platform_admin_context.get()


@contextmanager
def tenant_context(school_id: Optional[UUID | str]):
    """Context manager for scripts/tests/Celery tasks run outside a request."""
    token = _current_school_id.set(str(school_id) if school_id else None)
    try:
        yield
    finally:
        _current_school_id.reset(token)
