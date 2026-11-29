"""Evaluators for Django database functions (docs/spec/06-queries.md QRY-007)."""

from __future__ import annotations

import datetime
import decimal
import hashlib
import json
import math
import random
import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import DataError, NotSupportedError
from django.db.models import Func
from django.db.models import functions as f
from django.db.models.fields import DateTimeField
from django.db.models.functions.datetime import TruncBase
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_duration, parse_time

from django_markdown_backend.compat import optional
from django_markdown_backend.engine.expressions import (
    FALLBACKS,
    Evaluator,
    ExpressionCompiler,
    _sub,
    constant,
    handles,
)
from django_markdown_backend.engine.values import as_text, compare3, is_null, null_to_none, truth

if TYPE_CHECKING:
    from django_markdown_backend.engine.scope import Scope


def _args(ec: ExpressionCompiler, expression: Any) -> list[Evaluator]:
    return [ec.compile(source) for source in expression.get_source_expressions()]


def _nullsafe(ec: ExpressionCompiler, expression: Any, fn: Callable[..., Any]) -> Evaluator:
    """Apply ``fn`` to the evaluated arguments; NULL in any argument gives NULL."""
    args = _args(ec, expression)

    def evaluate(scope: Scope) -> Any:
        values = [arg(scope) for arg in args]
        if any(is_null(value) for value in values):
            return None
        try:
            return fn(*values)
        except (ValueError, TypeError, ArithmeticError, OverflowError) as exc:
            name = type(expression).__name__
            raise DataError(f"{name}({', '.join(map(repr, values))}) failed: {exc}") from exc

    return evaluate


def _text(value: Any) -> str:
    text = as_text(value)
    assert text is not None
    return text


# ---------------------------------------------------------------------- comparison


