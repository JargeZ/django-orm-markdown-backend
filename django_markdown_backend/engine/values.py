"""Value semantics of the engine: SQL NULL, three-valued logic, comparison and ordering."""

from __future__ import annotations

import datetime
import decimal
import functools
import json
import uuid
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from django.utils.hashable import make_hashable

from django_markdown_backend.storage.codec import JSON_NULL


class _Missing:
    """A JSON key that does not exist. Behaves like SQL NULL, except for ``isnull``."""

    _instance: _Missing | None = None

    def __new__(cls) -> _Missing:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING: Any = _Missing()

Truth = bool | None  # None is SQL UNKNOWN


def is_null(value: Any) -> bool:
    return value is None or value is MISSING


def null_to_none(value: Any) -> Any:
    return None if value is MISSING else value


# ---------------------------------------------------------------------- 3VL


def and3(values: Iterable[Truth]) -> Truth:
    unknown = False
    for value in values:
        if value is False:
            return False
        if value is None:
            unknown = True
    return None if unknown else True


def or3(values: Iterable[Truth]) -> Truth:
    unknown = False
    for value in values:
        if value is True:
            return True
        if value is None:
            unknown = True
    return None if unknown else False


def xor3(values: Iterable[Truth]) -> Truth:
    result = False
    for value in values:
        if value is None:
            return None
        result ^= value
    return result


def not3(value: Truth) -> Truth:
    return None if value is None else not value


def truth(value: Any) -> Truth:
    """Interpret an expression value as an SQL boolean."""
    if is_null(value):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float | decimal.Decimal):
        return value != 0
    return bool(value)


# ---------------------------------------------------------------------- comparison


def _harmonize(a: Any, b: Any) -> tuple[Any, Any]:
    if isinstance(a, decimal.Decimal) and isinstance(b, float):
        return float(a), b
    if isinstance(a, float) and isinstance(b, decimal.Decimal):
        return a, float(b)
    if isinstance(a, datetime.datetime) and type(b) is datetime.date:
        return a, datetime.datetime.combine(b, datetime.time())
    if isinstance(b, datetime.datetime) and type(a) is datetime.date:
        return datetime.datetime.combine(a, datetime.time()), b
    if isinstance(a, uuid.UUID) and isinstance(b, str):
        return str(a), b
    if isinstance(a, str) and isinstance(b, uuid.UUID):
        return a, str(b)
    return a, b


def equal3(a: Any, b: Any) -> Truth:
    if is_null(a) or is_null(b):
        return None
    a, b = _harmonize(a, b)
    try:
        return bool(a == b)
    except TypeError:
        return False


def compare3(a: Any, b: Any, op: Callable[[Any, Any], bool]) -> Truth:
    if is_null(a) or is_null(b):
        return None
    a, b = _harmonize(a, b)
    try:
        return bool(op(a, b))
    except TypeError:
        return None


def as_text(value: Any) -> str | None:
    """Text representation used by pattern lookups and text functions (QRY-003)."""
    if is_null(value):
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False)
    if value is JSON_NULL:
        return "null"
    if isinstance(value, datetime.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, bytes | memoryview):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def hashable(value: Any) -> Any:
    """A hashable stand-in for grouping and DISTINCT."""
    if value is MISSING:
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return make_hashable(value)


def row_key(values: Sequence[Any]) -> tuple[Any, ...]:
    return tuple(hashable(value) for value in values)


# ---------------------------------------------------------------------- ordering


def _compare_values(a: Any, b: Any) -> int:
    a, b = _harmonize(a, b)
    try:
        if a < b:
            return -1
        if a > b:
            return 1
        return 0
    except TypeError:
        ka, kb = (type(a).__name__, as_text(a) or ""), (type(b).__name__, as_text(b) or "")
        return -1 if ka < kb else (1 if ka > kb else 0)


@functools.total_ordering
class _Key:
    """Sort key over several ORDER BY terms (QRY-004: NULLs are the smallest values)."""

    __slots__ = ("directions", "values")

    def __init__(self, values: Sequence[Any], directions: Sequence[tuple[bool, bool | None]]):
        self.values = values
        self.directions = directions

    def _cmp(self, other: _Key) -> int:
        for a, b, (descending, nulls_first) in zip(
            self.values, other.values, self.directions, strict=True
        ):
            a_null, b_null = is_null(a), is_null(b)
            if a_null or b_null:
                if a_null and b_null:
                    continue
                first = (not descending) if nulls_first is None else nulls_first
                return (-1 if a_null else 1) if first else (1 if a_null else -1)
            result = _compare_values(a, b)
            if result:
                return -result if descending else result
        return 0

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Key) and self._cmp(other) == 0

    def __lt__(self, other: _Key) -> bool:
        return self._cmp(other) < 0


def sort_key(values: Sequence[Any], directions: Sequence[tuple[bool, bool | None]]) -> _Key:
    """``directions``: per term ``(descending, nulls_first)``; ``nulls_first`` None = default."""
    return _Key(values, directions)
