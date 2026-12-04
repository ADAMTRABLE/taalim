from django.apps import AppConfig


class ApprovalsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.approvals"
    label = "approvals"

    def ready(self):
        from apps.approvals import actions  # noqa: F401  (registers the approvable actions)
