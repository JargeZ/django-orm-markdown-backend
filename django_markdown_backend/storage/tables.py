"""Table-level reads and writes through iwe (docs/spec/04-format.md, 07-writes.md)."""

from __future__ import annotations

import functools
import json
from collections.abc import Iterable, Sequence
from typing import Any

from django.db import DataError

from django_markdown_backend.storage.codec import ModelCodec, Row
from django_markdown_backend.storage.iwe import FoundDocument, key_filter, prefix_filter
from django_markdown_backend.storage.session import Session
from django_markdown_backend.storage.workspace import Workspace
from django_markdown_backend.storage.yaml_codec import render_document


def _json_shape(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _pk_order(left: Row, right: Row, column: str) -> int:
    a, b = left[column], right[column]
    try:
        return -1 if a < b else (1 if a > b else 0)
    except TypeError:
        return -1 if str(a) < str(b) else (1 if str(a) > str(b) else 0)


class TableStore:
    """Reads and writes rows of model tables for one session."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.iwe = session.iwe
        self.workspace = Workspace(session.repository.path)

    # ------------------------------------------------------------------ reads
    def documents(
        self, codec: ModelCodec, filter_: dict[str, Any] | None = None
    ) -> list[FoundDocument]:
        query = prefix_filter(codec.prefix)
        if filter_:
            query = {"$and": [query, filter_]}
        found = self.iwe.find(query, with_body=codec.body is not None)
        return [document for document in found if codec.owns_key(document.key)]

    def documents_by_key(self, codec: ModelCodec, keys: Sequence[str]) -> dict[str, FoundDocument]:
        if not keys:
            return {}
        found = self.iwe.find(key_filter(keys), with_body=codec.body is not None)
        return {document.key: document for document in found if codec.owns_key(document.key)}

    def rows(self, codec: ModelCodec, filter_: dict[str, Any] | None = None) -> list[Row]:
        """Decoded rows of a table in primary key order (QRY-004)."""
        rows = [codec.decode(d.key, d.frontmatter, d.body) for d in self.documents(codec, filter_)]
        pk = codec.pk.column
        rows.sort(key=functools.cmp_to_key(lambda a, b: _pk_order(a, b, pk)))
        return rows

    def keys(self, codec: ModelCodec) -> list[str]:
        return [key for key in self.iwe.keys(prefix_filter(codec.prefix)) if codec.owns_key(key)]

    # ------------------------------------------------------------------ writes
    def insert(self, codec: ModelCodec, rows: Iterable[Row]) -> None:
        self.workspace.ensure_config()
        written: dict[str, Row] = {}
        for row in rows:
            key = codec.key_for(row[codec.pk.column])
            self.iwe.create(key, codec.render(row))
            self.session.record(f"create {key}")
            written[key] = row
        self._verify(codec, written)

    def update(self, codec: ModelCodec, changes: Iterable[tuple[Row, FoundDocument]]) -> None:
        """Rewrite documents whose content changed; foreign frontmatter keys are kept."""
        self.workspace.ensure_config()
        written: dict[str, Row] = {}
        for row, existing in changes:
            key = codec.key_for(row[codec.pk.column])
            if key != existing.key:
                # The primary key changed: move the file, iwe rewrites links to it.
                self.iwe.rename(existing.key, key)
                self.session.record(f"rename {existing.key} to {key}")
            frontmatter = codec.encode_frontmatter(row, existing.frontmatter)
            body = codec.body_text(row)
            same_body = codec.body is None or body == (existing.body or "").rstrip("\n")
            if (
                key == existing.key
                and same_body
                and _json_shape(frontmatter) == existing.frontmatter
            ):
                continue
            self.iwe.update(key, render_document(frontmatter, body))
            self.session.record(f"update {key}")
            written[key] = row
        self._verify(codec, written)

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

    def _verify(self, codec: ModelCodec, written: dict[str, Row]) -> None:
        """Re-read written documents and compare their frontmatter (IWE-007)."""
        if not written:
            return
        found = {d.key: d for d in self.iwe.find(key_filter(list(written)), with_body=False)}
        for key, row in written.items():
            document = found.get(key)
            if document is None:
                raise DataError(f"{key} was written but iwe cannot read it back")
            expected = codec.comparable_frontmatter(row)
            actual = {column: document.frontmatter.get(column) for column in expected}
            if actual != expected:
                diff = sorted(c for c in expected if expected[c] != actual[c])
                raise DataError(f"{key}: stored frontmatter differs from the row in {diff}")
