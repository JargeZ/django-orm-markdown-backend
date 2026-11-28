"""Django ORM database backend that stores data as Markdown files in a git repository.

Use it as ``ENGINE = "django_markdown_backend"`` in ``DATABASES``. See ``docs/spec/`` for the
full specification.
"""

from __future__ import annotations

__version__ = "0.1.0"


def fetch(using: str = "default") -> bool:
    """Fetch the remote branch of the database ``using`` now (docs/spec/03-git.md GIT-010).

    Return True when the working tree changed.
    """
    from django.db import connections

    connection = connections[using]
    if connection.vendor != "markdown":
        raise ValueError(f"Database {using!r} does not use django_markdown_backend")
    changed: bool = connection.fetch()  # type: ignore[attr-defined]
    return changed
