"""
Seeds the fixed permission-flag catalog (Part 3: "a fixed set of
granular permission flags"). Every (module, action) combination is
created up front, even for modules that don't have real endpoints
yet — so later phases only wire up enforcement against an existing
catalog entry, never need a fresh data migration just to add a flag.
"""

from django.db import migrations


def seed_permission_flags(apps, schema_editor):
    PermissionFlag = apps.get_model("core", "PermissionFlag")
    Module = [
        "tenancy",
        "academics_structure",
        "pupils",
        "guardians",
        "staff",
        "attendance",
        "assessments",
        "fees",
        "payments",
        "communication",
        "welfare",
        "documents",
        "reporting",
    ]
    Action = ["view", "create", "edit", "approve", "delete", "export"]

    PermissionFlag.objects.bulk_create(
        [PermissionFlag(module=module, action=action) for module in Module for action in Action],
        ignore_conflicts=True,
    )


def remove_permission_flags(apps, schema_editor):
    PermissionFlag = apps.get_model("core", "PermissionFlag")
    PermissionFlag.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_enable_rls_customrole"),
    ]

    operations = [
        migrations.RunPython(seed_permission_flags, reverse_code=remove_permission_flags),
    ]
