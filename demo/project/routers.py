"""Content apps go to the markdown database, everything else to SQLite."""

from __future__ import annotations

from typing import Any

CONTENT_APPS = frozenset({"blog", "catalog", "wiki"})


class ContentRouter:
    alias = "content"

    def _alias_for(self, model: Any) -> str:
        return self.alias if model._meta.app_label in CONTENT_APPS else "default"

    def db_for_read(self, model: Any, **hints: Any) -> str:
        return self._alias_for(model)

    def db_for_write(self, model: Any, **hints: Any) -> str:
        return self._alias_for(model)

    def allow_relation(self, obj1: Any, obj2: Any, **hints: Any) -> bool | None:
        return self._alias_for(obj1) == self._alias_for(obj2) or None

    def allow_migrate(self, db: str, app_label: str, **hints: Any) -> bool:
        if app_label in CONTENT_APPS:
            return db == self.alias
        return db != self.alias
