"""
Parents never use the generic module-permission path staff use (see the
note in apps/core/permissions.py). Everything a parent can reach goes
through this app, and every query starts from the guardian's own
PupilGuardian links — there is no code path that accepts a pupil id and
looks it up without first checking the link.
"""

from rest_framework.permissions import BasePermission

from apps.accounts.models import UserAccount
from apps.guardians.models import Guardian


class IsParentAccount(BasePermission):
    message = "This area is for parent/guardian accounts."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated and user.role == UserAccount.Role.PARENT and user.school_id):
            return False
        if not Guardian.objects.filter(user_account_id=user.id).exists():
            return False
        if user.must_change_password and not getattr(view, "allow_when_must_change", False):
            self.message = "Please choose your own password first."
            return False
        return True
