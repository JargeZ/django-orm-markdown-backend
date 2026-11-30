"""Database router for the models marked with ``MarkdownModelMixin`` (docs/spec/12-routing.md).

Add it to the settings::

    DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]

Models of other databases get no opinion (``None``), so other routers keep working.
"""

from __future__ import annotations

from typing import Any

from django.apps import apps
from django.db import models, router

from django_markdown_backend.models import (
    get_app_markdown_database,
    get_markdown_database,
    is_markdown_database,
)


class MarkdownRouter:
    def db_for_read(self, model: type[models.Model], **hints: Any) -> str | None:
        return self._route("db_for_read", model, hints)

    def db_for_write(self, model: type[models.Model], **hints: Any) -> str | None:
        return self._route("db_for_write", model, hints)

    def _route(self, action: str, model: type[models.Model], hints: dict[str, Any]) -> str | None:
        """ROUTE-006."""
        alias = get_markdown_database(model)
        instance = hints.get("instance")
        instance_db = instance._state.db if instance is not None else None
        if alias is not None:
            # Related objects of an instance read with using() come from the same database.
            if (
                instance is not None
                and instance_db
                and get_markdown_database(type(instance)) == alias
            ):
                return str(instance_db)
            return alias
        if is_markdown_database(instance_db):
            # Django would fall back to the database of the instance, and a model of another
            # database never lives in a markdown one: route it as if there were no instance.
            rest = {key: value for key, value in hints.items() if key != "instance"}
            chosen: str = getattr(router, action)(model, **rest)
            return chosen
        return None

    def allow_relation(self, obj1: models.Model, obj2: models.Model, **hints: Any) -> bool | None:
        """ROUTE-007: no relations between a markdown database and another database."""
        alias1 = get_markdown_database(type(obj1))
        alias2 = get_markdown_database(type(obj2))
        if alias1 is None and alias2 is None:
            return None
        if alias1 is None or alias2 is None:
            return False
        return (obj1._state.db or alias1) == (obj2._state.db or alias2)

    def allow_migrate(
        self, db: str, app_label: str, model_name: str | None = None, **hints: Any
    ) -> bool | None:
        """ROUTE-008: a markdown database gets its markdown models and nothing else."""
        if "target_db" in hints:
            return bool(db == hints["target_db"])
        alias = self._migration_database(app_label, model_name, hints.get("model"))
        if is_markdown_database(db):
            return db == alias
        return False if alias is not None else None

    @staticmethod
    def _migration_database(
        app_label: str, model_name: str | None, model: type[models.Model] | None
    ) -> str | None:
        if model is None and model_name is not None:
            try:
                model = apps.get_registered_model(app_label, model_name)
            except LookupError:
                model = None
        if model is not None:
            return get_markdown_database(model)
        return get_app_markdown_database(app_label)
