"""Settings for Django's ``tests/runtests.py`` with the markdown backend (TST-007).

Like django-mongodb-backend's ``django_settings.py``: both aliases Django's suite expects use
the backend. Test databases are temporary bare repositories (TST-003).
"""

from __future__ import annotations

import os
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parent.parent
IWE_BINARY = os.environ.get("DJANGO_MARKDOWN_IWE") or str(ROOT / ".tools" / "bin" / "iwe")


def _database(name: str) -> dict[str, object]:
    return {
        "ENGINE": "django_markdown_backend",
        # Never used: the test database is a generated temporary bare repository.
        "NAME": str(ROOT / ".tools" / f"unused-{name}.git"),
        "OPTIONS": {"IWE_BINARY": IWE_BINARY},
    }


DATABASES = {"default": _database("default"), "other": _database("other")}

# Like Django's tests/test_sqlite.py of the installed version: before 6.0 it sets AutoField,
# since 6.0 Django's own default (BigAutoField) applies.
if django.VERSION < (6, 0):
    DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SECRET_KEY = "django_tests_secret_key"
USE_TZ = False
