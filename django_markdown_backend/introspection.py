"""Introspection limited to the table list (docs/spec/10-migrations.md MIG-005)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db.backends.base.introspection import BaseDatabaseIntrospection, TableInfo
from django.db.utils import NotSupportedError

from django_markdown_backend.storage.workspace import Workspace

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper


class DatabaseIntrospection(BaseDatabaseIntrospection):
    connection: DatabaseWrapper

    def get_table_list(self, cursor: Any) -> list[TableInfo]:
        session = self.connection.session
        with session.reading():
            tables = Workspace(session.repository.path).bound_tables()
        return [TableInfo(name, "t") for name in tables]

    def get_table_description(self, cursor: Any, table_name: str) -> Any:
        raise NotSupportedError("inspectdb is not supported by the markdown backend.")

    def get_sequences(
        self, cursor: Any, table_name: str, table_fields: Any = ()
    ) -> list[dict[str, Any]]:
        return []

    def get_relations(self, cursor: Any, table_name: str) -> dict[str, Any]:
        return {}

    def get_primary_key_columns(self, cursor: Any, table_name: str) -> list[str] | None:
        return None

    def get_constraints(self, cursor: Any, table_name: str) -> dict[str, Any]:
        return {}
