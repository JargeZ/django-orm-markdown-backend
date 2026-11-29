"""Compilation of resolved Django expressions into Python evaluators.

An evaluator is a callable ``(Scope) -> value``. Predicates return ``True``, ``False`` or
``None`` (SQL UNKNOWN). Handlers are registered per expression class and found through the
class MRO, so subclasses (``IntegerFieldExact``, ``RelatedIn``, ...) reuse their base handler.
See docs/spec/06-queries.md.
"""

from __future__ import annotations

import datetime
import decimal
import json
import operator
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from django.db import DataError, NotSupportedError
from django.db.models import JSONField, expressions, lookups
from django.db.models.expressions import (
    Case,
    Col,
    ColPairs,
    CombinedExpression,
    DatabaseDefault,
    Exists,
    ExpressionList,
    ExpressionWrapper,
    NegatedExpression,
    OrderBy,
    RawSQL,
    Ref,
    ResolvedOuterRef,
    Star,
    Subquery,
    Value,
    When,
    Window,
)
from django.db.models.fields import json as json_fields
from django.db.models.fields import tuple_lookups
from django.db.models.sql.compiler import PositionRef
from django.db.models.sql.query import Query
from django.db.models.sql.where import AND, OR, XOR, ExtraWhere, NothingNode, WhereNode

from django_markdown_backend.compat import optional, warn_json_null_exact
from django_markdown_backend.engine.values import (
    MISSING,
    Truth,
    and3,
    as_text,
    compare3,
    equal3,
    hashable,
    is_null,
    not3,
    null_to_none,
    or3,
    truth,
    xor3,
)
from django_markdown_backend.storage.codec import JSON_NULL

if TYPE_CHECKING:
    from django_markdown_backend.compiler import SQLCompiler
    from django_markdown_backend.engine.scope import Scope

Evaluator = Callable[["Scope"], Any]
Handler = Callable[["ExpressionCompiler", Any], Evaluator]
H = TypeVar("H", bound=Handler)

_HANDLERS: dict[type, Handler] = {}


def handles(*classes: type | None) -> Callable[[H], H]:
    """Register a handler; ``None`` stands for a class this Django version lacks."""

    def register(handler: H) -> H:
        for cls in classes:
            if cls is not None:
                _HANDLERS[cls] = handler
        return handler

    return register


def constant(value: Any) -> Evaluator:
    return lambda scope: value


class ExpressionCompiler:
    """Turns expressions of one query into evaluators."""

    def __init__(self, compiler: SQLCompiler) -> None:
        self.compiler = compiler
        self.connection = compiler.connection

    def compile(self, expression: Any) -> Evaluator:
        if expression is None:
            return constant(None)
        for cls in type(expression).__mro__:
            handler = _HANDLERS.get(cls)
            if handler is not None:
                return handler(self, expression)
        for fallback in FALLBACKS:
            evaluator = fallback(self, expression)
            if evaluator is not None:
                return evaluator
        raise NotSupportedError(
            f"{type(expression).__name__} expressions are not supported by the markdown backend."
        )

    def predicate(self, expression: Any) -> Evaluator:
        evaluate = self.compile(expression)
        return lambda scope: truth(evaluate(scope))

    def prepare(self, field: Any, value: Any) -> Any:
        """Prepare a literal like ``Value.as_sql`` does."""
        if field is None or value is None:
            return value
        return field.get_db_prep_value(value, connection=self.connection)


# ---------------------------------------------------------------------- basics


# Compilers tried, in order, for expressions without a registered handler.
FALLBACKS: list[Callable[[ExpressionCompiler, Any], Evaluator | None]] = []


