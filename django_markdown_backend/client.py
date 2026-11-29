"""``dbshell`` has no meaning for a git repository of Markdown files."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db.backends.base.client import BaseDatabaseClient
from django.db.utils import NotSupportedError

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper


class DatabaseClient(BaseDatabaseClient):
    connection: DatabaseWrapper

    executable_name = "iwe"

    def runshell(self, parameters: Any) -> None:
        clone = self.connection.session.repository.path
        raise NotSupportedError(
            f"dbshell is not supported; run `iwe` (for example `iwe find`) in {clone}"
        )
