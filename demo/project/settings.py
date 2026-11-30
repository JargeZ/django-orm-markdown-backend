"""Settings of the demo project (docs/spec/11-testing.md DEMO-001, DEMO-002).

Users, sessions and the admin log live in SQLite (``default``); blog, catalog and wiki
content lives in a git repository of Markdown files (``content``).
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STATE = Path(os.environ.get("DEMO_STATE_DIR", ROOT / ".demo"))
CONTENT_REPOSITORY = Path(os.environ.get("DEMO_CONTENT_REPOSITORY", STATE / "content.git"))

SECRET_KEY = "django-markdown-backend-demo-not-secret"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_markdown_backend",
    "demo.blog",
    "demo.catalog",
    "demo.wiki",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "demo.project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": STATE / "db.sqlite3"},
    "content": {
        "ENGINE": "django_markdown_backend",
        "NAME": str(CONTENT_REPOSITORY),
        "OPTIONS": {
            "CACHE_DIR": str(STATE / "cache"),
            "IWE_BINARY": os.environ.get("DJANGO_MARKDOWN_IWE")
            or str(ROOT / ".tools" / "bin" / "iwe"),
            "AUTHOR": "Demo <demo@localhost>",
            # Edits pushed to the content repository by others show up within 30 seconds.
            "FETCH_INTERVAL": 30,
        },
    },
}
DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"
STATIC_URL = "/static/"
