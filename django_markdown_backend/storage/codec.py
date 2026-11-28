"""Mapping between Django rows (column -> database value) and Markdown documents.

"Database values" are what the backend's ``DatabaseOperations.adapt_*`` methods produce and
what the query engine compares: ``date``/``time``/``Decimal``/``UUID`` objects, naive UTC
datetimes when ``USE_TZ`` is on, parsed JSON for ``JSONField`` (docs/spec/06-queries.md
QRY-011). This module turns them into YAML-friendly values and back (docs/spec/04-format.md).
"""

from __future__ import annotations

import base64
import binascii
import datetime
import decimal
import json
import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.db import DataError
from django.db.models import Field, Model
from django.utils import timezone
from django.utils.dateparse import parse_datetime, parse_duration, parse_time
from django.utils.duration import duration_iso_string

from django_markdown_backend.storage.yaml_codec import TimestampText, render_document

Row = dict[str, Any]

INTEGER_TYPES = frozenset(
    {
        "AutoField",
        "BigAutoField",
        "SmallAutoField",
        "IntegerField",
        "BigIntegerField",
        "SmallIntegerField",
        "PositiveIntegerField",
        "PositiveBigIntegerField",
        "PositiveSmallIntegerField",
    }
)
TEXT_TYPES = frozenset(
    {
        "CharField",
        "TextField",
        "SlugField",
        "EmailField",
        "URLField",
        "FilePathField",
        "FileField",
        "ImageField",
        "GenericIPAddressField",
        "IPAddressField",
    }
)
FORBIDDEN_KEY_CHARS = frozenset("/\\")
RESERVED_COLUMN_PREFIXES = ("_", "$", ".", "#", "@")


def column_of(field_: Any) -> str:
    """The database column of a concrete field."""
    column = field_.column
    if not isinstance(column, str):  # pragma: no cover - only concrete fields reach here
        raise DataError(f"{field_!r} has no column")
    return column


def storage_type(field_: Field[Any, Any]) -> str:
    """The internal type that decides how a field's values are stored.

    Relations are stored like their target field (a FK to an integer pk is an integer).
    """
    current: Any = field_
    for _ in range(10):
        internal = current.get_internal_type()
        if internal in ("ForeignKey", "OneToOneField"):
            current = current.target_field
            continue
        return str(internal)
    raise DataError(f"Cannot resolve the storage type of {field_!r}")


def _use_tz() -> bool:
    return bool(settings.USE_TZ)


def to_db_datetime(value: datetime.datetime) -> datetime.datetime:
    """Normalize a datetime to the database space (naive UTC with USE_TZ, else naive local)."""
    if timezone.is_aware(value):
        if _use_tz():
            return value.astimezone(datetime.UTC).replace(tzinfo=None)
        return timezone.make_naive(value, timezone.get_default_timezone())
    return value


# ---------------------------------------------------------------------- encoding


def encode_value(field_: Field[Any, Any], value: Any) -> Any:
    """Database value -> value placed into the YAML frontmatter."""
    if value is None:
        return None
    kind = storage_type(field_)
    if kind == "BooleanField":
        return bool(value)
    if kind in INTEGER_TYPES:
        return int(value)
    if kind == "FloatField":
        number = float(value)
        if not math.isfinite(number):
            raise DataError(f"{field_.column}: non-finite float {number!r} cannot be stored")
        return number
    if kind == "DecimalField":
        return str(value)
    if kind == "DateTimeField":
        if not isinstance(value, datetime.datetime):
            raise DataError(f"{field_.column}: expected datetime, got {value!r}")
        value = to_db_datetime(value)
        if _use_tz():
            return TimestampText(value.replace(tzinfo=datetime.UTC).isoformat())
        return TimestampText(value.isoformat())
    if kind == "DateField":
        if isinstance(value, datetime.datetime):
            value = value.date()
        return value
    if kind == "TimeField":
        return value.isoformat()
    if kind == "DurationField":
        return duration_iso_string(value)
    if kind == "UUIDField":
        return str(value)
    if kind == "JSONField":
        encoder = getattr(field_, "encoder", None)
        # Round-trip through json so that custom encoders (DjangoJSONEncoder) apply and only
        # plain JSON types reach the YAML dumper.
        return json.loads(json.dumps(value, cls=encoder))
    if kind == "BinaryField":
        return base64.b64encode(bytes(value)).decode("ascii")
    if kind in TEXT_TYPES:
        return str(value)
    if isinstance(value, str | int | float | bool | list | dict):
        return value
    return str(value)


