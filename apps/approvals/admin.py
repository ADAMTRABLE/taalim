from django.contrib import admin

from apps.approvals.models import ApprovalRequest, SchoolApprovalSwitch


class _ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SchoolApprovalSwitch)
class SchoolApprovalSwitchAdmin(_ReadOnly):  # change through the platform API: it requires a reason and is audited
    list_display = ("school", "action_key", "enabled", "reason", "changed_by", "updated_at")
    list_filter = ("enabled", "action_key")


@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(_ReadOnly):
    list_display = ("created_at", "school", "action_key", "summary", "status", "requested_by")
    list_filter = ("status", "action_key")
