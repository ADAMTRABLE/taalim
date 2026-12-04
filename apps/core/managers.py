"""
Application-level (ORM) tenant scoping — Part 9, "layer 2".

This is the convenience/performance layer: it saves every domain app
from writing `.filter(school_id=...)` on every query, and keeps query
plans tighter than relying on RLS alone. It is explicitly NOT the sole
isolation guarantee — PostgreSQL Row-Level Security (see
core/migrations/0002_enable_rls.py) is the backstop that still protects
the data even if a call site forgets to use this manager, uses
`.all_objects`, or executes raw SQL incorrectly.
"""

from __future__ import annotations

from django.db import models

from apps.core.tenant_context import get_current_school_id


class TenantScopedQuerySet(models.QuerySet):
    def for_current_tenant(self):
        school_id = get_current_school_id()
        if school_id is None:
            # No tenant in context (e.g. a platform-admin script, or a
            # Celery task that hasn't set one) — return nothing rather
            # than silently returning cross-tenant data. Platform-admin
            # code must use `.all_objects` explicitly and go through
            # the audited cross-tenant path (Part 9).
            return self.none()
        return self.filter(school_id=school_id)


class TenantScopedManager(models.Manager):
    """Default manager for every tenant-scoped model — auto-filtered."""

    def get_queryset(self):
        return TenantScopedQuerySet(self.model, using=self._db).for_current_tenant()


class UnscopedManager(models.Manager):
    """
    Explicit escape hatch — returns ALL rows regardless of tenant.
    Only for platform-admin tooling and Django Admin. Using this manager
    does not bypass PostgreSQL RLS: even platform-admin code running
    through the ordinary (non-privileged) DB role will still be
    filtered at the database level unless it uses the dedicated
    privileged connection (Part 9's Platform Super Administrator
    exception).
    """

    def get_queryset(self):
        return models.QuerySet(self.model, using=self._db)