def encode_key_segment(field_: Field[Any, Any], value: Any) -> str:
    """Primary key value -> file name segment (FMT-002)."""
    if value is None:
        raise DataError("A primary key value is required to store a row")
    encoded = encode_value(field_, value)
    text = str(encoded)
    if (
        not text
        or text != text.strip()
        or text.startswith(".")
        or any(ch in FORBIDDEN_KEY_CHARS or ord(ch) < 32 or ord(ch) == 127 for ch in text)
    ):
        raise DataError(f"Primary key {text!r} cannot be used as a file name")
    return text


# ---------------------------------------------------------------------- decoding


class _DecodeError(ValueError):
    pass


def _require(condition: bool) -> None:
    if not condition:
        raise _DecodeError


def decode_value(field_: Field[Any, Any], value: Any) -> Any:
    """Value read from the frontmatter (JSON from iwe) -> database value."""
    if value is None:
        return None
    kind = storage_type(field_)
    try:
        return _decode(kind, value)
    except (_DecodeError, ValueError, TypeError, ArithmeticError, binascii.Error) as exc:
        raise DataError(f"{field_.column}: cannot decode {value!r} as {kind}") from exc


def _decode(kind: str, value: Any) -> Any:
    if kind == "BooleanField":
        _require(isinstance(value, bool))
        return value
    if kind in INTEGER_TYPES:
        _require(isinstance(value, int) and not isinstance(value, bool))
        return value
    if kind == "FloatField":
        _require(isinstance(value, int | float) and not isinstance(value, bool))
        return float(value)
    if kind == "DecimalField":
        _require(isinstance(value, str | int | float) and not isinstance(value, bool))
        return decimal.Decimal(str(value))
    if kind == "DateTimeField":
        _require(isinstance(value, str))
        parsed = parse_datetime(value)
        _require(parsed is not None)
        assert parsed is not None
        return to_db_datetime(parsed)
    if kind == "DateField":
        _require(isinstance(value, str))
        return datetime.date.fromisoformat(value)
    if kind == "TimeField":
        _require(isinstance(value, str))
        parsed_time = parse_time(value)
        _require(parsed_time is not None)
        return parsed_time
    if kind == "DurationField":
        _require(isinstance(value, str))
        parsed_duration = parse_duration(value)
        _require(parsed_duration is not None)
        return parsed_duration
    if kind == "UUIDField":
        _require(isinstance(value, str))
        return uuid.UUID(value)
    if kind == "JSONField":
        return value
    if kind == "BinaryField":
        _require(isinstance(value, str))
        return base64.b64decode(value.encode("ascii"), validate=True)
    if kind in TEXT_TYPES:
        # A human may write `title: 5` in an editor; the value is still unambiguous text.
        _require(isinstance(value, str | int | float | bool))
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)
    return value


def decode_key_segment(field_: Field[Any, Any], text: str) -> Any:
    """File name segment -> primary key database value."""
    kind = storage_type(field_)
    try:
        if kind in INTEGER_TYPES:
            return int(text)
        if kind in ("DateField", "DateTimeField", "TimeField", "DurationField", "UUIDField"):
            return _decode(kind, text)
        if kind == "DecimalField":
            return decimal.Decimal(text)
        return text
    except (_DecodeError, ValueError, ArithmeticError) as exc:
        raise DataError(f"File name {text!r} is not a valid {kind} primary key") from exc