@handles(f.Coalesce)
def _coalesce(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    args = _args(ec, expression)

    def evaluate(scope: Scope) -> Any:
        for arg in args:
            value = arg(scope)
            if not is_null(value):
                return value
        return None

    return evaluate


@handles(f.Greatest, f.Least)
def _greatest_least(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    pick = max if isinstance(expression, f.Greatest) else min
    return _nullsafe(ec, expression, lambda *values: pick(values))


@handles(f.NullIf)
def _nullif(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    first, second = _args(ec, expression)

    def evaluate(scope: Scope) -> Any:
        a, b = first(scope), second(scope)
        return None if compare3(a, b, lambda x, y: x == y) else null_to_none(a)

    return evaluate


@handles(f.Collate)
def _collate(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    raise NotSupportedError("Collate is not supported by the markdown backend.")


def cast_value(value: Any, output_field: Any) -> Any:
    """Convert a value to the type of ``output_field`` (``Cast``)."""
    if is_null(value):
        return None
    while output_field.get_internal_type() in ("ForeignKey", "OneToOneField"):
        output_field = output_field.target_field  # a cast to a relation casts to its target
    kind = output_field.get_internal_type()
    if kind in ("CharField", "TextField", "SlugField", "EmailField", "URLField"):
        if isinstance(value, datetime.datetime):
            text = value.isoformat(sep=" ")
        elif isinstance(value, dict | list):
            text = json.dumps(value)
        else:
            text = _text(value)
        max_length = getattr(output_field, "max_length", None)
        # CAST(x AS varchar(n)) truncates
        return text[:max_length] if kind == "CharField" and max_length else text
    if kind.endswith(("IntegerField", "AutoField")):
        if isinstance(value, str):
            return int(decimal.Decimal(value.strip()))
        return int(value)
    if kind == "FloatField":
        return float(value)
    if kind == "DecimalField":
        number = decimal.Decimal(str(value))
        places = getattr(output_field, "decimal_places", None)
        if places is not None and number.is_finite():
            number = number.quantize(decimal.Decimal(1).scaleb(-places))
        return number
    if kind == "BooleanField":
        return truth(value)
    if kind == "DateField":
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, str):
            return parse_date(value) or (parse_datetime(value) or value).date()  # type: ignore[union-attr]
        return value
    if kind == "DateTimeField":
        if isinstance(value, datetime.datetime):
            return value
        if isinstance(value, datetime.date):
            return datetime.datetime.combine(value, datetime.time())
        if isinstance(value, str):
            return parse_datetime(value)
        return value
    if kind == "TimeField":
        if isinstance(value, datetime.datetime):
            return value.time()
        if isinstance(value, str):
            return parse_time(value)
        return value
    if kind == "DurationField":
        if isinstance(value, str):
            return parse_duration(value)
        if isinstance(value, int | float):
            return datetime.timedelta(microseconds=value)
        return value
    if kind == "UUIDField":
        return value if isinstance(value, uuid.UUID) else uuid.UUID(_text(value))
    if kind == "JSONField":
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return value
    return value


@handles(f.Cast)
def _cast(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    output_field = expression.output_field
    return _nullsafe(ec, expression, lambda value: cast_value(value, output_field))


# ---------------------------------------------------------------------- dates


def _local(value: Any, expression: Any) -> Any:
    """Database datetime -> naive datetime in the expression's time zone (QRY-011)."""
    if not isinstance(value, datetime.datetime) or not settings.USE_TZ:
        return value
    tz = getattr(expression, "tzinfo", None) or timezone.get_current_timezone()
    aware = value if timezone.is_aware(value) else value.replace(tzinfo=datetime.UTC)
    return aware.astimezone(tz).replace(tzinfo=None)


def _is_datetime_source(expression: Any) -> bool:
    source = expression.get_source_expressions()[0]
    return isinstance(getattr(source, "_output_field_or_none", None), DateTimeField)


def _extract(lookup_name: str, value: Any) -> Any:
    if isinstance(value, datetime.timedelta):
        # The normalized parts of the interval, as Django's tests expect on every backend.
        parts = {
            "day": value.days,
            "hour": value.seconds // 3600,
            "minute": value.seconds // 60 % 60,
            "second": value.seconds % 60,
        }
        if lookup_name not in parts:
            raise ValueError(f"Cannot extract {lookup_name!r} from DurationField")
        return parts[lookup_name]
    if (
        lookup_name in ("hour", "minute", "second")
        and isinstance(value, datetime.date)
        and not (isinstance(value, datetime.datetime))
    ):
        raise ValueError(f"Cannot extract {lookup_name!r} from DateField")
    if lookup_name == "year":
        return value.year
    if lookup_name == "iso_year":
        return value.isocalendar()[0]
    if lookup_name == "month":
        return value.month
    if lookup_name == "day":
        return value.day
    if lookup_name == "week":
        return value.isocalendar()[1]
    if lookup_name == "week_day":
        return value.isoweekday() % 7 + 1
    if lookup_name == "iso_week_day":
        return value.isoweekday()
    if lookup_name == "quarter":
        return (value.month - 1) // 3 + 1
    if lookup_name == "hour":
        return value.hour
    if lookup_name == "minute":
        return value.minute
    if lookup_name == "second":
        return value.second
    raise ValueError(f"Unknown extract lookup {lookup_name!r}")


_EXTRACT_NAMES = frozenset(
    {"year", "iso_year", "month", "day", "week", "week_day", "iso_week_day", "quarter"}
    | {"hour", "minute", "second"}
)
_TRUNC_KINDS = frozenset(
    {"year", "quarter", "month", "week", "day", "hour", "minute", "second", "date", "time"}
)


def _check_tzinfo(expression: Any) -> None:
    if getattr(expression, "tzinfo", None) is None:
        return
    source = getattr(expression.lhs, "output_field", None)
    if source is not None and source.get_internal_type() != "DateTimeField":
        raise ValueError("tzinfo can only be used with DateTimeField.")


@handles(f.Extract)
def _extract_handler(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    lookup_name = expression.lookup_name
    if lookup_name not in _EXTRACT_NAMES:
        raise ValueError(f"Invalid lookup_name: {lookup_name}")
    _check_tzinfo(expression)
    localize = _is_datetime_source(expression)
    return _nullsafe(
        ec,
        expression,
        lambda value: _extract(lookup_name, _local(value, expression) if localize else value),
    )


def _truncate(kind: str, value: Any) -> Any:
    if isinstance(value, datetime.datetime):
        if kind == "year":
            return value.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        if kind == "quarter":
            month = (value.month - 1) // 3 * 3 + 1
            return value.replace(month=month, day=1, hour=0, minute=0, second=0, microsecond=0)
        if kind == "month":
            return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if kind == "week":
            start = value - datetime.timedelta(days=value.weekday())
            return start.replace(hour=0, minute=0, second=0, microsecond=0)
        if kind == "day":
            return value.replace(hour=0, minute=0, second=0, microsecond=0)
        if kind == "hour":
            return value.replace(minute=0, second=0, microsecond=0)
        if kind == "minute":
            return value.replace(second=0, microsecond=0)
        if kind == "second":
            return value.replace(microsecond=0)
        if kind == "date":
            return value.date()
        if kind == "time":
            return value.time()
    if isinstance(value, datetime.date):
        if kind in ("hour", "minute", "second", "time"):
            raise ValueError(f"Cannot truncate DateField to {kind!r}")
        moment = _truncate(kind, datetime.datetime.combine(value, datetime.time()))
        return moment if kind == "date" else moment.date()
    if isinstance(value, datetime.time):
        if kind not in ("hour", "minute", "second"):
            raise ValueError(f"Cannot truncate TimeField to {kind!r}")
        moment = datetime.datetime.combine(datetime.date(2000, 1, 1), value)
        return _truncate(kind, moment).time()
    raise ValueError(f"Cannot truncate {value!r}")


@handles(TruncBase)
def _trunc(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    kind = expression.kind
    if kind not in _TRUNC_KINDS:
        raise DataError(f"Invalid kind: {kind}")
    _check_tzinfo(expression)
    localize = _is_datetime_source(expression)
    output_kind = expression.output_field.get_internal_type()

    def apply(value: Any) -> Any:
        result = _truncate(kind, _local(value, expression) if localize else value)
        if output_kind == "DateField" and isinstance(result, datetime.datetime):
            return result.date()
        if output_kind == "TimeField" and isinstance(result, datetime.datetime):
            return result.time()
        return result

    return _nullsafe(ec, expression, apply)


@handles(f.Now)
def _now(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    def evaluate(scope: Scope) -> Any:
        # One timestamp per statement, like CURRENT_TIMESTAMP in SQL.
        return ec.connection.ops.adapt_datetimefield_value(scope.context.now)

    return evaluate


# ---------------------------------------------------------------------- math


def _to_float(value: Any) -> float:
    return float(value)


def _round_half_away(value: Any, places: int) -> Any:
    exponent = decimal.Decimal(1).scaleb(-places)
    if isinstance(value, decimal.Decimal):
        return value.quantize(exponent, rounding=decimal.ROUND_HALF_UP)
    rounded = decimal.Decimal(repr(value)).quantize(exponent, rounding=decimal.ROUND_HALF_UP)
    return int(rounded) if isinstance(value, int) else float(rounded)


def _ceil(value: Any) -> Any:
    if isinstance(value, decimal.Decimal):
        return value.to_integral_value(rounding=decimal.ROUND_CEILING)
    return math.ceil(value)


def _floor(value: Any) -> Any:
    if isinstance(value, decimal.Decimal):
        return value.to_integral_value(rounding=decimal.ROUND_FLOOR)
    return math.floor(value)


def _sign(value: Any) -> Any:
    return type(value)((value > 0) - (value < 0))


def _sqrt(value: Any) -> Any:
    if isinstance(value, decimal.Decimal):
        return value.sqrt()
    return math.sqrt(value)


def _log(base: Any, value: Any) -> float:
    return math.log(_to_float(value), _to_float(base))


def _mod(a: Any, b: Any) -> Any:
    from django_markdown_backend.engine.expressions import _mod as mod

    return mod(a, b)


def _power(a: Any, b: Any) -> Any:
    if isinstance(a, decimal.Decimal) or isinstance(b, decimal.Decimal):
        return decimal.Decimal(a) ** decimal.Decimal(b)
    return a**b


_UNARY_MATH: dict[type, Callable[[Any], Any]] = {
    f.Abs: abs,
    f.ACos: lambda v: math.acos(_to_float(v)),
    f.ASin: lambda v: math.asin(_to_float(v)),
    f.ATan: lambda v: math.atan(_to_float(v)),
    f.Ceil: _ceil,
    f.Cos: lambda v: math.cos(_to_float(v)),
    f.Cot: lambda v: 1 / math.tan(_to_float(v)),
    f.Degrees: lambda v: math.degrees(_to_float(v)),
    f.Exp: lambda v: math.exp(_to_float(v)),
    f.Floor: _floor,
    f.Ln: lambda v: math.log(_to_float(v)),
    f.Radians: lambda v: math.radians(_to_float(v)),
    f.Sign: _sign,
    f.Sin: lambda v: math.sin(_to_float(v)),
    f.Sqrt: _sqrt,
    f.Tan: lambda v: math.tan(_to_float(v)),
}

_BINARY_MATH: dict[type, Callable[[Any, Any], Any]] = {
    f.ATan2: lambda y, x: math.atan2(_to_float(y), _to_float(x)),
    f.Log: _log,
    f.Mod: _mod,
    f.Power: _power,
}


@handles(*_UNARY_MATH)
def _unary_math(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _nullsafe(ec, expression, _by_class(_UNARY_MATH, expression))


@handles(*_BINARY_MATH)
def _binary_math(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _nullsafe(ec, expression, _by_class(_BINARY_MATH, expression))


@handles(f.Round)
def _round(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _nullsafe(ec, expression, lambda value, places=0: _round_half_away(value, int(places)))


@handles(f.Pi)
def _pi(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return constant(math.pi)


@handles(f.Random)
def _random(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return lambda scope: random.random()


# ---------------------------------------------------------------------- text


@handles(f.Concat)
def _concat(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    (paired,) = _args(ec, expression)
    return paired


@handles(f.ConcatPair)
def _concat_pair(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    args = _args(ec, expression)

    def evaluate(scope: Scope) -> Any:
        # Like Django's ConcatPair on every backend: NULL arguments count as ''.
        return "".join(as_text(arg(scope)) or "" for arg in args)

    return evaluate


def _pad(left: bool) -> Callable[[Any, Any, Any], str]:
    def pad(value: Any, length: Any, fill: Any = " ") -> str:
        text, size, filler = _text(value), int(length), _text(fill)
        if size <= len(text) or not filler:
            return text[:size] if size >= 0 else ""
        padding = (filler * size)[: size - len(text)]
        return padding + text if left else text + padding

    return pad


def _substr(value: Any, position: Any, length: Any = None) -> str:
    text, start = _text(value), max(int(position), 1) - 1
    return text[start:] if length is None else text[start : start + max(int(length), 0)]


def _hash(name: str) -> Callable[[Any], str]:
    return lambda value: hashlib.new(name, _text(value).encode()).hexdigest()


_TEXT: dict[type, Callable[..., Any]] = {
    f.Chr: lambda code: chr(int(code)),
    f.Left: lambda value, n: _text(value)[: max(int(n), 0)],
    f.Length: lambda value: len(_text(value)),
    f.Lower: lambda value: _text(value).lower(),
    f.LPad: _pad(left=True),
    f.LTrim: lambda value: _text(value).lstrip(" "),
    f.MD5: _hash("md5"),
    f.Ord: lambda value: ord(_text(value)[0]) if _text(value) else 0,
    f.Repeat: lambda value, n: _text(value) * max(int(n), 0),
    f.Replace: lambda value, old, new="": _text(value).replace(_text(old), _text(new)),
    f.Reverse: lambda value: _text(value)[::-1],
    f.Right: lambda value, n: _text(value)[-int(n) :] if int(n) > 0 else "",
    f.RPad: _pad(left=False),
    f.RTrim: lambda value: _text(value).rstrip(" "),
    f.SHA1: _hash("sha1"),
    f.SHA224: _hash("sha224"),
    f.SHA256: _hash("sha256"),
    f.SHA384: _hash("sha384"),
    f.SHA512: _hash("sha512"),
    f.StrIndex: lambda value, sub: _text(value).find(_text(sub)) + 1,
    f.Substr: _substr,
    f.Trim: lambda value: _text(value).strip(" "),
    f.Upper: lambda value: _text(value).upper(),
}


@handles(*_TEXT)
def _text_function(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return _nullsafe(ec, expression, _by_class(_TEXT, expression))


def _by_class(table: dict[type, Callable[..., Any]], expression: Any) -> Callable[..., Any]:
    """The table entry of the expression's class or of its nearest base class."""
    for cls in type(expression).__mro__:
        if cls in table:
            return table[cls]
    raise NotSupportedError(f"{type(expression).__name__} is not supported.")  # pragma: no cover


# A plain Func(..., function="ABS") or a custom Func subclass with a standard SQL function
# name is evaluated like the matching Django function (SQL backends run it in the database).
def _named(table: dict[type, Callable[..., Any]]) -> dict[str, Callable[..., Any]]:
    named = {}
    for cls, fn in table.items():
        name = getattr(cls, "function", None)
        if isinstance(name, str):
            named[name] = fn
    return named


_SQL_NAMES: dict[str, Callable[..., Any]] = {
    **_named(_UNARY_MATH),
    **_named(_BINARY_MATH),
    **_named(_TEXT),
    "CHAR_LENGTH": lambda value: len(_text(value)),
    "CEILING": _ceil,
    "SUBSTR": _substr,
}


def _sql_function(ec: ExpressionCompiler, expression: Any) -> Evaluator | None:
    if not isinstance(expression, Func) or type(expression).as_sql is not Func.as_sql:
        return None
    name = expression.extra.get("function", expression.function)
    template = expression.extra.get("template", expression.template)
    if isinstance(template, str) and template.strip().upper() == "NULL":
        return constant(None)  # a transform rendered as the NULL literal
    if not isinstance(name, str) or template != Func.template:
        return None
    if name.upper() in ("COALESCE", "NULLIF", "CONCAT", "GREATEST", "LEAST"):
        django_class = {
            "COALESCE": f.Coalesce,
            "NULLIF": f.NullIf,
            "CONCAT": f.ConcatPair,
            "GREATEST": f.Greatest,
            "LEAST": f.Least,
        }[name.upper()]
        clone = django_class.__new__(django_class)
        clone.__dict__.update(expression.__dict__)
        return ec.compile(clone)
    fn = _SQL_NAMES.get(name.upper())
    return None if fn is None else _nullsafe(ec, expression, fn)


FALLBACKS.append(_sql_function)


# ---------------------------------------------------------------------- JSON and UUID


@handles(f.JSONObject)
def _json_object(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    args = _args(ec, expression)
    pairs = list(zip(args[::2], args[1::2], strict=True))

    def evaluate(scope: Scope) -> Any:
        return {key(scope): null_to_none(value(scope)) for key, value in pairs}

    return evaluate


@handles(f.JSONArray)
def _json_array(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    args = _args(ec, expression)
    return lambda scope: [null_to_none(arg(scope)) for arg in args]


@handles(optional(f, "UUID4"))  # Django 6.1+
def _uuid4(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    return lambda scope: uuid.uuid4()


@handles(optional(f, "UUID7"))  # Django 6.1+
def _uuid7(ec: ExpressionCompiler, expression: Any) -> Evaluator:
    if not ec.connection.features.supports_uuid7_function:
        raise NotSupportedError(
            "UUID7 is not supported on this database backend. The markdown backend needs "
            "Python 3.14 or later (uuid.uuid7())."
        )
    if expression.get_source_expressions():
        raise NotSupportedError(
            "The shift argument to UUID7 is not supported on this database backend."
        )
    uuid7 = uuid.uuid7  # type: ignore[attr-defined,unused-ignore]  # Python 3.14+
    return lambda scope: uuid7()


__all__ = ["_sub", "cast_value"]
