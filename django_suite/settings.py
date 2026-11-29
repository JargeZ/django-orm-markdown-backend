"""Settings for Django's ``tests/runtests.py`` with the markdown backend (TST-007).

Like django-mongodb-backend's ``django_settings.py``: both aliases Django's suite expects use
the backend. Test databases are temporary bare repositories (TST-003).
"""

from __future__ import annotations

import os
from pathlib import Path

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

# Like Django's tests/test_sqlite.py: Django's own default (BigAutoField) applies.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SECRET_KEY = "django_tests_secret_key"
USE_TZ = False
