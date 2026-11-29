"""Differences between the supported Django versions (docs/spec/01-architecture.md ARCH-010).

Expression classes that only newer Django versions have are looked up with :func:`optional`;
the engine registers handlers only for the classes that exist.
"""

from __future__ import annotations

import os
import sys
import warnings
from types import ModuleType
from typing import Any

import django

DJANGO_VERSION: tuple[int, int] = django.VERSION[:2]


def optional(module: ModuleType, name: str) -> type | None:
    """``module.name`` if this Django version has it, else ``None``."""
    value = getattr(module, name, None)
    return value if isinstance(value, type) else None


def warn_json_null_exact(caller_file: str) -> None:
    """The deprecation that Django 6.1+ emits for ``JSONField`` ``exact=None`` lookups.

    It came with ``JSONNull()``; before 6.1, ``None`` means JSON null without a warning.
    """
    from django.db.models import expressions

    # sys.version_info: Django 6.1 needs Python 3.12+, where warn() has skip_file_prefixes.
    if optional(expressions, "JSONNull") is None or sys.version_info < (3, 12):
        return
    from django.utils.deprecation import (  # type: ignore[attr-defined,unused-ignore]
        RemovedInDjango70Warning,
        django_file_prefixes,
    )

    category: Any = RemovedInDjango70Warning
    warnings.warn(
        "Using None as the right-hand side of an exact lookup on JSONField to mean JSON "
        "scalar 'null' is deprecated. Use JSONNull() instead (or use the __isnull lookup "
        "if you meant SQL NULL).",
        category,
        skip_file_prefixes=(*django_file_prefixes(), os.path.dirname(caller_file)),
    )