def coerce_value(field_: Field[Any, Any], value: Any) -> Any:
    """Bring a computed value (expression result) to the field's database value.

    It goes through the storage encoding, so the result is exactly what reading the stored
    document back would give (an SQL database casts on assignment in the same way).
    """
    if value is None:
        return None
    try:
        encoded = json.loads(json.dumps(encode_value(field_, value), default=str))
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise DataError(f"{field_.column}: cannot store {value!r}: {exc}") from exc
    return decode_value(field_, encoded)


# ---------------------------------------------------------------------- model codec


def body_field_of(model: type[Model]) -> Field[Any, Any] | None:
    from django_markdown_backend.fields import MarkdownField

    for candidate in model._meta.local_concrete_fields:
        if isinstance(candidate, MarkdownField):
            return candidate
    return None


@dataclass
class ModelCodec:
    """Encodes and decodes the rows of one model's table."""

    model: type[Model]
    table: str = field(init=False)
    pk: Field[Any, Any] = field(init=False)
    body: Field[Any, Any] | None = field(init=False)
    columns: list[Field[Any, Any]] = field(init=False)
    fields_by_column: dict[str, Field[Any, Any]] = field(init=False)

    def __post_init__(self) -> None:
        opts = self.model._meta
        self.table = opts.db_table
        pk = opts.pk
        if pk is None:  # pragma: no cover - every concrete model has a pk
            raise DataError(f"{opts.label} has no primary key")
        self.pk = pk
        self.body = body_field_of(self.model)
        # Multi-table inheritance: parent fields live in the parent's table.
        local = [f for f in opts.local_concrete_fields if not f.generated]
        self.columns = [f for f in local if f is not self.pk and f is not self.body]
        self.fields_by_column = {column_of(f): f for f in local}

    @property
    def prefix(self) -> str:
        return f"{self.table}/"

    def key_for(self, pk_value: Any) -> str:
        return self.prefix + encode_key_segment(self.pk, pk_value)

    def owns_key(self, key: str) -> bool:
        return key.startswith(self.prefix) and "/" not in key[len(self.prefix) :]

    def pk_from_key(self, key: str) -> Any:
        return decode_key_segment(self.pk, key[len(self.prefix) :])

    def decode(self, key: str, frontmatter: dict[str, Any], body: str | None) -> Row:
        row: Row = {column_of(self.pk): self.pk_from_key(key)}
        for column in self.columns:
            try:
                row[column_of(column)] = decode_value(column, frontmatter.get(column_of(column)))
            except DataError as exc:
                raise DataError(f"{key}: {exc}") from exc
        if self.body is not None:
            row[column_of(self.body)] = (body or "").rstrip("\n")
        return row

    def encode_frontmatter(
        self, row: Row, existing: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Frontmatter for ``row``; keys of ``existing`` that are not columns stay (FMT-008)."""
        encoded = {
            column_of(column): encode_value(column, row.get(column_of(column)))
            for column in self.columns
        }
        if not existing:
            return encoded
        merged: dict[str, Any] = {}
        for key, value in existing.items():
            if key == column_of(self.pk) and key not in encoded:
                continue
            merged[key] = encoded.pop(key) if key in encoded else value
        merged.update(encoded)
        return merged

    def body_text(self, row: Row) -> str:
        if self.body is None:
            return ""
        value = row.get(column_of(self.body))
        return "" if value is None else str(value)

    def render(self, row: Row, existing: dict[str, Any] | None = None) -> str:
        return render_document(self.encode_frontmatter(row, existing), self.body_text(row))

    def comparable_frontmatter(self, row: Row) -> dict[str, Any]:
        """The JSON shape iwe is expected to return for ``row`` (IWE-007 write check)."""
        shape: dict[str, Any] = json.loads(json.dumps(self.encode_frontmatter(row), default=str))
        return shape


def iter_column_names(fields: Iterable[Field[Any, Any]]) -> list[str]:
    return [column_of(f) for f in fields]
