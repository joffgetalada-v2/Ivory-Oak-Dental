"""
Django settings for the Ivory & Oak Dental demo project.

The same settings file works in three environments:

* Local development  -> SQLite file in the project folder, DEBUG on.
* Vercel (no database configured) -> SQLite in /tmp, created and seeded with
  demo data on every cold start (see ``clinic/bootstrap.py``).
* Vercel or anywhere with ``DATABASE_URL`` / ``POSTGRES_URL`` -> PostgreSQL.
"""

import hashlib
import os
import warnings
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
ON_VERCEL = bool(os.environ.get("VERCEL"))


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

DEBUG = env_bool("DJANGO_DEBUG", default=not ON_VERCEL)

DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")

_INSECURE_DEFAULT_KEY = "django-insecure-ivory-oak-demo-key-set-DJANGO_SECRET_KEY-in-production"
# Without DJANGO_SECRET_KEY the key is made from the database URL. That URL holds the database
# password, so the key is private, and every server instance gets the same one.
_DATABASE_KEY = hashlib.sha256(f"ivory-oak secret key {DATABASE_URL}".encode()).hexdigest() if DATABASE_URL else ""
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or _DATABASE_KEY or _INSECURE_DEFAULT_KEY
if ON_VERCEL and SECRET_KEY == _INSECURE_DEFAULT_KEY:
    warnings.warn(
        "DJANGO_SECRET_KEY is not set. Using the public demo key: set it in the Vercel project settings.",
        stacklevel=1,
    )

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]", ".vercel.app", *env_list("DJANGO_ALLOWED_HOSTS")]
for _var in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
    if os.environ.get(_var):
        ALLOWED_HOSTS.append(os.environ[_var])

CSRF_TRUSTED_ORIGINS = [
    "https://*.vercel.app",
    *[f"https://{host.lstrip('.')}" for host in env_list("DJANGO_ALLOWED_HOSTS")],
    *env_list("DJANGO_CSRF_TRUSTED_ORIGINS"),
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "clinic",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Keeps a visitor's bookings when each server instance has its own demo database.
    "clinic.carry.CarryBookingsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "clinic.context_processors.clinic",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

SQLITE_OPTIONS = {
    "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
    "transaction_mode": "IMMEDIATE",
    "timeout": 20,
}

if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=60, conn_health_checks=True)}
    # Works with connection poolers (Neon / PgBouncer in transaction mode).
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
    EPHEMERAL_DEMO_DB = False
elif ON_VERCEL:
    # Vercel's file system is read-only except /tmp. The demo database lives there
    # and is rebuilt (migrated + seeded) whenever a new function instance starts.
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": "/tmp/ivory-oak-demo.sqlite3",
            "OPTIONS": SQLITE_OPTIONS,
        }
    }
    EPHEMERAL_DEMO_DB = True
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": SQLITE_OPTIONS,
        }
    }
    EPHEMERAL_DEMO_DB = False

# Run migrations (and seed an empty database) when the app boots on Vercel.
AUTO_BOOTSTRAP = env_bool("AUTO_BOOTSTRAP", default=ON_VERCEL)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Auth & sessions
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "clinic:login"
LOGIN_REDIRECT_URL = "clinic:dashboard"
LOGOUT_REDIRECT_URL = "clinic:home"

# Signed-cookie sessions keep visitors signed in even when a request lands on a
# different serverless instance.
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_AGE = 60 * 60 * 12

# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("CLINIC_TIMEZONE") or "Asia/Singapore"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Lets WhiteNoise serve files straight from the app folders, so the site works
# even where `collectstatic` has not been run. On Vercel the CDN serves them.
WHITENOISE_USE_FINDERS = True
# Before the first `collectstatic` STATIC_ROOT doesn't exist yet; with USE_FINDERS that's fine.
warnings.filterwarnings("ignore", message="No directory at", category=UserWarning)
ASSET_VERSION = (
    os.environ.get("VERCEL_DEPLOYMENT_ID") or os.environ.get("VERCEL_GIT_COMMIT_SHA", "")[:8] or "dev"
)

# ---------------------------------------------------------------------------
# Security (HTTPS-only cookies on Vercel)
# ---------------------------------------------------------------------------

if ON_VERCEL or env_bool("DJANGO_SECURE_COOKIES"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    # Vercel already redirects HTTP to HTTPS at the edge. HSTS preload and
    # includeSubDomains are decisions for the owner of a custom domain.
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W008", "security.W021"]

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"clinic": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}

# ---------------------------------------------------------------------------
# Clinic configuration
# ---------------------------------------------------------------------------

# Demo mode shows the demo banner, the one-click demo login and the reset button.
DEMO_MODE = env_bool("DEMO_MODE", default=True)
DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo12345"

# Shared secret Vercel Cron sends as "Authorization: Bearer <CRON_SECRET>". Optional: see
# cron_refresh_demo in clinic/views/dashboard.py.
CRON_SECRET = os.environ.get("CRON_SECRET", "")

CLINIC = {
    "name": "Ivory & Oak Dental",
    "short_name": "Ivory & Oak",
    "tagline": "Gentle, modern dentistry for the whole family",
    "phone": "(415) 555-0142",
    "email": "hello@ivoryoak.example",
    "address_line1": "128 Willow Lane, Suite 4",
    "address_line2": "Harbor District",
    "currency": os.environ.get("CLINIC_CURRENCY") or "$",
    "hours": [
        ("Monday – Friday", "9:00 AM – 6:00 PM"),
        ("Saturday", "9:00 AM – 1:00 PM"),
        ("Sunday", "Closed"),
    ],
}

# Opening hours per weekday (0 = Monday) and breaks when no appointments are booked.
CLINIC_OPENING_HOURS = {
    0: ("09:00", "18:00"),
    1: ("09:00", "18:00"),
    2: ("09:00", "18:00"),
    3: ("09:00", "18:00"),
    4: ("09:00", "18:00"),
    5: ("09:00", "13:00"),
    6: None,
}
CLINIC_BREAKS = {day: [("12:00", "13:00")] for day in range(5)}

SLOT_STEP_MINUTES = 15
ONLINE_BOOKING_LEAD_MINUTES = 60
ONLINE_BOOKING_HORIZON_DAYS = 45
ONLINE_CANCEL_CUTOFF_HOURS = 2
