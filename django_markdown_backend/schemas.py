"""Generation of iwe document schemas from Django models (docs/spec/09-schemas.md)."""

from __future__ import annotations

from typing import Any

from django.db.models import Field, Model

from django_markdown_backend.fields import MarkdownField
from django_markdown_backend.storage.codec import (
    INTEGER_TYPES,
    RESERVED_COLUMN_PREFIXES,
    TEXT_TYPES,
    ModelCodec,
    encode_value,
    storage_type,
)
from django_markdown_backend.storage.workspace import SCHEMA_DIALECT

DECIMAL_PATTERN = r"^-?\d+(\.\d+)?$"
# JSON Schema "format: time" is RFC 3339 full-time and requires an offset; TimeField is naive.
TIME_PATTERN = r"^\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?$"
# "format: date-time" requires an offset; without USE_TZ datetimes are naive.
DATETIME_PATTERN = r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:?\d{2})?$"
# "format: duration" (RFC 3339) has no fractional seconds; Django writes microseconds.
DURATION_PATTERN = r"^-?P(\d+D)?(T(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?$"

_INTEGER_RANGES: dict[str, tuple[int, int]] = {
    "SmallIntegerField": (-32768, 32767),
    "IntegerField": (-2147483648, 2147483647),
    "BigIntegerField": (-9223372036854775808, 9223372036854775807),
    "PositiveSmallIntegerField": (0, 32767),
    "PositiveIntegerField": (0, 2147483647),
    "PositiveBigIntegerField": (0, 9223372036854775807),
    "SmallAutoField": (-32768, 32767),
    "AutoField": (-2147483648, 2147483647),
    "BigAutoField": (-9223372036854775808, 9223372036854775807),
}


def _base_type(field: Field[Any, Any]) -> dict[str, Any]:
    kind = storage_type(field)
    if kind == "BooleanField":
        return {"type": "boolean"}
    if kind in INTEGER_TYPES:
        schema: dict[str, Any] = {"type": "integer"}
        bounds = _INTEGER_RANGES.get(kind)
        if bounds is not None:
            schema["minimum"], schema["maximum"] = bounds
        return schema
    if kind == "FloatField":
        return {"type": "number"}
    if kind == "DecimalField":
        return {"type": "string", "pattern": DECIMAL_PATTERN}
    if kind == "DateField":
        return {"type": "string", "format": "date"}
    if kind == "DateTimeField":
        return {"type": "string", "pattern": DATETIME_PATTERN}
    if kind == "TimeField":
        return {"type": "string", "pattern": TIME_PATTERN}
    if kind == "DurationField":
        return {"type": "string", "pattern": DURATION_PATTERN}
    if kind == "UUIDField":
        return {"type": "string", "format": "uuid"}
    if kind == "BinaryField":
        return {"type": "string", "contentEncoding": "base64"}
    if kind == "JSONField":
        return {}
    if kind in TEXT_TYPES:
        schema = {"type": "string"}
        target: Any = field
        while target.get_internal_type() in ("ForeignKey", "OneToOneField"):
            target = target.target_field
        max_length = getattr(target, "max_length", None)
        if max_length and kind != "TextField":
            schema["maxLength"] = max_length
        return schema
    return {}


def column_schema(field: Field[Any, Any], connection: Any) -> dict[str, Any]:
    """JSON Schema of one frontmatter column."""
    schema = _base_type(field)
    if field.null and "type" in schema:
        schema["type"] = [schema["type"], "null"]
    choices = getattr(field, "flatchoices", None)
    if choices and storage_type(field) not in ("JSONField", "DateField", "DateTimeField"):
        values: list[Any] = []
        for value, _label in choices:
            if value is None:
                continue
            prepared = field.get_db_prep_value(value, connection, prepared=False)
            encoded = encode_value(field, prepared)
            if encoded not in values:
                values.append(encoded)
        if field.null:
            values.append(None)
        if values:
            schema["enum"] = values
    return schema


def model_schema(
    model: type[Model], connection: Any, exclude: tuple[Field[Any, Any], ...] = ()
) -> dict[str, Any]:
    """The iwe document schema of a model's table (SCH-002, SCH-003).

    ``exclude`` drops fields that a running migration is removing from ``model``.
    """
    codec = ModelCodec(model, connection.alias)
    excluded = {f.column for f in exclude}
    properties = {
        slot.column: column_schema(slot.field, connection)
        for slot in codec.frontmatter_slots
        # iwe hides reserved-prefix keys (`_order`, ...) from schemas (IWE reference).
        if slot.column not in excluded and not slot.column.startswith(RESERVED_COLUMN_PREFIXES)
    }
    frontmatter: dict[str, Any] = {
        "type": "object",
        "required": list(properties),
        "additionalProperties": True,
        "properties": properties,
    }
    schema: dict[str, Any] = {
        "$schema": SCHEMA_DIALECT,
        "description": f"Django model {model._meta.label} (table {model._meta.db_table})",
        "frontmatter": frontmatter,
    }
    # A MarkdownField's document_schema describes its own section (SCH-003).
    sections = [
        {
            "header": {"const": f"Field {slot.name}"},
            "minContains": 0 if slot.field.null else 1,
            "maxContains": 1,
            **slot.field.document_schema,
        }
        for slot in codec.section_slots
        if isinstance(slot.field, MarkdownField)
        and slot.field.document_schema
        and slot.column not in excluded
    ]
    if sections:
        schema["sections"] = sections
    return schema
