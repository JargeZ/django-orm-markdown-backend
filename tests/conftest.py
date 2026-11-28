"""Shared fixtures of the test suite (docs/spec/11-testing.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from django.db import connections


@pytest.fixture
def md() -> Any:
    """The markdown test database connection."""
    return connections["markdown"]


@pytest.fixture
def clone(md: Any) -> Path:
    """The working clone of the markdown test database."""
    path: Path = md.session.repository.path
    return path


@pytest.fixture
def stored(clone: Path) -> Any:
    """Read the stored text of a document by key (``testapp_author/1``)."""

    def read(key: str) -> str:
        return (clone / f"{key}.md").read_text(encoding="utf-8")

    return read
