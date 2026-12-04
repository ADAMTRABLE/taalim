from django.contrib import admin

from apps.core.models import AuditLog, CustomRole, PermissionFlag


@admin.register(PermissionFlag)
class PermissionFlagAdmin(admin.ModelAdmin):
    list_display = ("module", "action")
    list_filter = ("module", "action")

    def has_add_permission(self, request):
        # System-defined catalog, seeded by a data migration — not
        # something to hand-add via admin (Part 3: fixed flag set).
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomRole)
class CustomRoleAdmin(admin.ModelAdmin):
    list_display = ("name", "school")
    filter_horizontal = ("permissions",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """
    Read-only by design — the audit log must never be editable, even by
    platform engineering staff, or it stops being trustworthy evidence
    (Part 12). Django Admin itself is restricted to platform staff via
    VPN/IP allowlist in production (Part 10) — schools never see this.
    """

    list_display = ("occurred_at", "action", "table_name", "record_id", "actor", "school", "is_cross_tenant")
    list_filter = ("action", "is_cross_tenant", "table_name")
    search_fields = ("table_name", "record_id")
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# Platform roles and overrides are changed through the platform API, which records who changed what and why.
# Django admin shows them read-only so a quick edit here cannot skip that trail.
from apps.core.models import PlatformAuditLog, PlatformRole, RolePermissionOverride  # noqa: E402


class _ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PlatformRole)
class PlatformRoleAdmin(_ReadOnly):
    list_display = ("name", "is_active", "description")


@admin.register(RolePermissionOverride)
class RolePermissionOverrideAdmin(_ReadOnly):
    list_display = ("role", "school", "effect", "module", "action", "note")
    list_filter = ("role", "effect")


@admin.register(PlatformAuditLog)
class PlatformAuditLogAdmin(_ReadOnly):
    list_display = ("occurred_at", "actor", "subject", "action", "school", "note")
    list_filter = ("subject",)
