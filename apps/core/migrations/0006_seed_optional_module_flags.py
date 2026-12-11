"""
Adds the transport/library/inventory module flags introduced for
Phase 11's toggle-gated optional modules. The original seed migration
(0005) only covered the modules known at Phase 2 — this follows the
same "seed everything up front" pattern rather than requiring a fresh
migration every time a module's endpoints go live.
"""

from django.db import migrations


def seed_new_flags(apps, schema_editor):
    PermissionFlag = apps.get_model("core", "PermissionFlag")
    Module = ["transport", "library", "inventory"]
    Action = ["view", "create", "edit", "approve", "delete", "export"]

    PermissionFlag.objects.bulk_create(
        [PermissionFlag(module=module, action=action) for module in Module for action in Action],
        ignore_conflicts=True,
    )


def remove_new_flags(apps, schema_editor):
    PermissionFlag = apps.get_model("core", "PermissionFlag")
    PermissionFlag.objects.filter(module__in=["transport", "library", "inventory"]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_seed_permission_flags"),
    ]

    operations = [
        migrations.RunPython(seed_new_flags, reverse_code=remove_new_flags),
    ]