@handles(Col)
def _col(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    alias: str = expression.alias or expression.target.model._meta.db_table
    column: str = expression.target.column
    return lambda scope: scope.column(alias, column)


@handles(Value)
def _value(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    value = expression.value
    output_field = expression._output_field_or_none
    # Value(None, JSONField()) is SQL NULL here; it is JSON null only when given as a field's
    # value (JSONField.get_db_prep_save() unwraps it before the compiler sees it).
    if output_field is not None and value is not None:
        if getattr(expression, "for_save", False):
            value = output_field.get_db_prep_save(value, connection=ec.connection)
        else:
            value = output_field.get_db_prep_value(value, connection=ec.connection)
    return constant(value)


@handles(optional(expressions, "JSONNull"))  # Django 6.1+
def _json_null(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return constant(JSON_NULL)


@handles(Star)
def _star(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return constant(1)


@handles(Ref)
def _ref(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    source = ec.compile(expression.source)
    names: list[str] = []
    if isinstance(expression, PositionRef):
        names.append(f"#{getattr(expression, 'ordinal')}")  # noqa: B009 - not in stubs
    if expression.refs:
        names.append(expression.refs)

    def evaluate(scope: Scope) -> Any:
        for name in names:
            found, value = scope.name(name)
            if found:
                return value
        return source(scope)

    return evaluate


@handles(ExpressionWrapper)
def _wrapper(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return ec.compile(expression.expression)


@handles(NegatedExpression)
def _negated(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    inner = ec.compile(expression.expression)
    return lambda scope: not3(truth(inner(scope)))


@handles(DatabaseDefault)
def _database_default(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return ec.compile(expression.expression)


@handles(OrderBy)
def _order_by(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return ec.compile(expression.expression)


@handles(ExpressionList)
def _expression_list(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    parts = [ec.compile(e) for e in expression.get_source_expressions()]
    return lambda scope: tuple(part(scope) for part in parts)


_COLUMN_SQL = re.compile(r'^"([^"]+)"\."([^"]+)"$')


@handles(RawSQL, ExtraWhere)
def _raw(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    # Django's many-to-many prefetch selects the through table column with
    # extra(select={...: '"table"."column"'}); that one form is a plain column reference.
    sql = getattr(expression, "sql", None)
    match = _COLUMN_SQL.match(sql) if isinstance(sql, str) else None
    if match is not None and not getattr(expression, "params", ()):
        alias, column = match.groups()
        return lambda scope: scope.column(alias, column)
    raise NotSupportedError("Raw SQL (RawSQL, extra()) is not supported by the markdown backend.")


@handles(Window)
def _window(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    raise NotSupportedError("Window functions are not supported by the markdown backend.")


@handles(ColPairs)
def _col_pairs(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    """Several columns at once (multi-column relations, Django's tuple lookups)."""
    parts = [ec.compile(col) for col in expression.get_cols()]
    return lambda scope: tuple(part(scope) for part in parts)


def _tuple_rhs(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    """Right-hand side of a tuple lookup as a tuple (or list of tuples for ``in``)."""
    rhs = lookup.rhs
    if isinstance(rhs, Query):
        rows = _subquery_rows(ec, rhs)
        return lambda scope: [tuple(row) for row in rows(scope)]
    if hasattr(rhs, "resolve_expression"):
        return ec.compile(rhs)
    fields = [col.output_field for col in lookup.lhs.get_cols()]

    def prepare(values: Any) -> tuple[Any, ...]:
        return tuple(
            None if value is None else field.get_db_prep_value(value, ec.connection)
            for field, value in zip(fields, values, strict=True)
        )

    if isinstance(lookup, lookups.In):
        prepared = [prepare(values) for values in rhs]
        return constant(prepared)
    return constant(prepare(rhs))


def _tuple_lookup(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    lhs = ec.compile(lookup.lhs)
    rhs = _tuple_rhs(ec, lookup)
    if isinstance(lookup, lookups.IsNull):
        wanted = bool(lookup.rhs)
        # (a, b) IS NULL: any column is NULL (Django's TupleIsNull semantics).
        return lambda scope: any(is_null(v) for v in lhs(scope)) == wanted
    if isinstance(lookup, lookups.In):

        def member(scope: Scope) -> Truth:
            left = lhs(scope)
            if any(is_null(v) for v in left):
                return None
            key = tuple(hashable(v) for v in left)
            return any(key == tuple(hashable(v) for v in right) for right in rhs(scope))

        return member
    compare = {
        lookups.Exact: operator.eq,
        lookups.GreaterThan: operator.gt,
        lookups.GreaterThanOrEqual: operator.ge,
        lookups.LessThan: operator.lt,
        lookups.LessThanOrEqual: operator.le,
    }
    op = next(fn for cls, fn in compare.items() if isinstance(lookup, cls))

    def evaluate(scope: Scope) -> Truth:
        left, right = lhs(scope), rhs(scope)
        if any(is_null(v) for v in (*left, *right)):
            return None
        return bool(op(tuple(left), tuple(right)))

    return evaluate


handles(
    tuple_lookups.TupleExact,
    tuple_lookups.TupleIn,
    tuple_lookups.TupleIsNull,
    tuple_lookups.TupleGreaterThan,
    tuple_lookups.TupleGreaterThanOrEqual,
    tuple_lookups.TupleLessThan,
    tuple_lookups.TupleLessThanOrEqual,
)(_tuple_lookup)


@handles(ResolvedOuterRef)
def _outer_ref(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    raise ValueError(
        "This queryset contains a reference to an outer query and may only be used in a subquery."
    )


# ---------------------------------------------------------------------- WHERE


@handles(WhereNode)
def _where(ec: ExpressionCompiler, node: Any) -> Evaluator:
    children = [ec.predicate(child) for child in node.children]
    combine = {AND: and3, OR: or3, XOR: xor3}[node.connector]
    negated = node.negated

    def evaluate(scope: Scope) -> Truth:
        result: Truth = combine(child(scope) for child in children) if children else True
        return not3(result) if negated else result

    return evaluate


@handles(NothingNode)
def _nothing(ec: ExpressionCompiler, node: Any) -> Evaluator:
    return constant(False)


# ---------------------------------------------------------------------- CASE


@handles(When)
def _when(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return ec.compile(expression.result)


@handles(Case)
def _case(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    branches = [(ec.predicate(w.condition), ec.compile(w.result)) for w in expression.cases]
    default = ec.compile(expression.default)

    def evaluate(scope: Scope) -> Any:
        for condition, result in branches:
            if condition(scope) is True:
                return result(scope)
        return default(scope)

    return evaluate


# ---------------------------------------------------------------------- arithmetic


def _div(a: Any, b: Any) -> Any:
    if b == 0:
        raise DataError("division by zero")
    if isinstance(a, int) and isinstance(b, int) and not isinstance(a | b, bool):
        quotient = abs(a) // abs(b)
        return quotient if (a >= 0) == (b >= 0) else -quotient
    return a / b


def _mod(a: Any, b: Any) -> Any:
    if b == 0:
        raise DataError("division by zero")
    if isinstance(a, int) and isinstance(b, int):
        remainder = abs(a) % abs(b)
        return remainder if a >= 0 else -remainder
    if isinstance(a, decimal.Decimal) or isinstance(b, decimal.Decimal):
        return decimal.Decimal(a) % decimal.Decimal(b)
    import math

    return math.fmod(a, b)


def _add(a: Any, b: Any) -> Any:
    if isinstance(a, datetime.time) and isinstance(b, datetime.timedelta):
        base = datetime.datetime.combine(datetime.date(2000, 1, 1), a)
        return (base + b).time()
    if isinstance(b, datetime.time) and isinstance(a, datetime.timedelta):
        return _add(b, a)
    return a + b


def _sub(a: Any, b: Any) -> Any:
    if isinstance(a, datetime.time) and isinstance(b, datetime.timedelta):
        base = datetime.datetime.combine(datetime.date(2000, 1, 1), a)
        return (base - b).time()
    if isinstance(a, datetime.time) and isinstance(b, datetime.time):
        day = datetime.date(2000, 1, 1)
        return datetime.datetime.combine(day, a) - datetime.datetime.combine(day, b)
    if isinstance(a, datetime.datetime) and type(b) is datetime.date:
        b = datetime.datetime.combine(b, datetime.time())
    return a - b


_CONNECTORS: dict[str, Callable[[Any, Any], Any]] = {
    "+": _add,
    "-": _sub,
    "*": operator.mul,
    "/": _div,
    "^": operator.pow,
    "%%": _mod,
    "%": _mod,
    "&": operator.and_,
    "|": operator.or_,
    "<<": operator.lshift,
    ">>": operator.rshift,
    "#": operator.xor,
}


def _numeric_pair(a: Any, b: Any) -> tuple[Any, Any]:
    # timedelta arithmetic takes int/float factors only
    if isinstance(a, datetime.timedelta) and isinstance(b, decimal.Decimal):
        return a, float(b)
    if isinstance(b, datetime.timedelta) and isinstance(a, decimal.Decimal):
        return float(a), b
    if isinstance(a, decimal.Decimal) and isinstance(b, float):
        return a, decimal.Decimal(repr(b))
    if isinstance(a, float) and isinstance(b, decimal.Decimal):
        return decimal.Decimal(repr(a)), b
    return a, b


@handles(CombinedExpression)
def _combined(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    lhs = ec.compile(expression.lhs)
    rhs = ec.compile(expression.rhs)
    try:
        apply = _CONNECTORS[expression.connector]
    except KeyError:
        raise NotSupportedError(f"Operator {expression.connector!r} is not supported.") from None

    def evaluate(scope: Scope) -> Any:
        a, b = lhs(scope), rhs(scope)
        if is_null(a) or is_null(b):
            return None
        a, b = _numeric_pair(a, b)
        try:
            return apply(a, b)
        except (TypeError, OverflowError, decimal.InvalidOperation) as exc:
            raise DataError(f"Cannot compute {a!r} {expression.connector} {b!r}: {exc}") from exc

    return evaluate


# ---------------------------------------------------------------------- subqueries


def _subquery_rows(
    ec: ExpressionCompiler, query: Query
) -> Callable[[Scope], list[tuple[Any, ...]]]:
    """Rows of a subquery; computed once when the subquery is not correlated (QRY-012)."""
    from django_markdown_backend.engine.plan import is_correlated

    elide_empty: bool = getattr(ec.compiler, "elide_empty", True)
    compiler: Any = query.get_compiler(connection=ec.connection, elide_empty=elide_empty)
    correlated = is_correlated(query)
    cache: dict[int, list[tuple[Any, ...]]] = {}

    def rows(scope: Scope) -> list[tuple[Any, ...]]:
        if not correlated:
            key = id(scope.context)
            if key not in cache:
                cache.clear()
                cache[key] = list(compiler.evaluate(scope.context, outer=None))
            return cache[key]
        result: list[tuple[Any, ...]] = compiler.evaluate(scope.context, outer=scope)
        return result

    return rows


def _query_values(ec: ExpressionCompiler, query: Query) -> Evaluator:
    """The first column of a subquery as a list (``x__in=queryset``)."""
    rows = _subquery_rows(ec, query)
    memo: list[Any] = [None, None]

    def evaluate(scope: Scope) -> list[Any]:
        result = rows(scope)
        if memo[0] is not result:
            memo[0], memo[1] = result, [row[0] for row in result]
        values: list[Any] = memo[1]
        return values

    return evaluate


@handles(Query)
def _query(ec: ExpressionCompiler, query: Any) -> Evaluator:
    """A query used as an expression is a scalar subquery (first column of the first row)."""
    rows = _subquery_rows(ec, query)

    def evaluate(scope: Scope) -> Any:
        result = rows(scope)
        return result[0][0] if result else None

    return evaluate


@handles(Subquery)
def _subquery(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    rows = _subquery_rows(ec, expression.query)

    def evaluate(scope: Scope) -> Any:
        result = rows(scope)
        return result[0][0] if result else None

    return evaluate


@handles(Exists)
def _exists(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    rows = _subquery_rows(ec, expression.query)
    negated = getattr(expression, "negated", False)
    return lambda scope: bool(rows(scope)) != negated


# ---------------------------------------------------------------------- lookups


def _rhs_evaluator(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    """The right-hand side of a lookup, prepared like ``Lookup.process_rhs`` does."""
    rhs = lookup.rhs
    if getattr(lookup, "bilateral_transforms", None) and not isinstance(rhs, Query):
        # Bilateral transforms apply to the right-hand side too (Lookup.process_rhs()).
        def transformed(value: Any) -> Evaluator:
            if not hasattr(value, "resolve_expression"):
                value = Value(value, output_field=lookup.lhs.output_field)
            return ec.compile(lookup.apply_bilateral_transforms(value))

        if getattr(lookup, "get_db_prep_lookup_value_is_iterable", False):
            parts = [transformed(v) for v in rhs]
            return lambda scope: [part(scope) for part in parts]
        return transformed(rhs)
    if isinstance(lookup, lookups.In):
        if isinstance(rhs, Query):
            return _query_values(ec, rhs)
        if isinstance(rhs, Subquery):  # Django 5.2 keeps x__in=Subquery(...) as is
            return _query_values(ec, rhs.query)
    if hasattr(rhs, "resolve_expression"):
        return ec.compile(rhs)
    if getattr(lookup, "get_db_prep_lookup_value_is_iterable", False):
        values = list(rhs)
        if any(hasattr(v, "resolve_expression") for v in values):
            parts = [ec.compile(v) for v in values]
            return lambda scope: [part(scope) for part in parts]
        _sql, params = lookup.get_db_prep_lookup(values, ec.connection)
        return constant(list(params))
    if rhs is None:
        return constant(None)
    _sql, params = lookup.get_db_prep_lookup(rhs, ec.connection)
    return constant(params[0] if params else None)


def _casefold(value: Any) -> str | None:
    text = as_text(value)
    return None if text is None else text.casefold()


def _pattern(
    test: Callable[[str, str], bool], fold: bool, uuid_text: bool = False
) -> Callable[[Any, Any], Truth]:
    def apply(lhs: Any, rhs: Any) -> Truth:
        if is_null(lhs) or is_null(rhs):
            return None
        # UUIDs are stored in their hyphenated form (has_native_uuid_field): text lookups see
        # "550e8400-e29b-...", like the cast to text of a native UUID column in PostgreSQL.
        left = str(lhs) if uuid_text and hasattr(lhs, "hex") else as_text(lhs)
        right = as_text(rhs)
        assert left is not None and right is not None
        if fold:
            left, right = left.casefold(), right.casefold()
        return test(left, right)

    return apply


def _in(lhs: Any, rhs: Any) -> Truth:
    if is_null(lhs):
        return None
    values = [v for v in (rhs or []) if not is_null(v)]
    if not values:
        return False
    return any(equal3(lhs, v) for v in values)


def _range(lhs: Any, rhs: Any) -> Truth:
    low, high = rhs
    return and3([compare3(lhs, low, operator.ge), compare3(lhs, high, operator.le)])


def _regex(flags: int) -> Callable[[Any, Any], Truth]:
    def apply(lhs: Any, rhs: Any) -> Truth:
        if is_null(lhs) or is_null(rhs):
            return None
        text, pattern = as_text(lhs), as_text(rhs)
        assert text is not None and pattern is not None
        try:
            return re.search(pattern, text, flags) is not None
        except re.error as exc:
            raise DataError(f"Invalid regular expression {pattern!r}: {exc}") from exc

    return apply


_LOOKUP_OPERATORS: dict[str, Callable[[Any, Any], Truth]] = {
    "exact": equal3,
    "iexact": lambda a, b: equal3(_casefold(a), _casefold(b)),
    "gt": lambda a, b: compare3(a, b, operator.gt),
    "gte": lambda a, b: compare3(a, b, operator.ge),
    "lt": lambda a, b: compare3(a, b, operator.lt),
    "lte": lambda a, b: compare3(a, b, operator.le),
    "in": _in,
    "range": _range,
    "contains": _pattern(lambda s, p: p in s, fold=False),
    "icontains": _pattern(lambda s, p: p in s, fold=True),
    "startswith": _pattern(str.startswith, fold=False),
    "istartswith": _pattern(str.startswith, fold=True),
    "endswith": _pattern(str.endswith, fold=False),
    "iendswith": _pattern(str.endswith, fold=True),
    "regex": _regex(0),
    "iregex": _regex(re.IGNORECASE),
}


@handles(lookups.Lookup)
def _lookup(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    name: str = lookup.lookup_name or ""
    if isinstance(lookup.lhs, ColPairs) or type(lookup.lhs).__name__ == "MultiColSource":
        raise NotSupportedError("Lookups on composite fields are not supported.")
    apply = _LOOKUP_OPERATORS.get(name)
    if apply is None:
        raise NotSupportedError(
            f"The {name!r} lookup ({type(lookup).__name__}) is not supported by the markdown "
            "backend."
        )
    if isinstance(lookup, lookups.UUIDTextMixin):
        fold = name.startswith("i")
        tests: dict[str, Callable[[str, str], bool]] = {
            "exact": operator.eq,
            "contains": operator.contains,
            "startswith": str.startswith,
            "endswith": str.endswith,
        }
        apply = _pattern(tests[name.removeprefix("i")], fold=fold, uuid_text=True)
    lhs = ec.compile(lookup.lhs)
    rhs = _rhs_evaluator(ec, lookup)
    return lambda scope: apply(lhs(scope), rhs(scope))


def _json_key(value: Any) -> Any:
    """Membership key of a JSON value: [] is not {}, true is not 1, 1 is 1.0."""

    def normal(item: Any) -> Any:
        if isinstance(item, float) and item.is_integer():
            return int(item)
        if isinstance(item, dict):
            return {key: normal(v) for key, v in item.items()}
        if isinstance(item, list):
            return [normal(v) for v in item]
        return item

    if value is JSON_NULL:
        return "null"
    return json.dumps(normal(value), sort_keys=True, default=str)


@handles(lookups.In)
def _in_lookup(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    db_rhs = getattr(lookup.rhs, "_db", None)
    if db_rhs is not None and db_rhs != ec.connection.alias:
        raise ValueError(
            "Subqueries aren't allowed across different databases. Force the inner query to "
            "be evaluated using `list(inner_query)`."
        )
    if type(lookup.lhs).__name__ == "MultiColSource":
        raise NotSupportedError("Lookups on composite fields are not supported.")
    lhs = ec.compile(lookup.lhs)
    rhs = _rhs_evaluator(ec, lookup)
    if isinstance(getattr(lookup.lhs, "output_field", None), JSONField):
        json_values = rhs
        on_key = isinstance(lookup.lhs, json_fields.KeyTransform)

        def json_member(scope: Scope) -> Truth:
            left = lhs(scope)
            if on_key and left is None:
                left = JSON_NULL  # a null value under a key is JSON null
            if is_null(left):
                return None
            wanted = {_json_key(v) for v in json_values(scope) if v is not None}
            return _json_key(left) in wanted

        return json_member
    memo: list[Any] = [None, None]  # [values object, membership set or None]
    # `x IN (expression)`: an expression on the right (OuterRef("pk"), F("y")) is one value.
    expression_rhs = hasattr(lookup.rhs, "resolve_expression") and not isinstance(
        lookup.rhs, Query | Subquery
    )

    def evaluate(scope: Scope) -> Truth:
        left = lhs(scope)
        values = rhs(scope)
        if expression_rhs and not isinstance(values, list | tuple | set | frozenset):
            values = [values]
        if is_null(left):
            return None
        if memo[0] is not values:
            try:
                memo[1] = {hashable(v) for v in values if not is_null(v)}
            except TypeError:
                memo[1] = None
            memo[0] = values
        members = memo[1]
        if members is not None:
            try:
                return hashable(left) in members
            except TypeError:
                pass
        return _in(left, values)

    return evaluate


@handles(lookups.IsNull)
def _isnull(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    if not isinstance(lookup.rhs, bool):
        raise ValueError("The QuerySet value for an isnull lookup must be True or False.")
    lhs = ec.compile(lookup.lhs)
    wanted = bool(lookup.rhs)
    return lambda scope: is_null(lhs(scope)) == wanted


# ---------------------------------------------------------------------- JSON


def _key_path(transform: Any) -> tuple[Any, list[str]]:
    keys: list[str] = []
    current = transform
    while isinstance(current, json_fields.KeyTransform):
        keys.insert(0, current.key_name)
        current = current.lhs
    return current, keys


def _json_get(value: Any, keys: list[str]) -> Any:
    current = value
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key, MISSING)
        elif isinstance(current, list):
            try:
                index = int(key)
            except ValueError:
                return MISSING
            if -len(current) <= index < len(current):
                current = current[index]
            else:
                return MISSING
        else:
            return MISSING
    return current


@handles(json_fields.KeyTransform)
def _key_transform(ec: ExpressionCompiler, transform: Any) -> Evaluator:
    base, keys = _key_path(transform)
    source = ec.compile(base)

    def evaluate(scope: Scope) -> Any:
        value = source(scope)
        return MISSING if is_null(value) else _json_get(value, keys)

    return evaluate


@handles(json_fields.KeyTransformIExact)
def _key_iexact(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    if lookup.rhs is None:
        # Like Django: __iexact=None on a key is __exact=None (a JSON null value).
        transform = json_fields.KeyTransform(lookup.lhs.key_name, lookup.lhs.lhs)
        exact: Any = transform.get_lookup("exact")
        return ec.compile(exact(transform, None))
    return _lookup(ec, lookup)


@handles(json_fields.KeyTextTransform)
def _key_text_transform(ec: ExpressionCompiler, transform: Any) -> Evaluator:
    inner = _key_transform(ec, transform)

    def evaluate(scope: Scope) -> Any:
        value = inner(scope)
        return None if is_null(value) else as_text(value)

    return evaluate


@handles(json_fields.KeyTransformIsNull)
def _key_isnull(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    lhs = ec.compile(lookup.lhs)
    wanted = bool(lookup.rhs)
    # isnull=True on a key means "the key is absent"; a JSON null value is present.
    return lambda scope: (lhs(scope) is MISSING) == wanted


def json_equal(a: Any, b: Any) -> bool:
    """JSON equality: booleans are not numbers, ``1 == 1.0``, containers compare deeply."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a == b
    return type(a) is type(b) and bool(a == b)


@handles(json_fields.JSONExact)
def _json_exact(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    if lookup.rhs is None and not isinstance(lookup.lhs, json_fields.KeyTransform):
        warn_json_null_exact(__file__)  # what JSONExact.process_rhs() emits in SQL backends
    lhs = ec.compile(lookup.lhs)
    rhs = _rhs_evaluator(ec, lookup)

    is_key = isinstance(lookup.lhs, json_fields.KeyTransform)

    def evaluate(scope: Scope) -> Truth:
        left, right = lhs(scope), rhs(scope)
        if right is None or right is JSON_NULL:
            # JSON null: a stored JSON null, or a null value under a key. A missing key or an
            # SQL NULL column compares as UNKNOWN, like JSON_EXTRACT(...) = 'null' in SQL.
            if left is MISSING or (left is None and not is_key):
                return None
            return left is JSON_NULL or (is_key and left is None)
        if left is MISSING or left is None:
            return None
        if left is JSON_NULL:
            return False
        return json_equal(left, right)

    return evaluate


def _json_contains(container: Any, contained: Any) -> bool:
    if isinstance(contained, dict):
        return isinstance(container, dict) and all(
            key in container and _json_contains(container[key], value)
            for key, value in contained.items()
        )
    if isinstance(contained, list):
        if not isinstance(container, list):
            return False
        return all(any(_json_contains(item, wanted) for item in container) for wanted in contained)
    if isinstance(container, list):
        return any(_json_contains(item, contained) for item in container)
    return json_equal(container, contained)


@handles(json_fields.DataContains)
def _data_contains(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    lhs = ec.compile(lookup.lhs)
    rhs = _rhs_evaluator(ec, lookup)

    def evaluate(scope: Scope) -> Truth:
        left, right = lhs(scope), rhs(scope)
        if is_null(left) or right is None:
            return None
        return _json_contains(left, right)

    return evaluate


@handles(json_fields.ContainedBy)
def _contained_by(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    lhs = ec.compile(lookup.lhs)
    rhs = _rhs_evaluator(ec, lookup)

    def evaluate(scope: Scope) -> Truth:
        left, right = lhs(scope), rhs(scope)
        if is_null(left) or right is None:
            return None
        return _json_contains(right, left)

    return evaluate


@handles(json_fields.HasKeyLookup)
def _has_key(ec: ExpressionCompiler, lookup: Any) -> Evaluator:
    base, prefix = _key_path(lookup.lhs)
    source = ec.compile(base)
    raw = lookup.rhs
    items = list(raw) if isinstance(lookup, json_fields.HasKeys) else [raw]
    paths = []
    for item in items:
        if isinstance(item, json_fields.KeyTransform):
            # has_key=KeyTransform(...)/F("value__a__b") names a path, like in SQL.
            _base, keys = _key_path(item)
            paths.append([*prefix, *keys])
        else:
            paths.append([*prefix, str(item)])
    need_all = type(lookup) is json_fields.HasKeys
    combine = all if need_all else any

    def has(value: Any, path: list[str]) -> bool:
        # The final key is always an object key, never an array index (Django's
        # HasKeyLookup.compile_json_path_final_key()).
        container = _json_get(value, path[:-1])
        return isinstance(container, dict) and path[-1] in container

    def evaluate(scope: Scope) -> Truth:
        value = source(scope)
        if is_null(value):
            return None
        return combine(has(value, path) for path in paths)

    return evaluate


@handles(json_fields.KeyTransformFactory)
def _factory(ec: ExpressionCompiler, value: Any) -> Evaluator:  # pragma: no cover
    raise NotSupportedError("Unresolved JSON key transform.")


def json_value(value: Any) -> Any:
    value = null_to_none(value)
    return None if value is JSON_NULL else value
