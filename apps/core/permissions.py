"""
Coarse role checks (IsPlatformSuperAdmin, IsSchoolAdmin,
IsAuthenticatedWithSchool) plus the granular, per-module permission
system from Part 3: "a base role (coarse permission bundle) plus
object-level overrides where needed" and "school-specific custom
roles ... composed from a fixed set of granular permission flags."

DEFAULT_ROLE_MODULE_ACTIONS is a deliberately explicit, hardcoded
default grant table for the platform's built-in roles — not because
it's exhaustive (only modules with real endpoints so far are listed;
more modules join this table as later phases build them), but because
an explicit table is auditable in a way a clever inference rule
wouldn't be. Reference: Part 3's permission matrix.
"""

import uuid

from django.core.cache import cache
from django.db.models import Q
from rest_framework.permissions import BasePermission

from apps.accounts.models import UserAccount
from apps.core.models import PermissionFlag


class IsPlatformSuperAdmin(BasePermission):
    """Platform-level, cross-tenant role — see Part 9's scoped exception."""

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_platform_super_admin
        )


class IsSchoolAdmin(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.role == request.user.Role.SCHOOL_ADMIN or request.user.is_platform_super_admin)
        )


PORTAL_ROLES = ("parent", "pupil")


class IsStaffUser(BasePermission):
    """Default for every endpoint: signed in AND not a parent or pupil account.

    Parents reach their own data only through apps.parent_portal, whose views declare
    IsParentAccount explicitly. Anything that forgets to declare permissions therefore
    stays closed to them instead of falling back to "any signed-in user".
    """

    message = "This area is for school staff accounts."

    def has_permission(self, request, view) -> bool:
        u = request.user
        return bool(u and u.is_authenticated and u.role not in PORTAL_ROLES)


class IsAuthenticatedWithSchool(BasePermission):
    """
    Any authenticated non-platform-admin user must have a resolved
    `school_id` before touching tenant-scoped endpoints — a user account
    with no school is either mid-provisioning or malformed, and should
    never be able to silently query with an empty/None tenant context.
    """

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        if request.user.role in PORTAL_ROLES:
            return False
        if request.user.is_platform_super_admin:
            return True
        return request.user.school_id is not None


# Module/action grants implied by each *coarse* role, independent of
# any CustomRole. Roles not listed here (e.g. PARENT, PUPIL) get no
# implicit grants on these modules — parents/pupils reach their own
# data through dedicated, narrowly-scoped endpoints instead (Phase 3+),
# never through the same generic module-permission path staff use.
Module = PermissionFlag.Module
Action = PermissionFlag.Action

