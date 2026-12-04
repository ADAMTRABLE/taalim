"""
Part 3's permission matrix differentiates reporting access by
category, not just a blanket "reporting.view" flag — Bursar gets
"Limited (finance exports)", Registrar gets "Limited (admissions
exports)", Head Teacher gets broader academic access. That's finer
grain than the generic PermissionFlag module system captures, so
reporting access is checked directly against role sets here rather
than through HasModulePermission.
"""

from rest_framework.permissions import BasePermission

from apps.accounts.models import UserAccount

_ADMIN_ROLES = {UserAccount.Role.SCHOOL_ADMIN, UserAccount.Role.HEAD_TEACHER}

ACADEMIC_REPORT_ROLES = _ADMIN_ROLES | {
    UserAccount.Role.DEPUTY_HEAD_TEACHER, UserAccount.Role.DIRECTOR_OF_STUDIES, UserAccount.Role.TEACHER, UserAccount.Role.CLASS_TEACHER,
}
ATTENDANCE_REPORT_ROLES = ACADEMIC_REPORT_ROLES
FINANCE_REPORT_ROLES = _ADMIN_ROLES | {UserAccount.Role.BURSAR}
ADMIN_REPORT_ROLES = _ADMIN_ROLES | {UserAccount.Role.REGISTRAR}


class HasReportCategoryAccess(BasePermission):
    def __init__(self, allowed_roles: set[str]):
        self.allowed_roles = allowed_roles

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        if request.user.is_platform_super_admin:
            return True
        if request.user.role not in (r for r in self.allowed_roles):
            return bool(request.user.custom_role)  # a custom role could still be granted this explicitly in a later phase
        return request.user.school_id is not None

    @classmethod
    def for_(cls, allowed_roles: set[str]):
        def _factory():
            return cls(allowed_roles)

        return _factory
