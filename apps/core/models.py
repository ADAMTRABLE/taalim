import uuid

from django.conf import settings
from django.db import models

from apps.core.managers import TenantScopedManager, UnscopedManager


class TimeStampedModel(models.Model):
    """Standard audit footer — Stage 2, Assumption 15."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        abstract = True


class TenantScopedModel(TimeStampedModel):
    """
    Base class for every tenant-scoped table in the system (Part 4/9).

    Every subclass gets:
      - a UUID primary key (Stage 2, Assumption 14)
      - a `school` FK, auto-filtered via `objects`
      - `.objects`  -> filtered to the current tenant context (safe default)
      - `.all_objects` -> unfiltered (platform-admin / Django Admin only)

    Row-Level Security policies (core/migrations/0002_enable_rls.py) are
    the database-level backstop behind this — see apps/core/managers.py.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(
        "tenancy.School",
        on_delete=models.PROTECT,
        related_name="+",
    )

    objects = TenantScopedManager()
    all_objects = UnscopedManager()

    class Meta:
        abstract = True


class AuditLog(models.Model):
    """
    Immutable change history — Part 12 of the blueprint.

    Written exclusively through apps.core.audit.log_change(), inside the
    same DB transaction as the write it's recording, from mandatory
    service-layer functions (never from signals — see Part 12's
    rationale for avoiding signal-based audit logging).
    """

    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        DELETE = "delete", "Delete"
        REVERSE = "reverse", "Reverse"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Nullable: platform-level actions (e.g. Platform Super Admin
    # cross-tenant reads) are not scoped to a single school.
    school = models.ForeignKey(
        "tenancy.School",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    action = models.CharField(max_length=16, choices=Action.choices)
    table_name = models.CharField(max_length=100)
    record_id = models.CharField(max_length=64)
    previous_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    is_cross_tenant = models.BooleanField(default=False)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["table_name", "record_id"]),
            models.Index(fields=["school", "occurred_at"]),
        ]
        ordering = ["-occurred_at"]

    def __str__(self) -> str:  # pragma: no cover - debug convenience only
        return f"{self.action} on {self.table_name}#{self.record_id} by {self.actor_id}"


class PermissionFlag(models.Model):
    """
    The granular permission catalog — Part 3's "custom roles composed
    from a fixed set of granular permission flags (per-module:
    view/create/edit/approve/delete/export)". This is deliberately a
    fixed, system-defined catalog (seeded by a data migration), not
    something schools can invent free-text entries for — Part 3 is
    explicit that this composability, not an open-ended permission
    string, is what keeps custom roles auditable.

    `module` intentionally lists every module from the blueprint's
    Part 1 catalog, not just the ones with real endpoints yet — so
    later phases only need to wire up enforcement, not re-migrate the
    permission catalog itself each time.
    """

    class Module(models.TextChoices):
        TENANCY = "tenancy", "School & Organization"
        ACADEMICS_STRUCTURE = "academics_structure", "Academic Structure"
        PUPILS = "pupils", "Pupils"
        GUARDIANS = "guardians", "Guardians"
        STAFF = "staff", "Staff"
        ATTENDANCE = "attendance", "Attendance"
        ASSESSMENTS = "assessments", "Assessments & Results"
        FEES = "fees", "Fees"
        PAYMENTS = "payments", "Payments"
        COMMUNICATION = "communication", "Communication"
        WELFARE = "welfare", "Discipline & Medical"
        DOCUMENTS = "documents", "Documents"
        REPORTING = "reporting", "Reporting"
        TRANSPORT = "transport", "Transport"
        LIBRARY = "library", "Library"
        INVENTORY = "inventory", "Inventory"
        APPROVALS = "approvals", "Approvals"

    class Action(models.TextChoices):
        VIEW = "view", "View"
        CREATE = "create", "Create"
        EDIT = "edit", "Edit"
        APPROVE = "approve", "Approve"
        DELETE = "delete", "Delete"
        EXPORT = "export", "Export"

    module = models.CharField(max_length=32, choices=Module.choices)
    action = models.CharField(max_length=16, choices=Action.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["module", "action"], name="uniq_module_action")]
        ordering = ["module", "action"]

    def __str__(self) -> str:
        return f"{self.module}.{self.action}"


class CustomRole(TenantScopedModel):
    """
    A school-defined role composed from PermissionFlags — Part 3's
    "Other configurable staff role" catalog entry (e.g. "Sports
    Coordinator"). This is the second layer of the two-layer model:
    UserAccount.role gives the coarse bundle, and for
    role=OTHER_STAFF, `custom_role` supplies the actual granular
    grants (Part 3, design principle 1).
    """

    name = models.CharField(max_length=100)
    permissions = models.ManyToManyField(PermissionFlag, related_name="custom_roles", blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_custom_role_name_per_school")]

    def __str__(self) -> str:
        return f"{self.name} ({self.school.short_code})"

    def has_permission(self, module: str, action: str) -> bool:
        return self.permissions.filter(module=module, action=action).exists()


class PlatformRole(TimeStampedModel):
    """
    A role the PLATFORM administrator composes from permission flags (e.g. "Exams Officer").
    Unlike CustomRole it belongs to no school: it is defined once, then schools attach it to staff
    accounts. A user's effective permissions are: their built-in role's grants (after any platform
    overrides), plus this role's flags, plus any school CustomRole.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)
    permissions = models.ManyToManyField(PermissionFlag, related_name="platform_roles", blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def has_permission(self, module: str, action: str) -> bool:
        return self.is_active and self.permissions.filter(module=module, action=action).exists()


class RolePermissionOverride(TimeStampedModel):
    """
    The platform administrator widening (GRANT) or narrowing (REVOKE) a BUILT-IN role, either for every
    school (school is null) or for one school. Built-in defaults stay in code as the starting point;
    these rows are applied on top of them, global first, then the school's own.
    """

    class Effect(models.TextChoices):
        GRANT = "grant", "Grant"
        REVOKE = "revoke", "Revoke"

    role = models.CharField(max_length=32)
    school = models.ForeignKey("tenancy.School", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    module = models.CharField(max_length=32, choices=PermissionFlag.Module.choices)
    action = models.CharField(max_length=16, choices=PermissionFlag.Action.choices)
    effect = models.CharField(max_length=8, choices=Effect.choices)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "module", "action"], condition=models.Q(school__isnull=True), name="uniq_role_override_global"),
            models.UniqueConstraint(fields=["role", "school", "module", "action"], condition=models.Q(school__isnull=False), name="uniq_role_override_school"),
        ]
        ordering = ["role", "module", "action"]

    def __str__(self) -> str:
        return f"{self.effect} {self.module}.{self.action} on {self.role}"


class PlatformAuditLog(models.Model):
    """
    History of what the platform administrator changed (roles, permission overrides, approval switches).
    core.AuditLog cannot hold these: its row-level policy only admits rows tied to the school whose
    session wrote them, so all-schools changes would be rejected. This table has no such policy; only
    platform code writes it, and only the platform administrator reads it.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    school = models.ForeignKey("tenancy.School", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=16)
    subject = models.CharField(max_length=100)
    record_id = models.CharField(max_length=100)
    previous_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["subject", "record_id"]), models.Index(fields=["school", "occurred_at"])]
