"""Table-level reads and writes through iwe (docs/spec/04-format.md, 07-writes.md)."""

from __future__ import annotations

import functools
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from django.db import DataError

from django_markdown_backend.storage.codec import ModelCodec, Row, column_of
from django_markdown_backend.storage.iwe import FoundDocument, key_filter, prefix_filter
from django_markdown_backend.storage.session import Session
from django_markdown_backend.storage.workspace import Workspace


def _json_shape(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _pk_order(left: Row, right: Row, column: str) -> int:
    a, b = left[column], right[column]
    try:
        return -1 if a < b else (1 if a > b else 0)
    except TypeError:
        return -1 if str(a) < str(b) else (1 if str(a) > str(b) else 0)


@dataclass
class _Pending:
    """A written document waiting for the read-back check (IWE-007)."""

    row: Row
    existing: FoundDocument | None
    frontmatter: dict[str, Any]
    body: str
    fenced: frozenset[str] = frozenset()


class TableStore:
    """Reads and writes rows of model tables for one session."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.iwe = session.iwe
        self.workspace = Workspace(session.repository.path, session.repository.journal)

    # ------------------------------------------------------------------ reads
    def documents(
        self, codec: ModelCodec, filter_: dict[str, Any] | None = None
    ) -> list[FoundDocument]:
        query = prefix_filter(codec.prefix)
        if filter_:
            query = {"$and": [query, filter_]}
        found = self.iwe.find(query, with_body=codec.has_body)
        return [document for document in found if codec.owns_key(document.key)]

    def documents_by_key(
        self, codec: ModelCodec, keys: Sequence[str], *, with_body: bool | None = None
    ) -> dict[str, FoundDocument]:
        if not keys:
            return {}
        body = codec.has_body if with_body is None else with_body
        found = self.iwe.find(key_filter(keys), with_body=body)
        return {document.key: document for document in found if codec.owns_key(document.key)}

    def rows(self, codec: ModelCodec, filter_: dict[str, Any] | None = None) -> list[Row]:
        """Decoded rows of a table in primary key order (QRY-004), cached until it changes."""
        cache = self.session.repository.rows_cache
        query = json.dumps(filter_, sort_keys=True, default=str) if filter_ else ""
        cached = cache.get(codec.table, codec.model, query)
        if cached is not None:
            return cached
        rows = [codec.decode(d.key, d.frontmatter, d.body) for d in self.documents(codec, filter_)]
        pk = column_of(codec.pk)
        rows.sort(key=functools.cmp_to_key(lambda a, b: _pk_order(a, b, pk)))
        cache.put(codec.table, codec.model, query, rows)
        return rows

    def keys(self, codec: ModelCodec) -> list[str]:
        return [key for key in self.iwe.keys(prefix_filter(codec.prefix)) if codec.owns_key(key)]

    # ------------------------------------------------------------------ writes
    def insert(self, codec: ModelCodec, rows: Iterable[Row]) -> None:
        self.workspace.ensure_config()
        pending: dict[str, _Pending] = {}
        for row in rows:
            key = codec.key_for(row[column_of(codec.pk)])
            frontmatter, body, text = codec.render(row)
            self.iwe.create(key, text)
            self.session.record(f"create {key}")
            pending[key] = _Pending(row, None, frontmatter, body)
        self._verify(codec, pending)
        self.iwe.check_schemas(list(pending))

    def update(self, codec: ModelCodec, changes: Iterable[tuple[Row, FoundDocument]]) -> None:
        """Rewrite documents whose content changed; foreign keys and sections are kept.

        ``changes`` pairs the new row with the stored document (read with its body).
        """
        self.workspace.ensure_config()
        pending: dict[str, _Pending] = {}
        for row, existing in changes:
            key = codec.key_for(row[column_of(codec.pk)])
            if key != existing.key:
                # The primary key changed: move the file, iwe rewrites links to it.
                self.iwe.rename(existing.key, key)
                self.session.record(f"rename {existing.key} to {key}")
            frontmatter, body, text = codec.render(row, existing.frontmatter, existing.body)
            if (
                key == existing.key
                and body == (existing.body or "").rstrip("\n")
                and _json_shape(frontmatter) == existing.frontmatter
            ):
                continue
            self.iwe.update(key, text)
            self.session.record(f"update {key}")
            pending[key] = _Pending(row, existing, frontmatter, body)
        self._verify(codec, pending)
        self.iwe.check_schemas(list(pending))

    def delete(self, codec: ModelCodec, keys: Sequence[str]) -> list[str]:
        """Delete documents; return all keys iwe touched (WRT-007)."""
        if not keys:
            return []
        affected = self.iwe.delete(keys)
        deleted = set(keys)
        for key in keys:
            self.session.record(f"delete {key}")
        for key in affected:
            if key not in deleted:
                self.session.record(f"update {key} (links to deleted documents)")
        return affected

    def delete_tables(self, tables: Sequence[str]) -> int:
        """Delete every document of the given tables (MIG-006)."""
        keys: list[str] = []
        for table in tables:
            prefix = f"{table}/"
            keys += [
                key for key in self.iwe.keys(prefix_filter(prefix)) if "/" not in key[len(prefix) :]
            ]
        if keys:
            self.iwe.delete(keys)
            for table in tables:
                self.session.record(f"flush {table}")
        return len(keys)

    # ------------------------------------------------------------------ write check
    def _verify(self, codec: ModelCodec, pending: dict[str, _Pending]) -> None:
        """Re-read written documents and compare their values (IWE-007, FMT-013).

        A text section that iwe normalized is written again as a ``text`` code block; any
        other difference is a ``DataError``.
        """
        columns = codec.verified_columns()
        text_columns = codec.text_columns()
        while pending:
            found = {d.key: d for d in self.iwe.find(key_filter(list(pending)), with_body=True)}
            retry: dict[str, _Pending] = {}
            for key, item in pending.items():
                document = found.get(key)
                if document is None:
                    raise DataError(f"{key} was written but iwe cannot read it back")
                expected = codec.decode(key, _json_shape(item.frontmatter), item.body)
                actual = codec.decode(key, document.frontmatter, document.body)
                differing = [c for c in columns if expected[c] != actual[c]]
                if not differing:
                    continue
                refence = (set(differing) & text_columns) - item.fenced
                if refence and set(differing) <= text_columns:
                    fenced = item.fenced | refence
                    existing = item.existing
                    frontmatter, body, text = codec.render(
                        item.row,
                        existing.frontmatter if existing else None,
                        existing.body if existing else None,
                        fenced,
                    )
                    self.iwe.update(key, text)
                    retry[key] = _Pending(item.row, existing, frontmatter, body, fenced)
                    continue
                raise DataError(f"{key}: stored values differ from the row in {sorted(differing)}")
            pending = retry
