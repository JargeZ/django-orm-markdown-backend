"""Evaluation scopes and the per-statement execution context."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.db.models import Model
from django.utils import timezone

from django_markdown_backend.storage.codec import ModelCodec, Row

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper


class ExecutionContext:
    """State shared by everything evaluated for one top-level statement.

    Each table is read through iwe at most once per statement (correlated subqueries reuse
    the rows) and codecs are built once per model.
    """

    def __init__(self, connection: DatabaseWrapper) -> None:
        self.connection = connection
        self._rows: dict[tuple[type[Model], str], list[Row]] = {}
        self._codecs: dict[type[Model], ModelCodec] = {}
        self.now = timezone.now()

    def codec(self, model: type[Model]) -> ModelCodec:
        codec = self._codecs.get(model)
        if codec is None:
            codec = self._codecs[model] = ModelCodec(model, self.connection.alias)
        return codec

    def rows(self, model: type[Model], filter_: dict[str, Any] | None = None) -> list[Row]:
        """Rows of ``model``'s table; ``filter_`` may narrow them (QRY-010, a superset)."""
        full = self._rows.get((model, ""))
        if full is not None:
            return full
        key = json.dumps(filter_, sort_keys=True, default=str) if filter_ else ""
        rows = self._rows.get((model, key))
        if rows is None:
            rows = self.connection.tables().rows(self.codec(model), filter_)
            self._rows[(model, key)] = rows
        return rows

    def invalidate(self, model: type[Model]) -> None:
        for key in [key for key in self._rows if key[0] is model]:
            del self._rows[key]


@dataclass
class Scope:
    """Rows visible to an expression: one row per table alias, plus outer query scopes.

    ``group`` holds the member scopes while aggregates are evaluated; ``named`` holds the
    output columns of a subquery row (for ``Ref`` to ``__colN`` style aliases).
    """

    context: ExecutionContext
    rows: dict[str, Row | None] = field(default_factory=dict)
    outer: Scope | None = None
    group: list[Scope] | None = None
    named: dict[str, Any] | None = None

    def column(self, alias: str, column: str) -> Any:
        scope: Scope | None = self
        while scope is not None:
            if alias in scope.rows:
                row = scope.rows[alias]
                return None if row is None else row.get(column)
            scope = scope.outer
        raise KeyError(f"Table alias {alias!r} is not available in this scope")

    def name(self, name: str) -> tuple[bool, Any]:
        scope: Scope | None = self
        while scope is not None:
            if scope.named is not None and name in scope.named:
                return True, scope.named[name]
            scope = scope.outer
        return False, None

    def child(self, rows: dict[str, Row | None]) -> Scope:
        return Scope(self.context, rows, outer=self.outer, named=self.named)


def model_for_table(table: str, *candidates: Any) -> type[Model]:
    """Find the model of ``table`` among ``candidates`` or in the app registry."""
    for candidate in candidates:
        if (
            isinstance(candidate, type)
            and issubclass(candidate, Model)
            and candidate._meta.db_table == table
        ):
            return candidate
    for model in apps.get_models(include_auto_created=True):
        if model._meta.db_table == table:
            return model
    raise LookupError(f"No model is stored in table {table!r}")
