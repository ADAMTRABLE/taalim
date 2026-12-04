"""
Stage 2 §4.11 `user_account`, adapted as Django's AUTH_USER_MODEL.

Confirmed decision (post-Stage 2): a person with roles at two different
schools holds two ENTIRELY SEPARATE accounts, one per school, with no
shared identity or cross-tenant login. That's encoded here directly:
`school` + `username_or_phone` are unique together, not
`username_or_phone` alone — the same phone number can legitimately
belong to a different UserAccount row in a different school.

The Platform Super Administrator is the one role with `school = NULL`
(Part 9's narrowly-scoped cross-tenant exception) — enforced with a
separate partial unique constraint below.
"""

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models


class UserAccountManager(BaseUserManager):
    def create_user(self, username_or_phone, password=None, **extra_fields):
        if not username_or_phone:
            raise ValueError("username_or_phone is required")
        user = self.model(username_or_phone=username_or_phone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username_or_phone, password=None, **extra_fields):
        # A Django "superuser" here means Platform Super Administrator —
        # the only role permitted a NULL school (Part 9).
        extra_fields.setdefault("role", UserAccount.Role.PLATFORM_SUPER_ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("school", None)
        if extra_fields.get("role") != UserAccount.Role.PLATFORM_SUPER_ADMIN:
            raise ValueError("Superuser must have role=PLATFORM_SUPER_ADMIN")
        return self.create_user(username_or_phone, password, **extra_fields)


class UserAccount(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        PLATFORM_SUPER_ADMIN = "platform_super_admin", "Platform Super Administrator"
        SCHOOL_ADMIN = "school_admin", "School Administrator"
        HEAD_TEACHER = "head_teacher", "Head Teacher"
        DEPUTY_HEAD_TEACHER = "deputy_head_teacher", "Deputy Head Teacher"
        DIRECTOR_OF_STUDIES = "director_of_studies", "Director of Studies"
        TEACHER = "teacher", "Teacher"
        CLASS_TEACHER = "class_teacher", "Class Teacher"
        BURSAR = "bursar", "Bursar / Finance Officer"
        REGISTRAR = "registrar", "Registrar"
        LIBRARIAN = "librarian", "Librarian"
        STORE_OFFICER = "store_officer", "Store/Inventory Officer"
        PARENT = "parent", "Parent/Guardian"
        PUPIL = "pupil", "Pupil/Student"
        OTHER_STAFF = "other_staff", "Other configurable staff role"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Non-null for every role except PLATFORM_SUPER_ADMIN.
    school = models.ForeignKey(
        "tenancy.School",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="user_accounts",
    )
    username_or_phone = models.CharField(max_length=32)
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=32, choices=Role.choices)
    # For role=OTHER_STAFF (or as a further-narrowing override on any
    # role), the actual granular grants come from here — Part 3's
    # two-layer model: base role + object/permission-level overrides.
    custom_role = models.ForeignKey(
        "core.CustomRole",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="user_accounts",
    )
    # A role the platform administrator composed from permission flags (see core.PlatformRole). Adds to
    # whatever the account's built-in role already grants; the school only picks from the active ones.
    platform_role = models.ForeignKey(
        "core.PlatformRole",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="user_accounts",
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(
        default=False, help_text="Django Admin access — platform engineering only, not a school role."
    )
    mfa_enabled = models.BooleanField(default=False)
    # Set when staff issue a temporary password; the parent must choose their own before using anything else.
    must_change_password = models.BooleanField(default=False)
    last_login_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserAccountManager()

    USERNAME_FIELD = "username_or_phone"
    REQUIRED_FIELDS = ["role"]

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["school", "username_or_phone"],
                name="uniq_username_per_school",
                condition=models.Q(school__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["username_or_phone"],
                name="uniq_username_platform_admin",
                condition=models.Q(school__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        scope = self.school.short_code if self.school_id else "platform"
        return f"{self.username_or_phone} ({scope}/{self.role})"

    @property
    def is_platform_super_admin(self) -> bool:
        return self.role == self.Role.PLATFORM_SUPER_ADMIN

    @property
    def is_in_support_session(self) -> bool:
        """True while a platform administrator is working inside one school they opened (see authentication.py)."""
        return bool(getattr(self, "_support_school_id", None))

    def save(self, *args, **kwargs):
        if self.is_in_support_session:
            # The school on this object is borrowed from the token for one request; it must never reach the database.
            raise RuntimeError("A support session cannot save the platform administrator's own account.")
        super().save(*args, **kwargs)


class LoginFailure(models.Model):
    """One failed sign-in. Not tenant-scoped on purpose: it is consulted before anyone is signed in. See lockout.py."""

    school_code = models.CharField(max_length=64, blank=True)
    username = models.CharField(max_length=255)
    failed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["school_code", "username", "failed_at"])]
