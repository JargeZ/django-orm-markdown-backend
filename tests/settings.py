"""Django settings of the test suite (docs/spec/11-testing.md)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IWE_BINARY = os.environ.get("DJANGO_MARKDOWN_IWE") or str(ROOT / ".tools" / "bin" / "iwe")

SECRET_KEY = "django-markdown-backend-tests"
DEBUG = False
USE_TZ = True
TIME_ZONE = "Europe/Moscow"
ALLOWED_HOSTS = ["testserver", "localhost"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django_markdown_backend",
    "tests.testapp",
    "demo.blog",
    "demo.catalog",
    "demo.wiki",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "demo.project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    "markdown": {
        "ENGINE": "django_markdown_backend",
        # Replaced by a temporary bare repository when the test database is created.
        "NAME": str(ROOT / ".tools" / "unused-test-repository.git"),
        "OPTIONS": {"IWE_BINARY": IWE_BINARY},
        "TEST": {"DEPENDENCIES": []},
    },
}
DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STATIC_URL = "/static/"