DEFAULT_ROLE_MODULE_ACTIONS = {
    UserAccount.Role.SCHOOL_ADMIN: {
        # Full access to every listed module — matches Part 3's matrix
        # ("School Admin: Full" on nearly every row).
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.ACADEMICS_STRUCTURE, Action.CREATE),
        (Module.ACADEMICS_STRUCTURE, Action.EDIT),
        (Module.ACADEMICS_STRUCTURE, Action.DELETE),
        (Module.STAFF, Action.VIEW),
        (Module.STAFF, Action.CREATE),
        (Module.STAFF, Action.EDIT),
        (Module.PUPILS, Action.VIEW),
        (Module.PUPILS, Action.CREATE),
        (Module.PUPILS, Action.EDIT),
        (Module.PUPILS, Action.APPROVE),  # import commit — Part 16: School Admin/Head Teacher review & approve
        (Module.GUARDIANS, Action.VIEW),
        (Module.GUARDIANS, Action.CREATE),
        (Module.GUARDIANS, Action.EDIT),
        (Module.GUARDIANS, Action.DELETE),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ASSESSMENTS, Action.CREATE),
        (Module.ASSESSMENTS, Action.EDIT),
        (Module.ASSESSMENTS, Action.APPROVE),
        (Module.ATTENDANCE, Action.VIEW),
        (Module.ATTENDANCE, Action.CREATE),
        (Module.FEES, Action.VIEW),
        (Module.FEES, Action.CREATE),
        (Module.FEES, Action.EDIT),
        (Module.FEES, Action.APPROVE),
        (Module.PAYMENTS, Action.VIEW),
        (Module.PAYMENTS, Action.CREATE),
        (Module.PAYMENTS, Action.APPROVE),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),
        (Module.COMMUNICATION, Action.EDIT),
        (Module.COMMUNICATION, Action.DELETE),
        (Module.WELFARE, Action.VIEW),
        (Module.WELFARE, Action.CREATE),
        (Module.WELFARE, Action.EDIT),
        (Module.DOCUMENTS, Action.VIEW),
        (Module.DOCUMENTS, Action.CREATE),
        (Module.DOCUMENTS, Action.EDIT),
        (Module.DOCUMENTS, Action.DELETE),
        (Module.TRANSPORT, Action.VIEW),
        (Module.TRANSPORT, Action.CREATE),
        (Module.TRANSPORT, Action.EDIT),
        (Module.TRANSPORT, Action.DELETE),
        (Module.LIBRARY, Action.VIEW),
        (Module.LIBRARY, Action.CREATE),
        (Module.LIBRARY, Action.EDIT),
        (Module.LIBRARY, Action.DELETE),
        (Module.INVENTORY, Action.VIEW),
        (Module.INVENTORY, Action.CREATE),
        (Module.INVENTORY, Action.EDIT),
        (Module.INVENTORY, Action.DELETE),
        # The school decides who approves what; only the administrator edits those chains.
        (Module.APPROVALS, Action.VIEW),
        (Module.APPROVALS, Action.EDIT),
        (Module.APPROVALS, Action.APPROVE),
    },
    UserAccount.Role.HEAD_TEACHER: {
        # Part 3 matrix: Head Teacher is view/approve-heavy, not a
        # general editor of school configuration or staff accounts.
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.STAFF, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.PUPILS, Action.APPROVE),  # import commit — Part 16: School Admin/Head Teacher review & approve
        (Module.GUARDIANS, Action.VIEW),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ASSESSMENTS, Action.EDIT),  # override marks entry, Part 3 matrix
        (Module.ASSESSMENTS, Action.APPROVE),  # compute results / publish / reopen
        (Module.ATTENDANCE, Action.VIEW),
        (Module.ATTENDANCE, Action.CREATE),  # override, same as marks entry
        (Module.FEES, Action.VIEW),
        (Module.FEES, Action.APPROVE),  # bursary/discount decisions (maker-checker with the bursar)
        (Module.PAYMENTS, Action.VIEW),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),
        (Module.WELFARE, Action.VIEW),
        (Module.WELFARE, Action.CREATE),
        (Module.WELFARE, Action.EDIT),
        (Module.DOCUMENTS, Action.VIEW),
        (Module.APPROVALS, Action.VIEW),
        (Module.APPROVALS, Action.APPROVE),
    },
    # Runs all academic work (terms, classes, subjects, exams, results) and reports to the head
    # teacher/director, who keeps final approval and the override.
    UserAccount.Role.DIRECTOR_OF_STUDIES: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.ACADEMICS_STRUCTURE, Action.CREATE),
        (Module.ACADEMICS_STRUCTURE, Action.EDIT),
        (Module.STAFF, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.GUARDIANS, Action.VIEW),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ASSESSMENTS, Action.CREATE),
        (Module.ASSESSMENTS, Action.EDIT),
        (Module.ASSESSMENTS, Action.APPROVE),
        (Module.ATTENDANCE, Action.VIEW),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),
        (Module.WELFARE, Action.VIEW),
        (Module.DOCUMENTS, Action.VIEW),
        (Module.APPROVALS, Action.VIEW),
        (Module.APPROVALS, Action.APPROVE),
    },
    UserAccount.Role.DEPUTY_HEAD_TEACHER: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.STAFF, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.GUARDIANS, Action.VIEW),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ATTENDANCE, Action.VIEW),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.WELFARE, Action.VIEW),
    },
    UserAccount.Role.TEACHER: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ASSESSMENTS, Action.CREATE),  # own assigned classes only — enforced in services.enter_scores
        (Module.ASSESSMENTS, Action.EDIT),
        (Module.ATTENDANCE, Action.VIEW),
        (Module.ATTENDANCE, Action.CREATE),  # own class only — enforced in services._is_authorized
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),  # homework for own assigned classes — enforced in services.post_homework
    },
    UserAccount.Role.CLASS_TEACHER: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.ASSESSMENTS, Action.VIEW),
        (Module.ASSESSMENTS, Action.CREATE),
        (Module.ASSESSMENTS, Action.EDIT),
        (Module.ATTENDANCE, Action.VIEW),
        (Module.ATTENDANCE, Action.CREATE),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),
        (Module.WELFARE, Action.VIEW),  # own class only — enforced in welfare.permissions
        (Module.WELFARE, Action.CREATE),
    },
    UserAccount.Role.BURSAR: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.FEES, Action.VIEW),
        (Module.FEES, Action.CREATE),
        (Module.FEES, Action.EDIT),
        (Module.PAYMENTS, Action.VIEW),
        (Module.PAYMENTS, Action.CREATE),
        (Module.COMMUNICATION, Action.VIEW),
        (Module.COMMUNICATION, Action.CREATE),  # fee reminders
    },
    UserAccount.Role.REGISTRAR: {
        # Part 3 matrix: Registrar owns admissions/enrollment/pupil
        # bio-data, and has view-only access to finance balances (not
        # payment recording — that's Bursar's job).
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.STAFF, Action.VIEW),
        (Module.PUPILS, Action.VIEW),
        (Module.PUPILS, Action.CREATE),
        (Module.PUPILS, Action.EDIT),
        (Module.GUARDIANS, Action.VIEW),
        (Module.GUARDIANS, Action.CREATE),
        (Module.GUARDIANS, Action.EDIT),
        (Module.FEES, Action.VIEW),
        (Module.COMMUNICATION, Action.VIEW),
    },
    # The two optional-module roles exist for exactly one module each. Without these they had no
    # grants at all (and so could not do their one job unless given a custom role). Neither can
    # delete: removing a book or an item is an administrator's decision.
    UserAccount.Role.LIBRARIAN: {
        (Module.ACADEMICS_STRUCTURE, Action.VIEW),
        (Module.PUPILS, Action.VIEW),  # to pick the pupil a book is lent to
        (Module.LIBRARY, Action.VIEW),
        (Module.LIBRARY, Action.CREATE),
        (Module.LIBRARY, Action.EDIT),
    },
    UserAccount.Role.STORE_OFFICER: {
        (Module.INVENTORY, Action.VIEW),
        (Module.INVENTORY, Action.CREATE),
        (Module.INVENTORY, Action.EDIT),
    },
}


