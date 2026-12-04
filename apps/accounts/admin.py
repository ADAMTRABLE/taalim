from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.accounts.models import UserAccount


@admin.register(UserAccount)
class UserAccountAdmin(UserAdmin):
    model = UserAccount
    list_display = ("username_or_phone", "school", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "school")
    search_fields = ("username_or_phone", "email")
    ordering = ("username_or_phone",)
    fieldsets = (
        (None, {"fields": ("username_or_phone", "password")}),
        ("Tenant & role", {"fields": ("school", "role")}),
        ("Contact", {"fields": ("email",)}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "mfa_enabled", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login", "last_login_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username_or_phone", "school", "role", "password1", "password2"),
            },
        ),
    )
