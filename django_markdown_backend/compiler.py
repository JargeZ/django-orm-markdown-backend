"""SQL compiler classes that execute queries with the engine instead of SQL.

``pre_sql_setup()`` of Django is reused as is (see
docs/references/orm-backends/django-compiler-internals.md); ``execute_sql()`` evaluates the
prepared query with :mod:`django_markdown_backend.engine`.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from django.core.exceptions import EmptyResultSet, FieldError, FullResultSet
from django.db import IntegrityError, NotSupportedError
from django.db.models.expressions import DatabaseDefault
from django.db.models.sql import compiler
from django.db.models.sql.constants import (
    CURSOR,
    GET_ITERATOR_CHUNK_SIZE,
    MULTI,
    NO_RESULTS,
    ROW_COUNT,
    SINGLE,
)
from django.db.models.sql.query import Query

from django_markdown_backend.engine.constant import evaluate_constant, evaluate_expression
from django_markdown_backend.engine.constraints import (
    ConstraintChecker,
    is_auto_pk,
    next_auto_value,
)
from django_markdown_backend.engine.expressions import ExpressionCompiler, constant
from django_markdown_backend.engine.plan import FilterPlan, SelectPlan
from django_markdown_backend.engine.scope import ExecutionContext, Scope
from django_markdown_backend.engine.values import hashable, null_to_none
from django_markdown_backend.storage.codec import Row, coerce_value, column_of

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper

Output = tuple[Any, ...]


def _empty_result(result_type: str) -> Any:
    if result_type == MULTI:
        return iter([])
    if result_type == ROW_COUNT:
        return 0
    return None


def describe_sql(compiler: Any) -> str:
    """The SQL text Django built for ``compiler`` (for the query log only)."""
    built = compiler.as_sql()
    parts = built if isinstance(built, list) else [built]
    texts = []
    for sql, params in parts:
        try:
            texts.append(sql % tuple(repr(p) for p in params))
        except (TypeError, ValueError):
            texts.append(sql)
    return "; ".join(texts)


class SQLCompiler(compiler.SQLCompiler):
    connection: DatabaseWrapper
    # Parts of Query/SQLCompiler used here are not described by django-stubs.
    query: Any
    where: Any
    having: Any
    qualify: Any
    elide_empty: bool
    col_count: int
    _meta_ordering: Any

    _plan: SelectPlan | None = None
    _setup: Any = None

    def pre_sql_setup(self, with_col_aliases: bool = False) -> Any:
        # Both the plan and the (logged) SQL text need the setup; doing it twice would
        # count table aliases twice in the caller's Query.
        if self._setup is None:
            self._setup = super().pre_sql_setup(with_col_aliases=with_col_aliases)
        return self._setup

    # ------------------------------------------------------------------ SQL text
    def compile(self, node: Any) -> tuple[str, Any]:
        """Build (never executed) SQL text; fall back to a placeholder when a node has none."""
        try:
            result: tuple[str, Any] = super().compile(node)
            return result
        except (EmptyResultSet, FullResultSet):
            raise
        except Exception:
            return f"/*{type(node).__name__}#{id(node)}*/", []

    # ------------------------------------------------------------------ evaluation
    def build_plan(self) -> SelectPlan:
        if self._plan is None:
            extra_select, order_by, _group_by = self.pre_sql_setup()
            self._plan = SelectPlan(self, extra_select, order_by)
        return self._plan

    def prepare_plan(self) -> None:
        """Resolve the query without touching the database (FieldError & co. surface here)."""
        self.build_plan()

    def evaluate(self, context: ExecutionContext, outer: Scope | None = None) -> list[Output]:
        """Rows of this query (raw database values, extra select columns included)."""
        return self.build_plan().run(context, outer)

    def execute_sql(
        self,
        result_type: str | None = MULTI,
        chunked_fetch: bool = False,
        chunk_size: int = GET_ITERATOR_CHUNK_SIZE,
    ) -> Any:
        result_type = result_type or NO_RESULTS
        if result_type == CURSOR:
            raise NotSupportedError("Cursors are not supported by the markdown backend.")
        # Errors in the query itself (FieldError, ...) come before any database access,
        # like in SQL backends where as_sql() runs before a cursor is opened.
        # Like SQLCompiler.as_sql(): setting the query up must not leave extra alias
        # references in the caller's Query (combining it later would see phantom joins).
        refcounts_before = self.query.alias_refcount.copy()
        try:
            try:
                self.prepare_plan()
            except EmptyResultSet:
                return _empty_result(result_type)
            try:
                # The SQL text is built like in SQL backends: EmptyResultSet means Django
                # would not run the query at all (and would not log one).
                sql = describe_sql(self)
            except EmptyResultSet:
                return _empty_result(result_type)
            except Exception as exc:  # the engine reports its own errors; text is for the log
                sql = f"/* {type(exc).__name__} */"
        finally:
            self.query.reset_refcounts(refcounts_before)
        self.connection.begin_statement()
        started = time.monotonic()
        with self.connection.wrap_database_errors, self.connection.session.reading():
            try:
                rows = self.evaluate(ExecutionContext(self.connection))
            except EmptyResultSet:
                return _empty_result(result_type)
        self.connection.record_query(lambda: sql, started)
        width = self.col_count
        rows = [row[:width] for row in rows]
        if result_type == ROW_COUNT:
            return len(rows)
        if result_type == SINGLE:
            return rows[0] if rows else None
        if result_type == NO_RESULTS:
            return None
        return [rows]

    def has_results(self) -> bool:
        return bool(self.execute_sql(SINGLE))

    def explain_query(self) -> Iterator[str]:
        plan = self.build_plan()
        label = self.query.model._meta.label if self.query.model else "-"
        yield f"markdown backend plan for {label}"
        if not plan.combinator:
            for source in plan.filter.sources:
                kind = "scan" if source.join is None else f"{source.join.join_type} join"
                table = source.model._meta.db_table if source.model else "-"
                yield f"  {kind} {source.alias} ({table})"
            yield f"  where: {'yes' if plan.filter.where else 'no'}; grouped: {plan.grouped}"
        else:
            yield f"  {plan.combinator} of {len(plan.parts)} queries"
        yield f"  order terms: {len(plan.order)}; distinct: {plan.distinct}"


class SQLInsertCompiler(compiler.SQLInsertCompiler, SQLCompiler):
    query: Any

    def _value(self, field: Any, obj: Any) -> Any:
        value = self.pre_save_val(field, obj)
        if isinstance(value, DatabaseDefault):
            return evaluate_constant(field.db_default, field, self.connection)
        value = self.prepare_value(field, value)
        if hasattr(value, "resolve_expression"):
            return coerce_value(field, null_to_none(evaluate_expression(value, self.connection)))
        return value

    def execute_sql(self, returning_fields: Any = None) -> list[Output]:  # type: ignore[override]
        self.returning_fields = returning_fields  # used by as_sql() for the query log
        connection = self.connection
        opts = self.query.get_meta()
        model = self.query.model
        # Values are prepared before any database access, like as_sql() of SQL backends: a
        # TypeError for a bad value comes before the broken-transaction check.
        with connection.wrap_database_errors:
            prepared = [
                {column_of(f): self._value(f, obj) for f in self.query.fields}
                for obj in self.query.objs
            ]
        connection.begin_statement()
        with (
            connection.wrap_database_errors,
            connection.logged(lambda: describe_sql(self)),
            connection.session.writing(),
        ):
            context = ExecutionContext(connection)
            codec = context.codec(model)
            existing = context.rows(model)
            checker = ConstraintChecker(connection, model)
            pk_column = column_of(codec.pk)
            taken = {hashable(row[pk_column]) for row in existing}
            new_rows: list[Row] = []
            for row in prepared:
                for field in opts.local_concrete_fields:
                    column = column_of(field)
                    if column in row or field.generated:
                        continue
                    if field.has_db_default():
                        row[column] = evaluate_constant(field.db_default, field, connection)
                    else:
                        row[column] = None
                if row.get(pk_column) is None:
                    if not is_auto_pk(model):
                        raise IntegrityError(
                            f"NOT NULL constraint failed: {opts.db_table}.{pk_column}"
                        )
                    row[pk_column] = next_auto_value([*existing, *new_rows], pk_column)
                if hashable(row[pk_column]) in taken:
                    raise IntegrityError(f"UNIQUE constraint failed: {opts.db_table}.{pk_column}")
                taken.add(hashable(row[pk_column]))
                checker.check_row(row)
                new_rows.append(row)
            checker.check_unique([*existing, *new_rows], new_rows)
            connection.tables().insert(codec, new_rows)
        if not returning_fields:
            return []
        rows: list[Any] = [
            tuple(row.get(column_of(f)) for f in returning_fields) for row in new_rows
        ]
        columns = [field.get_col(opts.db_table) for field in returning_fields]
        converters = self.get_converters(columns)
        if converters:
            rows = list(self.apply_converters(rows, converters))
        return [tuple(row) for row in rows]


class SQLDeleteCompiler(compiler.SQLDeleteCompiler, SQLCompiler):
    query: Any

    def _target_query(self) -> Query:
        """The query selecting rows to delete, built like ``SQLDeleteCompiler.as_sql()``."""
        if self.single_alias and not self.contains_self_reference_subquery:
            query: Query = self.query
            return query
        inner = self.query.clone()
        inner.__class__ = Query
        inner.clear_select_clause()
        pk = self.query.model._meta.pk
        inner.select = [pk.get_col(self.query.get_initial_alias())]
        outer = Query(self.query.model)
        outer.add_filter("pk__in", inner)  # type: ignore[arg-type]
        return outer

    def execute_sql(self, result_type: str | None = MULTI) -> Any:  # type: ignore[override]
        connection = self.connection
        model = self.query.model
        try:
            sql = describe_sql(self)
        except EmptyResultSet:
            return 0  # nothing to delete: SQL backends run no query either
        except Exception as exc:
            sql = f"/* {type(exc).__name__} */"
        connection.begin_statement()
        with (
            connection.wrap_database_errors,
            connection.logged(lambda: sql),
            connection.session.writing(),
        ):
            query = self._target_query()
            query.get_initial_alias()
            context = ExecutionContext(connection)
            codec = context.codec(model)
            plan = FilterPlan(ExpressionCompiler(self), query, query.where)
            alias = plan.base_alias()
            assert alias is not None
            pk_column = column_of(codec.pk)
            keys = []
            for scope in plan.scopes(context, None):
                row = scope.rows[alias]
                assert row is not None
                keys.append(codec.key_for(row[pk_column]))
            connection.tables().delete(codec, keys)
        return len(keys)


class SQLUpdateCompiler(compiler.SQLUpdateCompiler, SQLCompiler):  # type: ignore[misc]
    query: Any

    def execute_sql(self, result_type: str | None) -> Any:  # type: ignore[override]
        with self.connection.wrap_database_errors:
            self.pre_sql_setup()
            self._prepared = (
                self._assignments(ExpressionCompiler(self)) if self.query.values else []
            )
        self.connection.begin_statement()
        with self.connection.wrap_database_errors, self.connection.session.writing():
            started = time.monotonic()
            row_count = self._update()
            if row_count is not None:
                self.connection.record_query(lambda: describe_sql(self), started)
            is_empty = row_count is None
            row_count = row_count or 0
            for query in self.query.get_related_updates():
                aux_row_count = query.get_compiler(self.using).execute_sql(result_type)
                if is_empty and aux_row_count:
                    row_count = aux_row_count
                    is_empty = False
        return row_count

    def _assignments(self, ec: ExpressionCompiler) -> list[tuple[Any, Any, bool]]:
        assignments = []
        for field, _model, value in self.query.values:
            if hasattr(value, "resolve_expression"):
                resolved = value.resolve_expression(self.query, allow_joins=False, for_save=True)
                if resolved.contains_aggregate:
                    raise FieldError(
                        "Aggregate functions are not allowed in this query "
                        f"({field.name}={value!r})."
                    )
                if resolved.contains_over_clause:
                    raise FieldError(
                        "Window expressions are not allowed in this query "
                        f"({field.name}={value!r})."
                    )
                # Like SQLUpdateCompiler.as_sql(): the field still prepares the expression
                # (JSONField turns Value(None, JSONField()) into JSON null).
                prepared_expression = field.get_db_prep_save(resolved, connection=self.connection)
                if hasattr(prepared_expression, "resolve_expression"):
                    assignments.append((field, ec.compile(prepared_expression), True))
                else:
                    assignments.append((field, constant(prepared_expression), False))
                continue
            if hasattr(value, "prepare_database_save"):
                if field.remote_field:
                    value = value.prepare_database_save(field)
                else:
                    raise TypeError(
                        f"Tried to update field {field} with a model instance, {value!r}. "
                        f"Use a value compatible with {field.__class__.__name__}."
                    )
            prepared = field.get_db_prep_save(value, connection=self.connection)
            assignments.append((field, constant(prepared), False))
        return assignments

    _prepared: list[tuple[Any, Any, bool]] = []

    def _update(self) -> int | None:
        if not self.query.values:
            return None
        connection = self.connection
        model = self.query.model
        context = ExecutionContext(connection)
        codec = context.codec(model)
        ec = ExpressionCompiler(self)
        assignments = self._prepared
        self.query.get_initial_alias()
        plan = FilterPlan(ec, self.query, self.query.where)
        alias = plan.base_alias()
        assert alias is not None
        scopes = plan.scopes(context, None)
        checker = ConstraintChecker(connection, model)
        pk = column_of(codec.pk)
        replaced: dict[Any, Row] = {}
        changes: list[tuple[Row, Row]] = []
        for scope in scopes:
            row = scope.rows[alias]
            assert row is not None
            if hashable(row[pk]) in replaced:
                continue
            new_row = dict(row)
            for field, evaluate, is_expression in assignments:
                value = evaluate(scope)
                if is_expression:
                    value = coerce_value(field, null_to_none(value))
                new_row[column_of(field)] = value
            checker.check_row(new_row)
            replaced[hashable(row[pk])] = new_row
            changes.append((row, new_row))
        if not changes:
            return 0
        after = [replaced.get(hashable(row[pk]), row) for row in context.rows(model)]
        checker.check_unique(after, [new for _old, new in changes])
        taken = {hashable(row[pk]) for row in after}
        if len(taken) != len(after):
            raise IntegrityError(f"UNIQUE constraint failed: {codec.table}.{pk}")
        documents = connection.tables().documents_by_key(
            codec, [codec.key_for(old[pk]) for old, _new in changes], with_body=True
        )
        connection.tables().update(
            codec, [(new, documents[codec.key_for(old[pk])]) for old, new in changes]
        )
        return len(changes)


class SQLAggregateCompiler(compiler.SQLAggregateCompiler, SQLCompiler):
    query: Any

    def evaluate(self, context: ExecutionContext, outer: Scope | None = None) -> list[Output]:
        inner = self.query.inner_query.get_compiler(
            connection=self.connection, elide_empty=self.elide_empty
        )
        inner_plan = inner.build_plan()
        members = []
        for row in inner_plan.run(context, outer):
            named: dict[str, Any] = {}
            for names, value in zip(inner_plan.names, row, strict=False):
                for name in names:
                    named.setdefault(name, value)
            members.append(Scope(context, {}, outer=outer, named=named))
        group = Scope(context, {}, outer=outer, group=members)
        ec = ExpressionCompiler(self)
        annotations = list(self.query.annotation_select.values())
        self.col_count = len(annotations)
        return [tuple(ec.compile(annotation)(group) for annotation in annotations)]

    def prepare_plan(self) -> None:
        self.query.inner_query.get_compiler(
            connection=self.connection, elide_empty=self.elide_empty
        ).prepare_plan()

    def build_plan(self) -> SelectPlan:  # pragma: no cover - not used for aggregates
        raise NotSupportedError("Aggregate queries have no select plan.")
