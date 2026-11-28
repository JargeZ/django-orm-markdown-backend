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
import posixpath
import re
import urllib.parse
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import yaml
from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, DataError, router
from django.db.models import BinaryField, Field, JSONField, Model, TextField
from django.utils import timezone
from django.utils.dateparse import parse_datetime, parse_duration, parse_time
from django.utils.duration import duration_iso_string

from django_markdown_backend.storage.document import (
    Body,
    code_block,
    parse_body,
    shift_headings,
    single_code_block,
)
from django_markdown_backend.storage.yaml_codec import TimestampText, dump_value, render_document

Row = dict[str, Any]


class _JSONNull:
    """JSON ``null`` stored in a JSONField, as opposed to SQL ``NULL`` (``None``)."""

    _instance: _JSONNull | None = None

    def __new__(cls) -> _JSONNull:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "JSON_NULL"

    def __reduce__(self) -> str:
        return "JSON_NULL"


JSON_NULL = _JSONNull()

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
FORBIDDEN_KEY_CHARS = frozenset("/\\[]|#^")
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
        decimal_value = (
            value if isinstance(value, decimal.Decimal) else decimal.Decimal(str(value))
        )
        return format(decimal_value, "f")  # never an exponent: '1E+24' breaks the schema pattern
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
        if value is JSON_NULL:
            return None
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
    if value is None or value is JSON_NULL:
        return value
    try:
        encoded = json.loads(json.dumps(encode_value(field_, value), default=str))
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise DataError(f"{field_.column}: cannot store {value!r}: {exc}") from exc
    return decode_value(field_, encoded)


# ---------------------------------------------------------------------- storage slots

FRONTMATTER = "frontmatter"
TEXT = "text"
MARKDOWN = "markdown"
JSON = "json"
YAML = "yaml"
BINARY = "binary"
LINK = "link"

BASE64_LINE = 76
_WIKI_LINK = re.compile(r"^\[\[([^\[\]|#^]+?)(?:[|#^][^\[\]]*)?\]\]$")
_MD_LINK = re.compile(r"^\[[^\[\]]*\]\(<?([^()<>\s]+)>?\)$")
_PLAIN_FORBIDDEN = frozenset("\\`*_[]<>&|~#\t\r")
_PLAIN_LINE_START = re.compile(r"^(?:[-+=>:]|\d+[.)])")


@dataclass(frozen=True)
class Slot:
    """Where and how one concrete column is stored (docs/spec/04-format.md FMT-004)."""

    field: Field[Any, Any]
    kind: str
    column: str
    name: str
    target: type[Model] | None = None

    @property
    def in_body(self) -> bool:
        return self.kind != FRONTMATTER


def _link_target(field_: Field[Any, Any], alias: str) -> type[Model] | None:
    """The target model if ``field_`` is stored as a wiki link (FMT-016)."""
    if field_.get_internal_type() not in ("ForeignKey", "OneToOneField"):
        return None
    target: Any = field_.related_model
    if target is None or isinstance(target, str):
        return None
    target = target._meta.concrete_model
    target_field = getattr(field_, "target_field", None)
    if target_field is None or target_field is not target._meta.pk:
        return None
    if router.db_for_read(target) != alias:
        return None
    return target  # type: ignore[no-any-return]


def section_name(field_: Field[Any, Any]) -> str:
    """Name of a field's body section: its column, for relations without ``_id`` (FMT-011).

    By default this is the field name. Storage follows the column, like in SQL: models that
    share a table through ``db_column`` (unmanaged models) see the same sections.
    """
    column = column_of(field_)
    if field_.is_relation and column.endswith("_id"):
        return column[: -len("_id")]
    return column


def slot_for(field_: Field[Any, Any], alias: str) -> Slot:
    from django_markdown_backend.fields import MarkdownField, YAMLField

    column = column_of(field_)
    name = section_name(field_)
    target = _link_target(field_, alias)
    if target is not None:
        return Slot(field_, LINK, column, name, target)
    if isinstance(field_, MarkdownField):
        return Slot(field_, MARKDOWN, column, name)
    if isinstance(field_, TextField):
        return Slot(field_, TEXT, column, name)
    if isinstance(field_, YAMLField):
        return Slot(field_, YAML, column, name)
    if isinstance(field_, JSONField):
        return Slot(field_, JSON, column, name)
    if isinstance(field_, BinaryField):
        return Slot(field_, BINARY, column, name)
    return Slot(field_, FRONTMATTER, column, column)