_GRANTS_VERSION_KEY = "permgrants:version"
_GRANTS_TTL_SECONDS = 60


def bump_grants_cache() -> None:
    """Call after any RolePermissionOverride change so every cached grant set is recomputed."""
    cache.set(_GRANTS_VERSION_KEY, uuid.uuid4().hex, None)


def effective_role_grants(role: str, school_id=None) -> set[tuple[str, str]]:
    """
    A built-in role's grants after the platform administrator's overrides: the code defaults, then the
    all-schools overrides, then this school's own. Cached briefly (the permission check runs on every
    request); the cache is cleared whenever an override changes.
    """
    from apps.core.models import RolePermissionOverride

    version = cache.get_or_set(_GRANTS_VERSION_KEY, uuid.uuid4().hex, None)
    key = f"permgrants:{version}:{role}:{school_id or 'all'}"
    cached = cache.get(key)
    if cached is not None:
        return set(cached)
    grants = set(DEFAULT_ROLE_MODULE_ACTIONS.get(role, set()))
    overrides = RolePermissionOverride.objects.filter(role=role).filter(Q(school__isnull=True) | Q(school_id=school_id))
    for o in sorted(overrides, key=lambda o: o.school_id is not None):  # global first, school-specific wins
        pair = (o.module, o.action)
        if o.effect == RolePermissionOverride.Effect.GRANT:
            grants.add(pair)
        else:
            grants.discard(pair)
    cache.set(key, list(grants), _GRANTS_TTL_SECONDS)
    return grants


def role_has_permission(user: UserAccount, module: str, action: str) -> bool:
    """
    The single source of truth for "can this user do X on module Y" —
    used both by HasModulePermission (API enforcement) and available
    for reuse by future service-layer checks that need the same logic
    outside a DRF request (e.g. a Celery task).

    Order: built-in role (with platform overrides) -> the platform-made role attached to the account ->
    the school's own custom role. Each only ever adds to the one before.
    """
    if user.is_platform_super_admin:
        return True

    if (module, action) in effective_role_grants(user.role, user.school_id):
        return True

    if user.platform_role_id and user.platform_role.has_permission(module, action):
        return True

    # A custom_role can also ADD to a named role's default grants
    # (Part 3: "object-level overrides where needed") — e.g. a
    # specific Teacher additionally granted staff.view for covering
    # admissions during a Registrar's leave.
    if user.custom_role:
        return user.custom_role.has_permission(module, action)

    return False


class RequiresFeatureEnabled(BasePermission):
    """
    Stage 1 §37-38 / Part 1's optional-module list: transport, library,
    and inventory are toggle-gated per school — most primary schools
    have modest or no need for these, so they default OFF and a
    School Admin must explicitly enable them (SchoolConfig.features_enabled)
    before the module's endpoints do anything but 403.
    """

    def __init__(self, feature_key: str):
        self.feature_key = feature_key

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated and request.user.school_id):
            return False
        from apps.tenancy.models import SchoolConfig

        config = SchoolConfig.objects.filter(school_id=request.user.school_id).first()
        return bool(config and config.features_enabled.get(self.feature_key) is True)

    @classmethod
    def for_(cls, feature_key: str):
        def _factory():
            return cls(feature_key)

        return _factory


class HasModulePermission(BasePermission):
    """
    DRF permission factory: `HasModulePermission("academics_structure", "edit")`.
    Combine with IsAuthenticatedWithSchool (list together in
    `permission_classes`) — this class only checks the module/action
    grant, not authentication or tenant-resolution.
    """

    def __init__(self, module: str, action: str):
        self.module = module
        self.action = action

    def __call__(self):
        # DRF instantiates permission_classes entries with no args; this
        # factory is used via HasModulePermission.for_(...) below instead
        # of being listed directly in permission_classes.
        return self

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        return role_has_permission(request.user, self.module, self.action)

    @classmethod
    def for_(cls, module: str, action: str):
        """Returns a ready-to-instantiate permission class bound to (module, action)."""

        def _factory():
            return cls(module, action)

        _factory.__name__ = f"HasModulePermission_{module}_{action}"
        return _factory
