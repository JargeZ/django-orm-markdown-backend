"""Evaluators for aggregate functions (docs/spec/06-queries.md QRY-006)."""

from __future__ import annotations

import datetime
import decimal
import functools
import math
import operator
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from django.db import NotSupportedError
from django.db.models import aggregates as agg
from django.db.models.expressions import OrderBy
from django.db.models.functions import Coalesce  # noqa: F401  (imported for registration order)

from django_markdown_backend.compat import optional
from django_markdown_backend.engine.expressions import Evaluator, ExpressionCompiler, handles
from django_markdown_backend.engine.values import hashable, is_null, sort_key

AggregateFilter = optional(agg, "AggregateFilter")

if TYPE_CHECKING:
    from django_markdown_backend.engine.scope import Scope


def _sum(values: Sequence[Any]) -> Any:
    if not values:
        return None
    if all(isinstance(v, datetime.timedelta) for v in values):
        return sum(values, datetime.timedelta())
    if any(isinstance(v, decimal.Decimal) for v in values):
        return sum(
            (
                decimal.Decimal(str(v)) if isinstance(v, float) else decimal.Decimal(v)
                for v in values
            ),
            decimal.Decimal(0),
        )
    return sum(values)


def _avg(values: Sequence[Any]) -> Any:
    if not values:
        return None
    total = _sum(values)
    if isinstance(total, datetime.timedelta):
        return total / len(values)
    if isinstance(total, decimal.Decimal):
        return total / len(values)
    return total / len(values)


def _variance(sample: bool) -> Callable[[Sequence[Any]], Any]:
    def compute(values: Sequence[Any]) -> Any:
        numbers = [float(v) for v in values]
        count = len(numbers) - (1 if sample else 0)
        if count <= 0:
            return None
        mean = sum(numbers) / len(numbers)
        return sum((x - mean) ** 2 for x in numbers) / count

    return compute


def _stddev(sample: bool) -> Callable[[Sequence[Any]], Any]:
    variance = _variance(sample)

    def compute(values: Sequence[Any]) -> Any:
        result = variance(values)
        return None if result is None else math.sqrt(result)

    return compute


def _members(scope: Scope) -> list[Scope]:
    if scope.group is None:
        raise NotSupportedError("Aggregate evaluated outside of a grouped query.")
    return scope.group


def _sources(expression: Any) -> list[Any]:
    # Aggregate.get_source_expressions() also returns the filter and order_by.
    return list(super(agg.Aggregate, expression).get_source_expressions())


def _prepare(ec: ExpressionCompiler, expression: Any) -> tuple[list[Evaluator], Evaluator | None]:
    raw_sources = _sources(expression)
    if getattr(expression, "distinct", False) and len(raw_sources) > 1:
        raise NotSupportedError(
            f"{expression.name} does not support distinct with multiple expressions on this "
            "database backend."
        )
    sources = [ec.compile(source) for source in raw_sources]
    condition = None
    if expression.filter is not None:
        # Django 6.0+ wraps the filter in AggregateFilter; 5.2 keeps the Q/WhereNode as is.
        wrapped = AggregateFilter is not None and isinstance(expression.filter, AggregateFilter)
        condition = ec.predicate(expression.filter.condition if wrapped else expression.filter)
    return sources, condition


def _collect(
    scope: Scope, source: Evaluator, condition: Evaluator | None, distinct: bool
) -> list[Any]:
    values = []
    seen = set()
    for member in _members(scope):
        if condition is not None and condition(member) is not True:
            continue
        value = source(member)
        if is_null(value):
            continue
        if distinct:
            key = hashable(value)
            if key in seen:
                continue
            seen.add(key)
        values.append(value)
    return values


@handles(agg.Count)
def _count(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    sources, condition = _prepare(ec, expression)
    distinct = expression.distinct
    (source,) = sources
    return lambda scope: len(_collect(scope, source, condition, distinct))


def _simple(
    compute: Callable[[Sequence[Any]], Any],
) -> Callable[[ExpressionCompiler, Any], Evaluator]:
    def handler(ec: ExpressionCompiler, expression: Any) -> Evaluator:
        sources, condition = _prepare(ec, expression)
        distinct = getattr(expression, "distinct", False)
        (source,) = sources
        return lambda scope: compute(_collect(scope, source, condition, distinct))

    return handler


handles(agg.Sum)(_simple(_sum))
handles(agg.Avg)(_simple(_avg))
handles(agg.Min)(_simple(lambda values: min(values) if values else None))
handles(agg.Max)(_simple(lambda values: max(values) if values else None))


@handles(agg.StdDev)
def _stddev_handler(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _simple(_stddev(expression.function == "STDDEV_SAMP"))(ec, expression)


@handles(agg.Variance)
def _variance_handler(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _simple(_variance(expression.function == "VAR_SAMP"))(ec, expression)


@handles(optional(agg, "StringAgg"))  # Django 6.0+
def _string_agg(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    sources, condition = _prepare(ec, expression)
    value_source, delimiter_source = sources[0], sources[-1]
    ordering: list[tuple[Evaluator, bool, bool | None]] = []
    if expression.order_by is not None:
        for order in expression.order_by.get_source_expressions():
            if isinstance(order, OrderBy):
                ordering.append((ec.compile(order.expression), order.descending, order.nulls_first))
            else:
                ordering.append((ec.compile(order), False, None))
    distinct = expression.distinct

    def evaluate(scope: Scope) -> Any:
        members = [m for m in _members(scope) if condition is None or condition(m) is True]
        if ordering:
            directions = [(descending, nulls_first) for _, descending, nulls_first in ordering]
            members.sort(key=lambda m: sort_key([ev(m) for ev, _, _ in ordering], directions))
        values: list[str] = []
        for member in members:
            value = value_source(member)
            if is_null(value):
                continue
            text = str(value)
            if distinct and text in values:
                continue
            values.append(text)
        if not values:
            return None
        delimiter = delimiter_source(scope if scope.group is None else _members(scope)[0])
        return str(delimiter).join(values)

    return evaluate


@handles(optional(agg, "StringAggDelimiter"))
def _string_agg_delimiter(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    (source,) = expression.get_source_expressions()
    return ec.compile(source)


@handles(optional(agg, "AnyValue"))  # Django 6.0+
def _any_value(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    sources, condition = _prepare(ec, expression)
    (source,) = sources

    def evaluate(scope: Scope) -> Any:
        values = _collect(scope, source, condition, False)
        return values[0] if values else None

    return evaluate


def _bits(operation: Callable[[int, int], int]) -> Callable[[Sequence[Any]], Any]:
    def compute(values: Sequence[Any]) -> Any:
        return functools.reduce(operation, (int(v) for v in values)) if values else None

    return compute


# Django 6.1+
handles(optional(agg, "BitAnd"))(_simple(_bits(operator.and_)))
handles(optional(agg, "BitOr"))(_simple(_bits(operator.or_)))
handles(optional(agg, "BitXor"))(_simple(_bits(operator.xor)))


@handles(agg.Aggregate)
def _unknown_aggregate(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    raise NotSupportedError(
        f"The {type(expression).__name__} aggregate is not supported by the markdown backend."
    )