def is_plain_text(value: str) -> bool:
    """Whether iwe keeps ``value`` unchanged when written as paragraphs (FMT-013)."""
    if value != value.strip() or any(ch in _PLAIN_FORBIDDEN for ch in value):
        return False
    if any(ord(ch) < 32 and ch != "\n" for ch in value):
        return False
    previous_blank = False
    for line in value.split("\n"):
        if line != line.strip():
            return False
        if not line:
            if previous_blank:
                return False
            previous_blank = True
            continue
        previous_blank = False
        if _PLAIN_LINE_START.match(line):
            return False
    return True


def _json_from_yaml(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_from_yaml(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_from_yaml(v) for v in value]
    if isinstance(value, datetime.date | datetime.datetime):
        return value.isoformat()
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    return value


def encode_section(slot: Slot, value: Any, *, fence_text: bool = False) -> str | None:
    """Database value -> section content; ``None`` means "no section" (SQL NULL)."""
    if value is None:
        return None
    kind = slot.kind
    if kind == TEXT:
        text = str(value)
        if not fence_text and is_plain_text(text):
            return text
        return code_block(text, "text")
    if kind == MARKDOWN:
        return shift_headings(str(value).strip("\n"), +1)
    if kind in (JSON, YAML):
        data = None if value is JSON_NULL else value
        if kind == JSON:
            return code_block(json.dumps(data, indent=2, ensure_ascii=False), "json")
        return code_block(dump_value(data), "yaml")
    if kind == BINARY:
        encoded = base64.b64encode(bytes(value)).decode("ascii")
        lines = [encoded[i : i + BASE64_LINE] for i in range(0, len(encoded), BASE64_LINE)]
        return code_block("\n".join(lines), "base64")
    if kind == LINK:
        assert slot.target is not None
        target_pk = slot.target._meta.pk
        assert target_pk is not None
        return f"[[{slot.target._meta.db_table}/{encode_key_segment(target_pk, value)}]]"
    raise DataError(f"{slot.column}: {kind} is not a section kind")  # pragma: no cover


def _link_key(content: str, document_key: str) -> str:
    """The key a link points to: wiki links are workspace keys, Markdown links are relative
    to the document's directory (as iwe and Obsidian resolve them)."""
    match = _WIKI_LINK.match(content)
    if match:
        return match.group(1).strip()
    match = _MD_LINK.match(content)
    if match:
        target = urllib.parse.unquote(match.group(1).strip())
        target = target[:-3] if target.endswith(".md") else target
        directory = posixpath.dirname(document_key)
        return posixpath.normpath(posixpath.join(directory, target)).lstrip("/")
    return content


def decode_section(slot: Slot, content: str | None, document_key: str = "") -> Any:
    """Section content (``None`` when absent) -> database value."""
    if content is None:
        return None
    kind = slot.kind
    if kind == TEXT:
        block = single_code_block(content)
        return block.content if block is not None and block.info == "text" else content
    if kind == MARKDOWN:
        return shift_headings(content, -1)
    if content == "":
        return None
    try:
        if kind in (JSON, YAML):
            block = single_code_block(content)
            if block is None:
                raise _DecodeError("expected a fenced code block")
            if block.info == "json":
                data = json.loads(block.content)
            else:
                data = _json_from_yaml(yaml.safe_load(block.content))
            return JSON_NULL if data is None else data
        if kind == BINARY:
            block = single_code_block(content)
            text = block.content if block is not None else content
            return base64.b64decode("".join(text.split()).encode("ascii"), validate=True)
        if kind == LINK:
            assert slot.target is not None
            target_pk = slot.target._meta.pk
            assert target_pk is not None
            key = _link_key(content, document_key)
            prefix = f"{slot.target._meta.db_table}/"
            if key.startswith(prefix):
                key = key[len(prefix) :]
            elif "/" in key:
                raise _DecodeError(f"the link does not point to {prefix}*")
            return decode_key_segment(target_pk, key)
    except (_DecodeError, ValueError, TypeError, binascii.Error, yaml.YAMLError) as exc:
        raise DataError(f"{slot.column}: cannot decode the section as {kind}: {exc}") from exc
    raise DataError(f"{slot.column}: {kind} is not a section kind")  # pragma: no cover


# ---------------------------------------------------------------------- model codec


@dataclass
class ModelCodec:
    """Encodes and decodes the rows of one model's table."""

    model: type[Model]
    alias: str = DEFAULT_DB_ALIAS
    table: str = field(init=False)
    pk: Field[Any, Any] = field(init=False)
    slots: list[Slot] = field(init=False)
    frontmatter_slots: list[Slot] = field(init=False)
    section_slots: list[Slot] = field(init=False)
    fields_by_column: dict[str, Field[Any, Any]] = field(init=False)

    def __post_init__(self) -> None:
        # A proxy model stores its rows in the table of its concrete model.
        opts = self.model._meta.concrete_model._meta  # type: ignore[union-attr]
        self.table = opts.db_table
        pk = opts.pk
        if pk is None:  # pragma: no cover - every concrete model has a pk
            raise DataError(f"{opts.label} has no primary key")
        self.pk = pk
        # Multi-table inheritance: parent fields live in the parent's table.
        local = [f for f in opts.local_concrete_fields if not f.generated]
        self.slots = [slot_for(f, self.alias) for f in local if f is not pk]
        self.frontmatter_slots = [s for s in self.slots if not s.in_body]
        self.section_slots = [s for s in self.slots if s.in_body]
        self.fields_by_column = {column_of(f): f for f in local}

    @property
    def has_body(self) -> bool:
        return bool(self.section_slots)

    @property
    def section_order(self) -> list[str]:
        return [s.name for s in self.section_slots]

    def slot(self, column: str) -> Slot | None:
        for slot in self.slots:
            if slot.column == column:
                return slot
        return None

    @property
    def prefix(self) -> str:
        return f"{self.table}/"

    def key_for(self, pk_value: Any) -> str:
        return self.prefix + encode_key_segment(self.pk, pk_value)

    def owns_key(self, key: str) -> bool:
        return key.startswith(self.prefix) and "/" not in key[len(self.prefix) :]

    def pk_from_key(self, key: str) -> Any:
        segment = key[len(self.prefix) :]
        value = decode_key_segment(self.pk, segment)
        if encode_key_segment(self.pk, value) != segment:
            raise DataError(
                f"{key}: the file name is not the canonical form of the primary key "
                f"{value!r} (FMT-003)"
            )
        return value

    def decode(self, key: str, frontmatter: dict[str, Any], body: str | None) -> Row:
        row: Row = {column_of(self.pk): self.pk_from_key(key)}
        try:
            for slot in self.frontmatter_slots:
                row[slot.column] = decode_value(slot.field, frontmatter.get(slot.column))
            if self.section_slots:
                parsed = parse_body(body)
                for slot in self.section_slots:
                    row[slot.column] = decode_section(slot, parsed.get(slot.name), key)
        except DataError as exc:
            raise DataError(f"{key}: {exc}") from exc
        return row

    def encode_frontmatter(
        self, row: Row, existing: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Frontmatter for ``row``; keys of ``existing`` that are not columns stay (FMT-008)."""
        encoded = {
            slot.column: encode_value(slot.field, row.get(slot.column))
            for slot in self.frontmatter_slots
        }
        if not existing:
            return encoded
        dropped = {column_of(self.pk)} | {slot.column for slot in self.section_slots}
        merged: dict[str, Any] = {}
        for key, value in existing.items():
            if key in dropped and key not in encoded:
                continue
            merged[key] = encoded.pop(key) if key in encoded else value
        merged.update(encoded)
        return merged

    def encode_body(self, row: Row, existing: str | None = None, fenced: Iterable[str] = ()) -> str:
        """Body for ``row``; preamble and unknown sections of ``existing`` stay (FMT-012)."""
        forced = set(fenced)
        body = parse_body(existing) if existing else Body()
        order = self.section_order
        for slot in self.section_slots:
            content = encode_section(slot, row.get(slot.column), fence_text=slot.column in forced)
            body.put(slot.name, content, order)
        return body.render()

    def render(
        self,
        row: Row,
        existing_frontmatter: dict[str, Any] | None = None,
        existing_body: str | None = None,
        fenced: Iterable[str] = (),
    ) -> tuple[dict[str, Any], str, str]:
        """``(frontmatter, body, document text)`` for ``row``."""
        frontmatter = self.encode_frontmatter(row, existing_frontmatter)
        body = self.encode_body(row, existing_body, fenced)
        return frontmatter, body, render_document(frontmatter, body)

    def verified_columns(self) -> list[str]:
        """Columns compared after a write (all but Markdown, IWE-007)."""
        return [s.column for s in self.slots if s.kind != MARKDOWN]

    def text_columns(self) -> set[str]:
        return {s.column for s in self.section_slots if s.kind == TEXT}


def iter_column_names(fields: Iterable[Field[Any, Any]]) -> list[str]:
    return [column_of(f) for f in fields]
