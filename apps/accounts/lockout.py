"""
Temporary lockout after repeated failed sign-ins, so a password cannot be guessed at speed.
Counted per school + username (not per IP, which an attacker can rotate) and kept in the database
rather than process memory, so it holds across several server workers.
The trade-off: someone can lock a known account out for a few minutes; it clears itself and the
School Admin is never locked out of unlocking others (resets happen by waiting or by a successful login).
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import Throttled

from apps.accounts.models import LoginFailure


def _limits():
    return getattr(settings, "LOGIN_MAX_FAILURES", 5), timedelta(minutes=getattr(settings, "LOGIN_LOCKOUT_MINUTES", 15))


def _key(school_code: str, username: str) -> tuple[str, str]:
    return (school_code or "").strip().lower(), (username or "").strip().lower()


def check_not_locked(school_code: str, username: str) -> None:
    maximum, window = _limits()
    sc, un = _key(school_code, username)
    recent = LoginFailure.objects.filter(school_code=sc, username=un, failed_at__gte=timezone.now() - window).order_by("failed_at")
    if recent.count() >= maximum:
        wait = int((recent.first().failed_at + window - timezone.now()).total_seconds())
        raise Throttled(wait=max(wait, 1), detail=f"Too many failed sign-in attempts. Please try again in {max(1, -(-wait // 60))} minute(s).")


def record_failure(school_code: str, username: str) -> None:
    sc, un = _key(school_code, username)
    LoginFailure.objects.create(school_code=sc, username=un)
    LoginFailure.objects.filter(failed_at__lt=timezone.now() - timedelta(days=2)).delete()  # keep the table small


def clear(school_code: str, username: str) -> None:
    sc, un = _key(school_code, username)
    LoginFailure.objects.filter(school_code=sc, username=un).delete()
