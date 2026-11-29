"""Translation of WHERE conditions into iwe filters (docs/spec/06-queries.md QRY-010).

The translated filter selects a superset of the rows for which the condition is true; the
engine evaluates the whole condition again, so a conservative translation is always safe.
Anything that cannot be translated exactly enough is skipped (``None``).
"""

from __future__ import annotations

import datetime
from typing import Any

from django.db import DataError
from django.db.models import lookups
from django.db.models.expressions import Col
from django.db.models.sql.where import AND, OR, WhereNode

from django_markdown_backend.storage.codec import (
    FRONTMATTER,
    INTEGER_TYPES,
    LINK,
    TEXT_TYPES,
    ModelCodec,
    Slot,
    encode_key_segment,
    storage_type,
)
from django_markdown_backend.storage.document import field_heading
from django_markdown_backend.storage.iwe import KEYS_PER_CALL

Filter = dict[str, Any]

_COMPARISONS = {
    lookups.GreaterThan: "$gt",
    lookups.GreaterThanOrEqual: "$gte",
    lookups.LessThan: "$lt",
    lookups.LessThanOrEqual: "$lte",
}


def _unambiguous_text(value: str) -> bool:
    """Whether no other YAML scalar decodes to the text ``value`` (FMT-005, QRY-010).

    A human may write ``title: 5`` or ``title: true``; such values are read as the text
    ``"5"``/``"true"``, so an iwe equality on the string would miss them.
    """
    if value in ("true", "false"):
        return False
    for kind in (int, float):
        try:
            if str(kind(value)) == value:
                return False
        except ValueError:
            pass
    return True


def _unaddressable(column: str) -> bool:
    """iwe filter paths split on "." and reject "$"-prefixed names."""
    return "." in column or column.startswith("$")


def _scalar(slot: Slot, value: Any) -> Any:
    """The JSON value iwe compares for ``value``, or raise ``ValueError``."""
    kind = storage_type(slot.field)
    if kind == "BooleanField" and isinstance(value, bool):
        return value
    if kind in INTEGER_TYPES and isinstance(value, int) and not isinstance(value, bool):
        if not -(2**63) <= value < 2**63:
            raise ValueError(value)  # iwe compares 64-bit integers only
        return value
    if kind in TEXT_TYPES and isinstance(value, str) and _unambiguous_text(value):
        return value
    if kind == "DateField" and type(value) is datetime.date:
        return value.isoformat()
    raise ValueError(value)


class Translator:
    """Builds the iwe filter for the base table ``alias`` of a query."""

    def __init__(self, codec: ModelCodec, alias: str, connection: Any) -> None:
        self.codec = codec
        self.alias = alias
        self.connection = connection

    def translate(self, node: Any) -> Filter | None:
        try:
            return self._node(node)
        except (ValueError, TypeError, LookupError, DataError):
            # Not translatable (for example '' is not a valid file name): the engine still
            # evaluates the condition, it just matches no document.
            return None

    # ------------------------------------------------------------------ nodes
    def _node(self, node: Any) -> Filter | None:
        if isinstance(node, WhereNode):
            if node.negated:
                return None
            parts = [self.translate(child) for child in node.children]
            if node.connector == AND:
                kept = [part for part in parts if part]
                if not kept:
                    return None
                return kept[0] if len(kept) == 1 else {"$and": kept}
            if node.connector == OR:
                if not parts or any(not part for part in parts):
                    return None
                return parts[0] if len(parts) == 1 else {"$or": parts}
            return None
        if isinstance(node, lookups.Lookup):
            return self._lookup(node)
        return None

    def _slot(self, lookup: Any) -> tuple[Slot | None, bool]:
        """``(slot, is_pk)`` for a lookup on a plain column of the base table."""
        lhs = lookup.lhs
        if type(lhs) is not Col or lhs.alias != self.alias:
            return None, False
        target = lhs.target
        if target is self.codec.pk:
            return None, True
        column = getattr(target, "column", None)
        slot = self.codec.slot(column) if isinstance(column, str) else None
        if slot is None or getattr(lhs, "output_field", target) is not target:
            return None, False
        return slot, False

    def _values(self, lookup: Any) -> list[Any]:
        values = self._raw_values(lookup)
        if len(values) > KEYS_PER_CALL:
            raise ValueError("too many values for one iwe filter argument")
        return values

    def _raw_values(self, lookup: Any) -> list[Any]:
        rhs = lookup.rhs
        if hasattr(rhs, "resolve_expression"):
            raise ValueError(rhs)
        if isinstance(lookup, lookups.In):
            values = list(rhs)
            if not values or any(hasattr(v, "resolve_expression") for v in values):
                raise ValueError(rhs)
            prepared: Any = values
            _sql, params = lookup.get_db_prep_lookup(prepared, self.connection)
            return [v for v in params if v is not None]
        if rhs is None:
            raise ValueError(rhs)
        _sql, params = lookup.get_db_prep_lookup(rhs, self.connection)
        if not params or params[0] is None:
            raise ValueError(rhs)
        return [params[0]]

    def _lookup(self, lookup: Any) -> Filter | None:
        slot, is_pk = self._slot(lookup)
        exact = isinstance(lookup, lookups.Exact | lookups.In)
        if is_pk:
            if not exact:
                return None
            keys = [self.codec.key_for(value) for value in self._values(lookup)]
            if not keys:
                return None
            return {"$key": keys[0]} if len(keys) == 1 else {"$key": {"$in": keys}}
        if slot is None:
            return None
        if isinstance(lookup, lookups.IsNull) and slot.kind == FRONTMATTER:
            if _unaddressable(slot.column):
                return None
            if lookup.rhs:
                return {"$or": [{slot.column: None}, {slot.column: {"$exists": False}}]}
            return {"$and": [{slot.column: {"$exists": True}}, {slot.column: {"$ne": None}}]}
        if slot.kind == LINK and exact:
            return self._link(slot, self._values(lookup))
        if slot.kind != FRONTMATTER or _unaddressable(slot.column):
            return None
        if exact:
            values = [_scalar(slot, value) for value in self._values(lookup)]
            if not values:
                return None
            if len(values) == 1:
                return {slot.column: values[0]}
            return {slot.column: {"$in": values}}
        operator = next((op for cls, op in _COMPARISONS.items() if isinstance(lookup, cls)), None)
        if operator is not None and storage_type(slot.field) in INTEGER_TYPES:
            (value,) = self._values(lookup)
            return {slot.column: {operator: _scalar(slot, value)}}
        return None

    def _link(self, slot: Slot, values: list[Any]) -> Filter | None:
        assert slot.target is not None
        target_pk = slot.target._meta.pk
        assert target_pk is not None
        heading = field_heading(slot.name)[2:]
        alternatives: list[Filter] = []
        for value in values:
            segment = encode_key_segment(target_pk, value)
            key = f"{slot.target._meta.db_table}/{segment}"
            alternatives.append({"$content": {"$references": key, "$within": heading}})
            # A human may write the bare key or primary key instead of a link (FMT-016).
            for text in (key, segment):
                alternatives.append(
                    {"$content": {"$paragraph": {"$text": {"$eq": text}}, "$within": heading}}
                )
        if not alternatives:
            return None
        return alternatives[0] if len(alternatives) == 1 else {"$or": alternatives}


def iwe_filter(where: Any, codec: ModelCodec, alias: str, connection: Any) -> Filter | None:
    """The iwe filter for the base table of a query, or None when nothing translates."""
    if where is None:
        return None
    return Translator(codec, alias, connection).translate(where)
