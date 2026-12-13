"""
Django settings for the Scalable Ugandan Primary School Management System.

Implements the Phase 1 foundation from the architecture blueprint:
  - `core` / `tenancy` apps
  - JWT auth (Part 10 of the blueprint)
  - DB config for the RLS-reinforced shared-schema multi-tenancy model (Part 9)
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "insecure-dev-key-do-not-use-in-prod")
DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

# --- Render hosting ------------------------------------------------------
# Render sets RENDER=true and RENDER_EXTERNAL_HOSTNAME on every web service.
IS_RENDER = os.environ.get("RENDER") == "true"
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

if not DEBUG and SECRET_KEY == "insecure-dev-key-do-not-use-in-prod":
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DJANGO_DEBUG is not True.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "django_filters",
    "drf_spectacular",
    "corsheaders",
    # Domain apps (Part 6 of the blueprint)
    "apps.core",
    "apps.tenancy",
    "apps.accounts",
    "apps.academics_structure",
    "apps.staff",
    "apps.pupils",
    "apps.guardians",
    "apps.parent_portal",
    "apps.timetable",
    "apps.assessments",
    "apps.attendance",
    "apps.fees",
    "apps.payments",
    "apps.reporting",
    "apps.communication",
    "apps.imports",
    "apps.welfare",
    "apps.documents",
    "apps.branding",
    "apps.transport",
    "apps.library",
    "apps.inventory",
    "apps.approvals", 
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",  # a 3,000-row import preview is ~1.5 MB of JSON; compresses ~10x
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves /static/ (Django admin, Swagger UI) in production
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Resolves tenant context from the authenticated user and sets the
    # PostgreSQL session variable RLS policies key off (Part 9, layer 1+3).
    "apps.core.middleware.TenantContextMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Database -----------------------------------------------------------
# Single Postgres instance, shared schema, `school_id` scoping + Row-Level
# Security (Part 9). This connection is the ordinary tenant-scoped
# application role — it must NOT be a Postgres superuser/BYPASSRLS role,
# or RLS policies would be silently skipped.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "sms_dev"),
        "USER": os.environ.get("POSTGRES_USER", "sms_dev"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "sms_dev_pw"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

# Hosting platforms (Render) hand over one connection string. When present it wins over the POSTGRES_* variables.
# Keep CONN_MAX_AGE at 0: apps/core/db.py sets the RLS tenant on a session-level variable, which is only safe
# when a connection is not reused between requests.
_database_url = os.environ.get("DATABASE_URL")
if _database_url:
    from urllib.parse import parse_qs, unquote, urlparse

    _u = urlparse(_database_url)
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(_u.path.lstrip("/")),
        "USER": unquote(_u.username or ""),
        "PASSWORD": unquote(_u.password or ""),
        "HOST": _u.hostname or "localhost",
        "PORT": str(_u.port or 5432),
        "CONN_MAX_AGE": 0,
    }
    _qs = parse_qs(_u.query)
    if "sslmode" in _qs:
        DATABASES["default"]["OPTIONS"] = {"sslmode": _qs["sslmode"][0]}

# Sign-in lockout (apps/accounts/lockout.py)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_MINUTES = 15

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.UserAccount"

# Django's auth.E003 check assumes USERNAME_FIELD is globally unique.
# Ours is deliberately unique per-(school, username_or_phone) instead,
# via the conditional UniqueConstraints on UserAccount — this is the
# direct schema consequence of the confirmed "separate account per
# school, never shared" decision. Silenced with the reason on record,
# not because the constraint is missing.
SILENCED_SYSTEM_CHECKS = ["auth.E003"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Kampala"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
# Domain models define explicit UUID primary keys per Stage 2, Assumption 14.
# This default only applies to any model that doesn't override `pk`.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- DRF / JWT (Part 8, Part 10) ----------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.accounts.authentication.TenantScopedJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "DEFAULT_FILTER_BACKENDS": ("django_filters.rest_framework.DjangoFilterBackend",),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.DefaultCursorPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.AnonRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "user": "1000/hour",
        "anon": "100/hour",
    },
}

# The full test suite logs in a few hundred times from one address inside one process, which would trip
# the real per-hour anonymous limit part-way through. Only while running tests is the limit lifted.
if "test" in sys.argv[1:2]:
    REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {"user": "100000/hour", "anon": "100000/hour"}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", 15))
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=int(os.environ.get("JWT_REFRESH_TOKEN_LIFETIME_DAYS", 7))
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    # `school_id` and `role` are added as custom claims so the tenant
    # context is available from the token itself (Part 9, layer 4) —
    # see apps.accounts.serializers.TenantScopedTokenObtainPairSerializer.
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Ugandan Primary School Management System API",
    "VERSION": "v1",
    # Generates separate Request/Response component schemas per
    # serializer (e.g. AcademicYearRequest vs. AcademicYear) so
    # read-only fields (id, is_current, status, ...) are correctly
    # excluded from the write-side schema. Without this, the
    # generated frontend types require read-only server-set fields on
    # every POST body, which is wrong — discovered building the
    # frontend's Phase 2 setup wizard against these generated types.
    "COMPONENT_SPLIT_REQUEST": True,
}

CELERY_BROKER_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"

# --- Platform-admin cross-tenant connection (Part 9) ---------------------
# Deliberately a SEPARATE credential, never used by ordinary requests.
# Only apps.tenancy.services.platform_admin_* functions may use it.
PLATFORM_ADMIN_DB_USER = os.environ.get("POSTGRES_PLATFORM_USER", "sms_platform_admin")
PLATFORM_ADMIN_DB_PASSWORD = os.environ.get("POSTGRES_PLATFORM_PASSWORD", "")

# --- CORS (Part 10: "CORS locked to the known frontend origins") -------
# Never a wildcard. Both frontend bundles (admin/teacher and parent —
# Part 7) get their dev/build origins listed explicitly; production
# origins are supplied via env var, not hardcoded.
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://localhost:4173,http://localhost:5174,http://localhost:4174",
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True

# --- Production hardening (only when DEBUG is off) -----------------------
# Render terminates TLS at its proxy and forwards plain HTTP with X-Forwarded-Proto.
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]
if _render_host:
    CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SECURE_SSL_REDIRECT", "True") == "True"
    SECURE_REDIRECT_EXEMPT = [r"^healthz/?$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", 0))  # raise once HTTPS is confirmed working
    SECURE_CONTENT_TYPE_NOSNIFF = True
