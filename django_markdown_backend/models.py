"""Mark models as stored in a markdown database (docs/spec/12-routing.md)."""

from __future__ import annotations

from typing import Any, ClassVar

from django.apps import apps
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.db import connections, models, router

VENDOR = "markdown"
ROUTER = "django_markdown_backend.routers.MarkdownRouter"


def is_markdown_database(alias: str | None) -> bool:
    """Whether ``alias`` is a database of DATABASES that uses the markdown backend."""
    if not alias or alias not in connections.settings:
        return False
    return connections[alias].vendor == VENDOR


def markdown_databases() -> list[str]:
    """Aliases of the markdown databases, in the order of DATABASES."""
    return [alias for alias in connections.settings if is_markdown_database(alias)]


class MarkdownModelMixin(models.Model):
    """Abstract base of the models stored in a markdown database (ROUTE-001, ROUTE-002).

    ``markdown_database`` is the alias of that database. ``None`` (the default) means the only
    markdown database of DATABASES. The mixin has no fields and stays out of migrations.
    """

    markdown_database: ClassVar[str | None] = None

    class Meta:
        abstract = True

    @classmethod
    def get_markdown_database(cls) -> str:
        """The alias of the database that stores this model."""
        if cls.markdown_database is not None:
            return cls.markdown_database
        aliases = markdown_databases()
        if len(aliases) == 1:
            return aliases[0]
        found = ", ".join(repr(alias) for alias in aliases) if aliases else "none"
        raise ImproperlyConfigured(
            f"{cls._meta.label} has no markdown_database, and DATABASES must then have exactly "
            f"one markdown database (found: {found})."
        )

    @classmethod
    def check(cls, **kwargs: Any) -> list[checks.CheckMessage]:
        errors = super().check(**kwargs)
        errors.extend(cls._check_markdown_database())
        return errors

    @classmethod
    def _check_markdown_database(cls) -> list[checks.CheckMessage]:
        """ROUTE-009."""
        try:
            alias = cls.get_markdown_database()
        except ImproperlyConfigured as error:
            return [
                checks.Error(
                    str(error),
                    hint="Set markdown_database on the model or on an abstract base of it.",
                    obj=cls,
                    id="django_markdown_backend.E001",
                )
            ]
        if alias not in connections.settings:
            return [
                checks.Error(
                    f"markdown_database {alias!r} is not in DATABASES.",
                    obj=cls,
                    id="django_markdown_backend.E002",
                )
            ]
        if not is_markdown_database(alias):
            return [
                checks.Error(
                    f"markdown_database {alias!r} does not use the markdown backend.",
                    hint='Its ENGINE must be "django_markdown_backend".',
                    obj=cls,
                    id="django_markdown_backend.E003",
                )
            ]
        routed = {router.db_for_read(cls), router.db_for_write(cls)} - {alias}
        if routed:
            elsewhere = ", ".join(repr(db) for db in sorted(routed))
            return [
                checks.Error(
                    f"The database routers send {cls._meta.label} to {elsewhere} "
                    f"instead of {alias!r}.",
                    hint=f'Add "{ROUTER}" to DATABASE_ROUTERS.',
                    obj=cls,
                    id="django_markdown_backend.E004",
                )
            ]
        return []


def get_markdown_database(model: type[models.Model]) -> str | None:
    """The alias of the markdown database that stores ``model``, else None (ROUTE-003).

    The automatic intermediate model of a ManyToManyField belongs to the database of the model
    that declares the field. A historical model of migrations has no mixin: the current class
    with the same label decides. A model the app registry does not know (removed from the code)
    belongs to the markdown database of its application (ROUTE-004).
    """
    owner = model._meta.auto_created
    if isinstance(owner, type) and issubclass(owner, models.Model):
        return get_markdown_database(owner)
    if issubclass(model, MarkdownModelMixin):
        return model.get_markdown_database()
    try:
        current = apps.get_registered_model(model._meta.app_label, model.__name__)
    except LookupError:
        return get_app_markdown_database(model._meta.app_label)
    if issubclass(current, MarkdownModelMixin):
        return current.get_markdown_database()
    return None


def get_app_markdown_database(app_label: str) -> str | None:
    """The markdown database of an application whose models all live in it (ROUTE-004)."""
    try:
        app_config = apps.get_app_config(app_label)
    except LookupError:
        return None
    aliases = {get_markdown_database(model) for model in app_config.get_models()}
    return aliases.pop() if len(aliases) == 1 else None
