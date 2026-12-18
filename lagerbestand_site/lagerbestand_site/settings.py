from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")
ENVIRONMENT = os.getenv("ENV", "local").lower()
PRODUCTION = ENVIRONMENT != "local"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or (
    "local-development-only" if not PRODUCTION else ""
)
DEBUG = not PRODUCTION and os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    s.strip()
    for s in os.getenv(
        "DJANGO_ALLOWED_HOSTS", "" if PRODUCTION else "localhost,127.0.0.1"
    ).split(",")
    if s.strip()
]
if PRODUCTION:
    if len(SECRET_KEY) < 50 or not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured(
            "Langer DJANGO_SECRET_KEY und explizite Hosts erforderlich"
        )
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    if os.getenv("TRUST_PROXY") == "1":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "amazon",
    "core",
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
]


ROOT_URLCONF = "lagerbestand_site.urls"

WSGI_APPLICATION = "lagerbestand_site.wsgi.application"
ASGI_APPLICATION = "lagerbestand_site.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "lagerbestand_site" / "core" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.settings_flags",
            ],
        },
    },
]

DB_ENGINE = os.environ.get("DB_ENGINE", "").strip()

# Default:
# - local      -> SQLite
# - production -> PostgreSQL
if not DB_ENGINE:
    DB_ENGINE = (
        "django.db.backends.sqlite3"
        if ENVIRONMENT == "local"
        else "django.db.backends.postgresql"
    )

if DB_ENGINE.endswith("sqlite3"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 30},
            "NAME": os.environ.get(
                "DB_NAME",
                str(
                    BASE_DIR / "db.sqlite3"
                    if (BASE_DIR / "db.sqlite3").exists()
                    and not (BASE_DIR.parent / "db.sqlite3").exists()
                    else BASE_DIR.parent / "db.sqlite3"
                ),
            ),
        }
    }
else:
    # Host abhängig von Umgebung
    default_host = "127.0.0.1" if ENVIRONMENT == "local" else "postgres"

    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINE,
            "NAME": os.environ.get("DB_NAME", "lagerbestand"),
            "USER": os.environ.get("DB_USER", "lageruser"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", default_host),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }


AUTH_USER_MODEL = "core.User"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "de-de"
TIME_ZONE = os.environ.get("TZ", "Europe/Berlin")

USE_I18N = True
USE_L10N = True
USE_TZ = True


STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
EMAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "1") == "1"
EMAIL_USE_SSL = os.environ.get("MAIL_USE_SSL", "0") == "1"
EMAIL_HOST_USER = os.environ.get("MAIL_USERNAME", "")
EMAIL_HOST_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get("MAIL_SENDER", EMAIL_HOST_USER)

SESSION_COOKIE_AGE = int(
    os.environ.get("SESSION_AGE", timedelta(hours=8).total_seconds())
)

CSRF_TRUSTED_ORIGINS = [
    host if host.startswith("http") else f"https://{host}"
    for host in ALLOWED_HOSTS
    if host and host != "*"
]

ENABLE_USER_MANAGEMENT = True
PASSWORD_RESET_TIMEOUT = 60 * 60  # 1 hour

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
BACKUP_ROOT = BASE_DIR / "backups"

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "progress": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": BASE_DIR / "backups" / ".progress",
    },
}
