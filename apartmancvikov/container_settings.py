# Copyright © Michal Čihař <michal@weblate.org>
#
# SPDX-License-Identifier: AGPL-3.0

"""Django settings for the deployment image."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # ruff: ignore[undefined-local-with-import-star]
from .site_config import CONTACT_EMAIL

DEBUG = False
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    msg = "Set DJANGO_SECRET_KEY."
    raise ImproperlyConfigured(msg)

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    *os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(),
]
CSRF_TRUSTED_ORIGINS = os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split()
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = (
    os.environ.get("APARTMANCVIKOV_HTTPS") == "1"
)
if SESSION_COOKIE_SECURE:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

STATIC_ROOT = Path("/app/staticfiles")

database_engine = os.environ.get("APARTMANCVIKOV_DB_ENGINE", "sqlite3")
if database_engine == "sqlite3":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": "/data/apartmancvikov.sqlite3",
        },
    }
elif database_engine == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": os.environ["APARTMANCVIKOV_DB_HOST"],
            "PORT": os.environ.get("APARTMANCVIKOV_DB_PORT", "5432"),
            "NAME": os.environ["APARTMANCVIKOV_DB_NAME"],
            "USER": os.environ["APARTMANCVIKOV_DB_USER"],
            "PASSWORD": os.environ["APARTMANCVIKOV_DB_PASSWORD"],
        },
    }
else:
    msg = f"Unsupported APARTMANCVIKOV_DB_ENGINE: {database_engine}"
    raise ImproperlyConfigured(msg)

CALDAV_URL = os.environ.get("CALDAV_URL", "")
CALDAV_USER = os.environ.get("CALDAV_USER", "")
CALDAV_PASSWORD = os.environ.get("CALDAV_PASSWORD", "")

EMAIL_HOST = os.environ.get("SMTP_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("SMTP_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("SMTP_USER") or CONTACT_EMAIL
    EMAIL_HOST_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    if not EMAIL_HOST_PASSWORD:
        msg = "Set SMTP_PASSWORD when using SMTP_HOST."
        raise ImproperlyConfigured(msg)
    EMAIL_USE_TLS = True
    DEFAULT_FROM_EMAIL = (
        os.environ.get("SMTP_FROM_EMAIL") or f"Apartmán Cvikov <{CONTACT_EMAIL}>"
    )
