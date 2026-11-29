"""Execution plans: FROM/JOIN/WHERE, grouping, ordering, DISTINCT, slicing, set operations.

The plans mirror what ``SQLCompiler.as_sql()`` would put into an SQL statement, but evaluate
it over rows read through iwe (docs/spec/06-queries.md).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django.core.exceptions import EmptyResultSet, FullResultSet
from django.db import NotSupportedError
from django.db.models import Model
from django.db.models.expressions import Col, Ref
from django.db.models.sql.constants import INNER, LOUTER
from django.db.models.sql.datastructures import BaseTable, Join
from django.db.models.sql.query import Query
from django.db.models.sql.where import WhereNode

from django_markdown_backend.engine import aggregates as _aggregates  # noqa: F401  (registration)
from django_markdown_backend.engine import functions as _functions  # noqa: F401  (registration)
from django_markdown_backend.engine.expressions import Evaluator, ExpressionCompiler
from django_markdown_backend.engine.pushdown import iwe_filter
from django_markdown_backend.engine.scope import ExecutionContext, Scope, model_for_table
from django_markdown_backend.engine.values import hashable, row_key, sort_key
from django_markdown_backend.storage.codec import Row

if TYPE_CHECKING:
    from django_markdown_backend.compiler import SQLCompiler

Output = tuple[Any, ...]


# ---------------------------------------------------------------------- tree walking


def walk(node: Any) -> Iterator[Any]:
    """Every expression below ``node`` (without descending into subqueries)."""
    if node is None:
        return
    yield node
    if isinstance(node, Query):
        return
    if isinstance(node, WhereNode):
        for child in node.children:
            yield from walk(child)
        return
    get_sources = getattr(node, "get_source_expressions", None)
    if get_sources is None:
        return
    for source in get_sources():
        yield from walk(source)


def _query_parts(query: Query) -> Iterator[Any]:
    yield query.where
    yield from query.select
    yield from query.annotations.values()
    for order in query.order_by:
        if hasattr(order, "resolve_expression"):
            yield order
    if isinstance(query.group_by, tuple):
        yield from query.group_by
    for table in query.alias_map.values():
        filtered = getattr(table, "filtered_relation", None)
        if filtered is not None:
            yield getattr(filtered, "resolved_condition", None)
    yield from query.combined_queries


def outer_aliases(query: Query) -> set[str]:
    """Aliases a (sub)query refers to without defining them."""
    found: set[str] = set()
    for part in _query_parts(query):
        for node in walk(part):
            if isinstance(node, Query):
                found |= outer_aliases(node)
            elif isinstance(node, Col) and node.alias is not None:
                found.add(node.alias)
    return found - set(query.alias_map)


def is_correlated(query: Query) -> bool:
    return bool(outer_aliases(query))


def _candidate_models(query: Query) -> list[type[Model]]:
    models: list[type[Model]] = []
    if query.model is not None:
        models.append(query.model)
    for table in query.alias_map.values():
        join_field = getattr(table, "join_field", None)
        for attr in ("related_model", "model"):
            model = getattr(join_field, attr, None)
            if isinstance(model, type) and issubclass(model, Model):
                models.append(model)
    for part in _query_parts(query):
        for node in walk(part):
            if isinstance(node, Col):
                models.append(node.target.model)
    return models


# ---------------------------------------------------------------------- FROM / WHERE


@dataclass
class _Source:
    alias: str
    model: type[Model] | None
    join: Join | None
    conditions: list[tuple[str, str]]
    extra: Evaluator | None


class FilterPlan:
    """Rows matching the FROM, JOIN and WHERE parts of a query."""

    def __init__(self, ec: ExpressionCompiler, query: Query, where: Any) -> None:
        if query.extra_tables:
            raise NotSupportedError("extra(tables=...) is not supported by the markdown backend.")
        self.sources: list[_Source] = []
        candidates = _candidate_models(query)
        for alias, table in query.alias_map.items():
            if not query.alias_refcount[alias]:
                continue
            if isinstance(table, Join):
                if not self.sources:
                    raise NotSupportedError("A query cannot start with a join.")
                join_field = table.join_field
                model = model_for_table(
                    table.table_name,
                    getattr(join_field, "related_model", None),
                    getattr(join_field, "model", None),
                    *candidates,
                )
                extra_parts = []
                restriction = join_field.get_extra_restriction(  # type: ignore[attr-defined]
                    table.table_alias, table.parent_alias
                )
                if restriction:
                    extra_parts.append(ec.predicate(restriction))
                if table.filtered_relation is not None:
                    condition = getattr(table.filtered_relation, "resolved_condition", None)
                    if condition is not None:
                        extra_parts.append(ec.predicate(condition))
                extra = None
                if extra_parts:

                    def extra(scope: Scope, parts: list[Evaluator] = extra_parts) -> Any:
                        return all(part(scope) is True for part in parts)

                self.sources.append(_Source(alias, model, table, list(table.join_cols), extra))
            elif isinstance(table, BaseTable):
                if self.sources:
                    raise NotSupportedError("Queries over several base tables are not supported.")
                model = model_for_table(table.table_name, *candidates)
                self.sources.append(_Source(alias, model, None, [], None))
            else:  # pragma: no cover - defensive
                raise NotSupportedError(f"Unsupported FROM item {table!r}.")
        self.where = ec.predicate(where) if where is not None else None
        self._where_node = where
        self._connection = ec.connection
        self._prefilter: dict[str, Any] | None = None
        self._prefilter_ready = False

    def prefilter(self, context: ExecutionContext) -> dict[str, Any] | None:
        """iwe filter narrowing the base table read (QRY-010)."""
        if not self._prefilter_ready:
            self._prefilter_ready = True
            base = self.sources[0] if self.sources else None
            if base is not None and base.model is not None:
                self._prefilter = iwe_filter(
                    self._where_node, context.codec(base.model), base.alias, self._connection
                )
        return self._prefilter

    @property
    def aliases(self) -> list[str]:
        return [source.alias for source in self.sources]

    def base_alias(self) -> str | None:
        return self.sources[0].alias if self.sources else None

    def scopes(self, context: ExecutionContext, outer: Scope | None) -> list[Scope]:
        if not self.sources:
            scopes = [Scope(context, {}, outer=outer)]
        else:
            first = self.sources[0]
            assert first.model is not None
            scopes = [
                Scope(context, {first.alias: row}, outer=outer)
                for row in context.rows(first.model, self.prefilter(context))
            ]
            for source in self.sources[1:]:
                scopes = self._join(context, scopes, source)
        if self.where is None:
            return scopes
        where = self.where
        return [scope for scope in scopes if where(scope) is True]

    @staticmethod
    def _join(context: ExecutionContext, scopes: list[Scope], source: _Source) -> list[Scope]:
        assert source.model is not None and source.join is not None
        join = source.join
        rows = context.rows(source.model)
        index: dict[tuple[Any, ...], list[Row]] = {}
        rhs_columns = [rhs for _lhs, rhs in source.conditions]
        for row in rows:
            key = tuple(_join_key(row.get(column)) for column in rhs_columns)
            index.setdefault(key, []).append(row)
        result = []
        for scope in scopes:
            parent = scope.rows.get(join.parent_alias)
            matches: list[Row] = []
            if parent is not None:
                values = [parent.get(lhs) for lhs, _rhs in source.conditions]
                if all(value is not None for value in values):
                    matches = list(index.get(tuple(_join_key(v) for v in values), []))
            if source.extra is not None:
                extra = source.extra
                matches = [
                    row for row in matches if extra(scope.child({**scope.rows, source.alias: row}))
                ]
            if matches:
                for row in matches:
                    result.append(scope.child({**scope.rows, source.alias: row}))
            elif join.join_type == LOUTER:
                result.append(scope.child({**scope.rows, source.alias: None}))
            elif join.join_type != INNER:  # pragma: no cover - defensive
                raise NotSupportedError(f"Join type {join.join_type!r} is not supported.")
        return result


def _join_key(value: Any) -> Any:
    """Join key: integers and UUIDs also match their text form.

    A generic relation joins a text ``object_id`` to an integer or UUID primary key; SQL
    backends compare them after a cast.
    """
    if isinstance(value, bool):
        return ("v", value)
    if isinstance(value, str):
        return ("t", value)
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
        return ("t", str(int(value)))
    if isinstance(value, uuid.UUID):
        return ("t", str(value))
    return ("v", hashable(value))


# ---------------------------------------------------------------------- SELECT


@dataclass
class _Order:
    evaluate: Evaluator
    descending: bool
    nulls_first: bool | None


def _contains_aggregate(expression: Any) -> bool:
    return bool(getattr(expression, "contains_aggregate", False))


class SelectPlan:
    """A full SELECT. ``compiler.pre_sql_setup()`` must have run."""

    def __init__(self, compiler: Any, extra_select: list[Any], order_by: list[Any]) -> None:
        self.compiler: SQLCompiler = compiler
        query = compiler.query
        ec = ExpressionCompiler(compiler)
        if compiler.qualify:
            raise NotSupportedError("Window functions are not supported by the markdown backend.")
        self.combinator = query.combinator
        select = list(compiler.select) + list(extra_select)
        self.col_count: int = compiler.col_count
        self.names: list[list[str]] = []
        for position, (expression, _sql, alias) in enumerate(compiler.select, start=1):
            names = [f"#{position}"]
            if alias:
                names.append(alias)
            elif isinstance(expression, Col):
                names.append(str(expression.target.column))
            self.names.append(names)
        self.order = [
            _Order(
                ec.compile(order.expression),
                order.descending,
                True if order.nulls_first else (False if order.nulls_last else None),
            )
            for order, _info in order_by
        ]
        self.low: int = query.low_mark
        self.high: int | None = query.high_mark
        self.distinct = bool(query.distinct)
        if self.combinator:
            self.parts = []
            selected = getattr(query, "selected", None)
            for part in query.combined_queries:
                # Like SQLCompiler._get_combinator_part_sql(): the outer values() list
                # applies to every combined query that has none of its own.
                if selected is not None and getattr(part, "selected", None) is None:
                    part = part.clone()
                    part.set_values(selected)
                self.parts.append(
                    part.get_compiler(
                        connection=compiler.connection, elide_empty=compiler.elide_empty
                    )
                )
            self.combinator_all = query.combinator_all
            # ORDER BY terms missing from the select list were added to every combined
            # query as "__orderbycolN" annotations (SQLCompiler.get_order_by()); rows of the
            # parts carry them, so the output names come from the first part.
            self.names = self.parts[0].build_plan().names
            return
        self.filter = FilterPlan(ec, query, compiler.where)
        self.select = [ec.compile(expression) for expression, _sql, _alias in select]
        self.having = ec.predicate(compiler.having) if compiler.having is not None else None
        uses_aggregates = (
            any(_contains_aggregate(expression) for expression, _sql, _alias in select)
            or compiler.having is not None
            or any(_contains_aggregate(order) for order, _info in order_by)
        )
        self.grouped = query.group_by is not None or uses_aggregates
        self.implicit_group = query.group_by is None and uses_aggregates
        self.group_by: list[Evaluator] = []
        if query.group_by is not None:
            expressions = group_by_expressions(compiler, select, order_by)
            self.group_by = [ec.compile(expression) for expression in expressions]

    # ------------------------------------------------------------------ run
    def run(self, context: ExecutionContext, outer: Scope | None) -> list[Output]:
        if self.combinator:
            rows = self._combine(context, outer)
            return self._finish([(row, self._named_scope(context, row, outer)) for row in rows])
        scopes = self.filter.scopes(context, outer)
        if self.grouped:
            scopes = self._group(context, scopes, outer)
        produced = [(tuple(value(scope) for value in self.select), scope) for scope in scopes]
        return self._finish(produced)

    def _finish(self, produced: list[tuple[Output, Scope]]) -> list[Output]:
        if self.order:
            directions = [(order.descending, order.nulls_first) for order in self.order]
            keyed = [
                (sort_key([order.evaluate(scope) for order in self.order], directions), row)
                for row, scope in produced
            ]
            keyed.sort(key=lambda item: item[0])
            rows = [row for _key, row in keyed]
        else:
            rows = [row for row, _scope in produced]
        if self.distinct and not self.combinator:
            rows = _unique(rows)
        if self.low or self.high is not None:
            rows = rows[self.low : self.high]
        return rows

    def _named_scope(self, context: ExecutionContext, row: Output, outer: Scope | None) -> Scope:
        named: dict[str, Any] = {}
        for names, value in zip(self.names, row, strict=False):
            for name in names:
                named.setdefault(name, value)
        return Scope(context, {}, outer=outer, named=named)

    def _group(
        self, context: ExecutionContext, scopes: list[Scope], outer: Scope | None
    ) -> list[Scope]:
        groups: dict[tuple[Any, ...], list[Scope]] = {}
        for scope in scopes:
            key = tuple(hashable(evaluate(scope)) for evaluate in self.group_by)
            groups.setdefault(key, []).append(scope)
        if not groups and self.implicit_group:
            groups[()] = []
        result = []
        for members in groups.values():
            rows = dict(members[0].rows) if members else dict.fromkeys(self.filter.aliases)
            group_scope = Scope(context, rows, outer=outer, group=members)
            if self.having is None or self.having(group_scope) is True:
                result.append(group_scope)
        return result

    def _combine(self, context: ExecutionContext, outer: Scope | None) -> list[Output]:
        results = []
        for part in self.parts:
            try:
                results.append(part.evaluate(context, outer))
            except EmptyResultSet:
                results.append([])  # an empty part contributes no rows
        if self.combinator == "union":
            combined = [row for rows in results for row in rows]
            return combined if self.combinator_all else _unique(combined)
        first, others = results[0], results[1:]
        other_keys = [{row_key(row) for row in rows} for rows in others]
        if self.combinator == "intersection":
            kept = [row for row in first if all(row_key(row) in keys for keys in other_keys)]
        elif self.combinator == "difference":
            kept = [row for row in first if not any(row_key(row) in keys for keys in other_keys)]
        else:  # pragma: no cover - defensive
            raise NotSupportedError(f"{self.combinator} is not supported.")
        return _unique(kept)


def _unique(rows: list[Output]) -> list[Output]:
    seen: set[tuple[Any, ...]] = set()
    result = []
    for row in rows:
        key = row_key(row)
        if key not in seen:
            seen.add(key)
            result.append(row)
    return result


def group_by_expressions(compiler: Any, select: list[Any], order_by: list[Any]) -> list[Any]:
    """The GROUP BY expressions, collected like ``SQLCompiler.get_group_by()`` does."""
    query = compiler.query
    expressions: list[Any] = []
    group_by_refs: set[str] = set()
    if query.group_by is not True:
        for expression in list(query.group_by or ()):
            if not hasattr(expression, "as_sql"):
                expression = query.resolve_ref(str(expression))
            if isinstance(expression, Ref):
                ref: Any = expression
                if ref.refs not in group_by_refs:
                    group_by_refs.add(ref.refs)
                    expressions.append(ref.source)
            else:
                expressions.append(expression)
    for expression, _sql, alias in select:
        if alias in group_by_refs:
            continue
        expressions.extend(expression.get_group_by_cols())
    if not compiler._meta_ordering:
        for expression, (_sql, _params, is_ref) in order_by:
            if not is_ref:
                expressions.extend(expression.get_group_by_cols())
    if compiler.having is not None:
        expressions.extend(compiler.having.get_group_by_cols())
    result = []
    seen: set[tuple[str, Any]] = set()
    for expression in expressions:
        try:
            sql, params = compiler.compile(expression)
        except (EmptyResultSet, FullResultSet):
            continue
        key = (sql, hashable(params))
        if key not in seen:
            seen.add(key)
            result.append(expression)
    return result
