"""
Creates the first Platform Super Administrator from environment variables, so a hosted deployment
(e.g. Render's free tier, which has no shell) can be signed in to without running `createsuperuser`.

    PLATFORM_ADMIN_USERNAME   sign-in name or phone (required to do anything)
    PLATFORM_ADMIN_PASSWORD   password (required to do anything; validated against the project's rules)
    PLATFORM_ADMIN_EMAIL      optional

Safe to run on every deploy: if a platform administrator with that username already exists it is left
untouched (the password is NOT reset, so changing the env var later does not lock anyone out or in).
If the variables are not set the command does nothing.
"""
import os

from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import UserAccount


class Command(BaseCommand):
    help = "Create the first Platform Super Administrator from PLATFORM_ADMIN_* environment variables."

    def handle(self, *args, **options):
        username = os.environ.get("PLATFORM_ADMIN_USERNAME", "").strip()
        password = os.environ.get("PLATFORM_ADMIN_PASSWORD", "")
        email = os.environ.get("PLATFORM_ADMIN_EMAIL", "").strip()

        if not username or not password:
            self.stdout.write("PLATFORM_ADMIN_USERNAME / PLATFORM_ADMIN_PASSWORD not set - skipping.")
            return

        # Platform administrator rows are only visible while no tenant is set (the default here).
        if UserAccount.objects.filter(school__isnull=True, role=UserAccount.Role.PLATFORM_SUPER_ADMIN).exists():
            self.stdout.write("A platform administrator already exists - leaving it untouched.")
            return

        try:
            validate_password(password)
        except Exception as exc:  # ValidationError carries a list of messages
            messages = getattr(exc, "messages", [str(exc)])
            raise CommandError("PLATFORM_ADMIN_PASSWORD rejected: " + " ".join(messages))

        UserAccount.objects.create_superuser(username_or_phone=username, password=password, email=email)
        self.stdout.write(self.style.SUCCESS(f"Created platform administrator '{username}'."))
