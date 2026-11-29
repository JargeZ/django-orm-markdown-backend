"""``DatabaseOperations``: value adaptation and conversion for the markdown backend.

Values in the "database space" are Python objects (docs/spec/06-queries.md QRY-011). The
``*_sql`` methods only feed the SQL text that Django builds and the backend never executes
(see docs/references/orm-backends/django-compiler-internals.md).
"""

from __future__ import annotations

import contextlib
import datetime
import decimal
import json
import uuid
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import DataError, transaction
from django.db.backends.base.operations import BaseDatabaseOperations
from django.db.models.expressions import Col
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_duration, parse_time

from django_markdown_backend.engine.values import MISSING
from django_markdown_backend.storage.codec import JSON_NULL, to_db_datetime

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper

Converter = Callable[[Any, Any, Any], Any]


def _naive_db_datetime(value: datetime.datetime) -> datetime.datetime:
    return to_db_datetime(value)


class DatabaseOperations(BaseDatabaseOperations):
    connection: DatabaseWrapper

    compiler_module = "django_markdown_backend.compiler"
    cast_char_field_without_max_length = "string"
    explain_prefix = None

    # ------------------------------------------------------------------ names / SQL text
    def quote_name(self, name: str) -> str:
        if name.startswith('"') and name.endswith('"'):
            return name
        return f'"{name}"'

    def max_name_length(self) -> int | None:
        return None

    def return_insert_columns(self, fields: Sequence[Any]) -> tuple[str, tuple[Any, ...]]:
        """``RETURNING`` text of the query log on Django 5.2 (6.0+ has returning_columns())."""
        if not fields:
            return "", ()
        columns = [
            f"{self.quote_name(f.model._meta.db_table)}.{self.quote_name(f.column)}" for f in fields
        ]
        return "RETURNING " + ", ".join(columns), ()

    def no_limit_value(self) -> str | None:
        return None

    def bulk_batch_size(self, fields: Sequence[Any], objs: Sequence[Any]) -> int:
        return max(len(objs), 1)

    def date_extract_sql(self, lookup_type: str, sql: str, params: Any) -> tuple[str, Any]:
        return f"EXTRACT({lookup_type} FROM {sql})", params

    def datetime_extract_sql(
        self, lookup_type: str, sql: str, params: Any, tzname: str | None
    ) -> tuple[str, Any]:
        return f"EXTRACT({lookup_type} FROM {sql} AT {tzname})", params

    def date_trunc_sql(
        self, lookup_type: str, sql: str, params: Any, tzname: str | None = None
    ) -> tuple[str, Any]:
        return f"TRUNC({lookup_type}, {sql} AT {tzname})", params

    def datetime_trunc_sql(  # type: ignore[override]  # django-stubs: Django returns a pair
        self, lookup_type: str, sql: str, params: Any, tzname: str | None
    ) -> tuple[str, Any]:
        return f"TRUNC({lookup_type}, {sql} AT {tzname})", params

    def time_trunc_sql(  # type: ignore[override]  # django-stubs: Django returns a pair
        self, lookup_type: str, sql: str, params: Any, tzname: str | None = None
    ) -> tuple[str, Any]:
        return f"TRUNC({lookup_type}, {sql} AT {tzname})", params

    def datetime_cast_date_sql(self, sql: str, params: Any, tzname: str | None) -> tuple[str, Any]:
        return f"DATE({sql} AT {tzname})", params

    def datetime_cast_time_sql(self, sql: str, params: Any, tzname: str | None) -> tuple[str, Any]:
        return f"TIME({sql} AT {tzname})", params

    def format_for_duration_arithmetic(self, sql: str) -> str:
        return sql

    def combine_expression(self, connector: str, sub_expressions: list[str]) -> str:
        return f" {connector} ".join(sub_expressions)

    def combine_duration_expression(self, connector: str, sub_expressions: list[str]) -> str:
        return self.combine_expression(connector, sub_expressions)

    def regex_lookup(self, lookup_type: str) -> str:
        return f"%s {lookup_type.upper()} %s"

    def fk_on_delete_sql(self, operation: Any) -> str:
        return ""

    def lookup_cast(self, lookup_type: str, internal_type: str | None = None) -> str:
        return "%s"

    def prep_for_like_query(self, x: Any) -> str:
        return str(x)

    prep_for_iexact_query = prep_for_like_query

    def last_executed_query(self, cursor: Any, sql: str, params: Any) -> str:
        return sql

    # ------------------------------------------------------------------ adaptation
    def adapt_datefield_value(self, value: Any) -> Any:
        if isinstance(value, datetime.datetime):
            return value.date()
        return value

    def adapt_datetimefield_value(self, value: Any) -> Any:
        if value is None or not isinstance(value, datetime.datetime):
            return value
        if timezone.is_aware(value) and not settings.USE_TZ:
            # Like the SQLite and MySQL backends: the stored value has no offset.
            raise ValueError(
                "The markdown backend does not support timezone-aware datetimes when "
                "USE_TZ is False."
            )
        return _naive_db_datetime(value)

    def adapt_timefield_value(self, value: Any) -> Any:
        if value is None or not isinstance(value, datetime.time):
            return value
        if timezone.is_aware(value):
            raise ValueError("The markdown backend does not support timezone-aware times.")
        return value

    def adapt_durationfield_value(self, value: Any) -> Any:
        return value

    def adapt_decimalfield_value(
        self, value: Any, max_digits: int | None = None, decimal_places: int | None = None
    ) -> Any:
        if value is None or not isinstance(value, decimal.Decimal | int | float):
            return value
        number = value if isinstance(value, decimal.Decimal) else decimal.Decimal(str(value))
        if decimal_places is not None and number.is_finite():
            context = decimal.Context(prec=max_digits) if max_digits else decimal.getcontext()
            # A value wider than max_digits stays as it is (like SQLite); lookups with it
            # simply match nothing.
            with contextlib.suppress(decimal.InvalidOperation):
                number = number.quantize(
                    decimal.Decimal(1).scaleb(-decimal_places), context=context
                )
        return number

    def adapt_ipaddressfield_value(self, value: Any) -> Any:
        return value or None

    def adapt_json_value(self, value: Any, encoder: Any) -> Any:
        # JSON values stay structured and are compared as Python data. Django only calls this
        # with None for JSON null (SQL NULL never reaches it, see JSONField.get_db_prep_save).
        if value is None or value is JSON_NULL:
            return JSON_NULL
        try:
            return json.loads(json.dumps(value, cls=encoder))
        except ValueError as exc:  # an encoder produced invalid JSON
            raise DataError(f"Invalid JSON value: {exc}") from exc

    # ------------------------------------------------------------------ conversion
    def get_db_converters(self, expression: Any) -> list[Converter]:
        converters = super().get_db_converters(expression)
        internal_type = expression.output_field.get_internal_type()
        converter = _CONVERTERS.get(internal_type)
        if converter is not None:
            converters.append(converter)
        return converters

    def conditional_expression_supported_in_where_clause(self, expression: Any) -> bool:
        return True

    # ------------------------------------------------------------------ flush
    def sql_flush(
        self,
        style: Any,
        tables: Iterable[str],
        *,
        reset_sequences: bool = False,
        allow_cascade: bool = False,
    ) -> list[str]:
        # The "statements" are table names consumed by execute_sql_flush() (MIG-006).
        return list(tables)

    def execute_sql_flush(self, sql_list: Iterable[str]) -> None:
        with (
            transaction.atomic(using=self.connection.alias, savepoint=False),
            self.connection.session.writing(),
        ):
            self.connection.tables().delete_tables(list(sql_list))


