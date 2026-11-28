"""Constraint checks that an SQL database would perform on write (docs/spec/07-writes.md)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError
from django.db.models import CheckConstraint, F, Model, UniqueConstraint
from django.db.models.sql.query import Query

from django_markdown_backend.engine.expressions import Evaluator, ExpressionCompiler
from django_markdown_backend.engine.scope import ExecutionContext, Scope
from django_markdown_backend.engine.values import hashable, is_null
from django_markdown_backend.storage.codec import Row, column_of

_AUTO_PK_TYPES = frozenset({"AutoField", "BigAutoField", "SmallAutoField"})


@dataclass
class _Unique:
    label: str
    parts: list[Evaluator]
    condition: Evaluator | None
    nulls_distinct: bool


@dataclass
class _Check:
    name: str
    condition: Evaluator


class ConstraintChecker:
    """NOT NULL, UNIQUE and CHECK constraints of one model (WRT-003, WRT-004, WRT-005)."""

    def __init__(self, connection: Any, model: type[Model]) -> None:
        self.connection = connection
        self.model = model
        opts = model._meta
        self.table = opts.db_table
        query = Query(model)
        self.alias = query.get_initial_alias()
        ec = ExpressionCompiler(query.get_compiler(connection=connection))
        pk = opts.pk

        def resolve(expression: Any) -> Evaluator:
            return ec.compile(expression.resolve_expression(query, allow_joins=False))

        self.not_null = [f for f in opts.local_concrete_fields if not f.null and not f.generated]
        self.uniques: list[_Unique] = []
        for field in opts.local_concrete_fields:
            if field.unique and field is not pk:
                self.uniques.append(
                    _Unique(
                        f"{self.table}.{column_of(field)}", [resolve(F(field.name))], None, True
                    )
                )
        for together in opts.unique_together:
            columns = [column_of(opts.get_field(name)) for name in together]
            self.uniques.append(
                _Unique(
                    ", ".join(f"{self.table}.{c}" for c in columns),
                    [resolve(F(name)) for name in together],
                    None,
                    True,
                )
            )
        self.checks: list[_Check] = []
        for constraint in opts.constraints:
            if isinstance(constraint, UniqueConstraint):
                if constraint.fields:
                    parts = [resolve(F(name)) for name in constraint.fields]
                    label = ", ".join(
                        f"{self.table}.{column_of(opts.get_field(name))}"
                        for name in constraint.fields
                    )
                else:
                    parts = [resolve(expression) for expression in constraint.expressions]
                    label = constraint.name
                condition = None
                if constraint.condition is not None:
                    condition = ec.predicate(query.build_where(constraint.condition))
                self.uniques.append(
                    _Unique(label, parts, condition, constraint.nulls_distinct is not False)
                )
            elif isinstance(constraint, CheckConstraint):
                self.checks.append(
                    _Check(
                        constraint.name,
                        ec.predicate(query.build_where(constraint.condition)),  # type: ignore[arg-type]
                    )
                )
        self.pk_column = pk.column if pk is not None else None
        self.positive = [
            column_of(f)
            for f in opts.local_concrete_fields
            if f.get_internal_type()
            in ("PositiveIntegerField", "PositiveBigIntegerField", "PositiveSmallIntegerField")
        ]
        self._context = ExecutionContext(connection)

    def _scope(self, row: Row) -> Scope:
        return Scope(self._context, {self.alias: row})

    def check_row(self, row: Row) -> None:
        # Positive*Field columns carry "CHECK (col >= 0)" in SQL backends.
        for column in self.positive:
            value = row.get(column)
            if value is not None and value < 0:
                raise IntegrityError(f"CHECK constraint failed: {column}")
        for field in self.not_null:
            column = column_of(field)
            if column == self.pk_column:
                continue
            if row.get(column) is None:
                raise IntegrityError(f"NOT NULL constraint failed: {self.table}.{column}")
        for check in self.checks:
            if check.condition(self._scope(row)) is False:
                raise IntegrityError(f"CHECK constraint failed: {check.name}")

    def check_unique(self, rows: Sequence[Row], changed: Iterable[Row]) -> None:
        """``rows``: the whole table after the write; ``changed``: the written rows."""
        changed_ids = {id(row) for row in changed}
        for unique in self.uniques:
            seen: dict[tuple[Any, ...], bool] = {}
            for row in rows:
                scope = self._scope(row)
                if unique.condition is not None and unique.condition(scope) is not True:
                    continue
                values = [part(scope) for part in unique.parts]
                if unique.nulls_distinct and any(is_null(v) for v in values):
                    continue
                key = tuple(hashable(None if is_null(v) else v) for v in values)
                is_changed = id(row) in changed_ids
                if key in seen and (is_changed or seen[key]):
                    raise IntegrityError(f"UNIQUE constraint failed: {unique.label}")
                seen[key] = seen.get(key, False) or is_changed


def next_auto_value(rows: Iterable[Row], column: str) -> int:
    values = [row[column] for row in rows if isinstance(row.get(column), int)]
    return max(values, default=0) + 1


def is_auto_pk(model: type[Model]) -> bool:
    pk = model._meta.pk
    return pk is not None and pk.get_internal_type() in _AUTO_PK_TYPES
