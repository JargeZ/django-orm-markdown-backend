"""Backend sessions on a git remote, without Django connections (docs/spec/03-git.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings

from django_markdown_backend.storage.codec import ModelCodec
from django_markdown_backend.storage.iwe import IweClient
from django_markdown_backend.storage.repository import Repository, RepositoryConfig
from django_markdown_backend.storage.session import Session
from django_markdown_backend.storage.tables import TableStore
from tests.testapp.models import Tag

IWE: str = settings.DATABASES["markdown"]["OPTIONS"]["IWE_BINARY"]  # type: ignore[index]
CODEC = ModelCodec(Tag, "markdown")


def connect(remote: str | Path, cache: Path, **options: Any) -> Session:
    """A session on ``remote`` with its clone under ``cache`` (another "process" per cache)."""
    config = RepositoryConfig(
        url=str(remote),
        branch=options.get("branch"),
        cache_dir=cache,
        push=options.get("push", True),
        fetch_interval=options.get("fetch_interval", 600.0),
        author=b"Test <test@localhost>",
        depth=options.get("depth"),
    )
    repository = Repository(config)
    iwe = IweClient(IWE, repository.path, 60, journal=repository.journal)
    repository.ensure_ready()
    return Session(repository, iwe)


def write(session: Session, slug: str, title: str = "t") -> None:
    """Insert one ``Tag`` row in autocommit (one commit and push)."""
    with session.writing():
        TableStore(session).insert(CODEC, [{"slug": slug, "title": title}])


def slugs(session: Session) -> list[str]:
    with session.reading():
        return [row["slug"] for row in TableStore(session).rows(CODEC)]
