"""Model marking and the database router (docs/spec/12-routing.md)."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any
from unittest import mock

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.db import connections, migrations, models, router
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState, ProjectState
from django.test import override_settings
from django.test.utils import isolate_apps

from django_markdown_backend.models import (
    MarkdownModelMixin,
    get_app_markdown_database,
    get_markdown_database,
)
from django_markdown_backend.routers import MarkdownRouter
from tests.testapp.models import ActiveAuthor, Article, Author, Restaurant, Tag

markdown_router = MarkdownRouter()


@contextlib.contextmanager
def configured(alias: str) -> Iterator[None]:
    """One more markdown database in DATABASES (never connected)."""
    connections.settings[alias] = dict(connections.settings["markdown"])
    try:
        yield
    finally:
        with contextlib.suppress(AttributeError):
            del connections[alias]
        del connections.settings[alias]


@contextlib.contextmanager
def unconfigured(alias: str) -> Iterator[None]:
    """DATABASES without ``alias``."""
    saved = connections.settings.pop(alias)
    try:
        yield
    finally:
        connections.settings[alias] = saved


def stored_in(alias: str) -> Any:
    """Every markdown model of the test project in ``alias``."""
    return mock.patch.object(MarkdownModelMixin, "markdown_database", alias)


def historical(app_label: str, model_name: str) -> type[models.Model]:
    """The model as migrations see it: rebuilt from the migration state."""
    state = MigrationLoader(None, ignore_no_migrations=True).project_state()
    model: type[models.Model] = state.apps.get_model(app_label, model_name)
    return model


def removed_from_code(app_label: str, name: str) -> type[models.Model]:
    """A model that migrations create but the app registry does not know."""
    state = ProjectState()
    migrations.CreateModel(name, [("id", models.AutoField(primary_key=True))]).state_forwards(
        app_label, state
    )
    model: type[models.Model] = state.apps.get_model(app_label, name)
    return model


def markdown_errors(model: Any) -> list[str]:
    return [
        str(error.id)
        for error in model.check()
        if str(error.id).startswith("django_markdown_backend.")
    ]


def test_marking_needs_no_migrations() -> None:
    assert ModelState.from_model(Author).bases == (models.Model,)
    loader = MigrationLoader(None, ignore_no_migrations=True)
    autodetector = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps))
    assert autodetector.changes(graph=loader.graph) == {}


def test_default_database_is_the_only_markdown_database() -> None:
    assert Author.markdown_database is None
    assert get_markdown_database(Author) == "markdown"
    assert get_markdown_database(Restaurant) == "markdown"  # multi-table inheritance
    assert get_markdown_database(ActiveAuthor) == "markdown"  # proxy
    assert get_markdown_database(Article.tags.through) == "markdown"
    assert get_markdown_database(User) is None
    assert get_markdown_database(User.groups.through) is None


@isolate_apps("tests.testapp")
def test_explicit_alias_is_inherited() -> None:
    class ConfigModel(MarkdownModelMixin):
        markdown_database = "config"

        class Meta:
            abstract = True

    class Flag(ConfigModel):
        class Meta:
            app_label = "testapp"

    class Dynamic(MarkdownModelMixin):
        class Meta:
            app_label = "testapp"

        @classmethod
        def get_markdown_database(cls) -> str:
            return "dynamic"

    assert get_markdown_database(Flag) == "config"
    assert get_markdown_database(Dynamic) == "dynamic"


@isolate_apps("tests.testapp")
def test_default_database_must_be_unambiguous() -> None:
    class Loose(MarkdownModelMixin):
        class Meta:
            app_label = "testapp"

    with configured("copy"):
        with pytest.raises(ImproperlyConfigured, match=r"found: 'markdown', 'copy'"):
            Loose.get_markdown_database()
        assert markdown_errors(Loose) == ["django_markdown_backend.E001"]
    with unconfigured("markdown"), pytest.raises(ImproperlyConfigured, match="found: none"):
        Loose.get_markdown_database()
    assert markdown_errors(Loose) == []


def test_historical_and_unknown_models() -> None:
    author = historical("testapp", "Author")
    assert author is not Author
    assert not issubclass(author, MarkdownModelMixin)
    assert get_markdown_database(author) == "markdown"
    tags: Any = historical("testapp", "Article")._meta.get_field("tags")
    assert get_markdown_database(tags.remote_field.through) == "markdown"
    assert get_markdown_database(historical("auth", "User")) is None

    assert get_markdown_database(removed_from_code("testapp", "Pony")) == "markdown"
    assert get_markdown_database(removed_from_code("auth", "Pony")) is None
    assert get_markdown_database(removed_from_code("ghost", "Pony")) is None
    assert get_app_markdown_database("testapp") == "markdown"
    assert get_app_markdown_database("auth") is None
    assert get_app_markdown_database("django_markdown_backend") is None  # no models
    assert get_app_markdown_database("ghost") is None


def test_db_for_read_and_write() -> None:
    assert markdown_router.db_for_read(Author) == "markdown"
    assert markdown_router.db_for_write(Article.tags.through) == "markdown"
    assert markdown_router.db_for_read(User) is None
    assert markdown_router.db_for_write(User, instance=User()) is None

    # Related objects of an instance read from a copy of the database come from the copy.
    copy = Article(title="Copy")
    copy._state.db = "copy"
    assert markdown_router.db_for_read(Author, instance=copy) == "copy"
    user = User()
    user._state.db = "default"
    assert markdown_router.db_for_read(Author, instance=user) == "markdown"

    # Without the router Django would read the user from the database of the article.
    article = Article(title="Stored")
    article._state.db = "markdown"
    assert markdown_router.db_for_read(User, instance=article) == "default"
    assert router.db_for_write(User, instance=article) == "default"
    with override_settings(DATABASE_ROUTERS=[]):
        assert router.db_for_read(User, instance=article) == "markdown"


@pytest.mark.django_db(databases=["default", "markdown"])
def test_related_object_of_another_database() -> None:
    user = User.objects.create(username="ann")
    author = Author.objects.create(name="Ann")
    article = Article.objects.create(title="Hello", author=author, owner_id=user.pk)
    fetched = Article.objects.get(pk=article.pk)
    assert fetched.owner == user
    assert fetched.owner._state.db == "default"


@pytest.mark.django_db(databases=["default", "markdown"])
def test_relations_across_databases_are_refused() -> None:
    user = User.objects.create(username="bob")
    author = Author.objects.create(name="Bob")
    tag = Tag.objects.create(slug="news", title="News")
    article = Article(title="Hello")
    article.author = author
    with pytest.raises(ValueError, match="router prevents this relation"):
        article.owner = user
    article.owner_id = user.pk
    article.save()
    article.tags.add(tag)
    assert list(Article.objects.get(pk=article.pk).tags.all()) == [tag]

    assert markdown_router.allow_relation(article, author) is True
    assert markdown_router.allow_relation(Author(name="New"), Tag(slug="new")) is True
    assert markdown_router.allow_relation(article, user) is False
    assert markdown_router.allow_relation(user, article) is False
    assert markdown_router.allow_relation(user, User()) is None
    copy = Author(name="Copy")
    copy._state.db = "copy"
    assert markdown_router.allow_relation(article, copy) is False


def test_allow_migrate() -> None:
    allow = markdown_router.allow_migrate
    assert allow("markdown", "testapp", "author", model=Author) is True
    assert allow("default", "testapp", "author", model=Author) is False
    assert allow("markdown", "testapp", "author") is True  # no model hint: the app registry
    assert allow("markdown", "auth", "user", model=User) is False
    assert allow("default", "auth", "user", model=User) is None
    assert allow("markdown", "contenttypes", "contenttype") is False

    through = Article.tags.through
    assert allow("markdown", "testapp", through._meta.model_name, model=through) is True
    author = historical("testapp", "Author")
    assert allow("markdown", "testapp", "author", model=author) is True
    assert allow("default", "testapp", "author", model=author) is False

    # Removed from the code, and RunPython/RunSQL without hints: the database of the app.
    pony = removed_from_code("testapp", "Pony")
    assert allow("markdown", "testapp", "pony", model=pony) is True
    assert allow("default", "testapp", "pony") is False
    assert allow("markdown", "testapp") is True
    assert allow("default", "testapp") is False
    assert allow("markdown", "auth") is False
    assert allow("default", "auth") is None

    assert allow("default", "testapp", target_db="default") is True
    assert allow("markdown", "testapp", "author", target_db="default") is False

    # A markdown database the models do not belong to gets nothing.
    with configured("copy"), stored_in("markdown"):
        assert allow("copy", "testapp", "author", model=Author) is False
        assert allow("copy", "testapp") is False
        assert allow("copy", "auth", "user", model=User) is False
        assert allow("markdown", "testapp", "author", model=Author) is True


@pytest.mark.django_db(databases=["default", "markdown"])
def test_tables_follow_the_marking() -> None:
    markdown_tables = set(connections["markdown"].introspection.table_names())
    default_tables = set(connections["default"].introspection.table_names())
    content = {"testapp_author", "testapp_article_tags", "blog_post", "wiki_prompt"}
    assert content <= markdown_tables
    assert not {"auth_user", "django_content_type", "django_session"} & markdown_tables
    assert not content & default_tables
    assert {"auth_user", "django_content_type"} <= default_tables


@isolate_apps("tests.testapp")
def test_checks() -> None:
    errors = [
        error
        for error in checks.run_checks()
        if str(error.id).startswith("django_markdown_backend.")
    ]
    assert errors == []

    class Unknown(MarkdownModelMixin):
        markdown_database = "nowhere"

        class Meta:
            app_label = "testapp"

    class Sql(MarkdownModelMixin):
        markdown_database = "default"

        class Meta:
            app_label = "testapp"

    class Good(MarkdownModelMixin):
        class Meta:
            app_label = "testapp"

    assert markdown_errors(Unknown) == ["django_markdown_backend.E002"]
    assert markdown_errors(Sql) == ["django_markdown_backend.E003"]
    assert markdown_errors(Good) == []
    with override_settings(DATABASE_ROUTERS=[]):
        assert markdown_errors(Good) == ["django_markdown_backend.E004"]
        assert markdown_errors(Author) == ["django_markdown_backend.E004"]