# ---------------------------------------------------------------------- converters
# They make engine results (which may come from expressions such as Cast or aggregates)
# match the Python type of the output field; database values pass through unchanged.


def _convert_datetime(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, str):
        value = parse_datetime(value) or value
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        value = datetime.datetime.combine(value, datetime.time())
    if isinstance(value, datetime.datetime) and settings.USE_TZ and timezone.is_naive(value):
        value = timezone.make_aware(value, datetime.UTC)
    return value


def _convert_date(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, str):
        return parse_date(value) or value
    return value


def _convert_time(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, datetime.datetime):
        return value.time()
    if isinstance(value, str):
        return parse_time(value) or value
    return value


def _convert_duration(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return datetime.timedelta(microseconds=value)
    if isinstance(value, str):
        return parse_duration(value) or value
    return value


def _convert_decimal(value: Any, expression: Any, connection: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if not isinstance(value, decimal.Decimal):
        try:
            value = decimal.Decimal(str(value))
        except decimal.InvalidOperation:
            return value
    # Like the SQLite backend: only plain columns are quantized to the field's places;
    # computed values (aggregates, functions) keep their precision.
    places = getattr(expression.output_field, "decimal_places", None)
    if places is not None and isinstance(expression, Col):
        with contextlib.suppress(decimal.InvalidOperation):
            value = value.quantize(decimal.Decimal(1).scaleb(-places))
    return value


def _convert_uuid(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, str):
        return uuid.UUID(value)
    return value


def _convert_bool(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool):
        return bool(value)
    return value


def _convert_float(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, int | decimal.Decimal) and not isinstance(value, bool):
        return float(value)
    return value


def _convert_integer(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, float | decimal.Decimal) and value == int(value):
        return int(value)
    return value


def _convert_json(value: Any, expression: Any, connection: Any) -> Any:
    # JSONField.from_db_value() expects JSON text, like from an SQL driver.
    if value is None or value is MISSING:
        return None
    if value is JSON_NULL:
        return "null"
    return json.dumps(value)


def _convert_binary(value: Any, expression: Any, connection: Any) -> Any:
    if isinstance(value, bytearray | memoryview):
        return bytes(value)
    return value


_CONVERTERS: dict[str, Converter] = {
    "DateTimeField": _convert_datetime,
    "DateField": _convert_date,
    "TimeField": _convert_time,
    "DurationField": _convert_duration,
    "DecimalField": _convert_decimal,
    "UUIDField": _convert_uuid,
    "BooleanField": _convert_bool,
    "FloatField": _convert_float,
    "IntegerField": _convert_integer,
    "BigIntegerField": _convert_integer,
    "SmallIntegerField": _convert_integer,
    "PositiveIntegerField": _convert_integer,
    "PositiveBigIntegerField": _convert_integer,
    "PositiveSmallIntegerField": _convert_integer,
    "AutoField": _convert_integer,
    "BigAutoField": _convert_integer,
    "SmallAutoField": _convert_integer,
    "JSONField": _convert_json,
    "BinaryField": _convert_binary,
}
