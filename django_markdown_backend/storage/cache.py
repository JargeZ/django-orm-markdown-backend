"""In-memory cache of decoded table rows (docs/spec/01-architecture.md ARCH-009).

The working clone belongs to the backend (GIT-007), so the only changes to its files are the
backend's own writes, journal rollbacks and fetches. Each of them invalidates the cache:
writes drop the tables of the documents iwe touched, rollbacks and fetches drop everything.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

Rows = list[dict[str, Any]]


def table_of(key: str) -> str:
    return key.rsplit("/", 1)[0] if "/" in key else ""


class RowsCache:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, Any, str], Rows] = {}

    def get(self, table: str, model: Any, query: str) -> Rows | None:
        rows = self._rows.get((table, model, query))
        return None if rows is None else list(rows)

    def put(self, table: str, model: Any, query: str, rows: Rows) -> None:
        self._rows[(table, model, query)] = list(rows)

    def invalidate_keys(self, keys: Iterable[str]) -> None:
        tables = {table_of(key) for key in keys}
        for entry in [entry for entry in self._rows if entry[0] in tables]:
            del self._rows[entry]

    def clear(self) -> None:
        self._rows.clear()
