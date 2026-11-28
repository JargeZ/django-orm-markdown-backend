"""Model schemas and validation (docs/spec/09-schemas.md)."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest
import yaml
from django.core.management import CommandError, call_command
from django.db import DataError, connections, transaction

from django_markdown_backend.schemas import model_schema
from django_markdown_backend.storage.iwe import BREADCRUMB
from tests.testapp.models import Article, Author, Note, Record

pytestmark = pytest.mark.django_db(databases=["markdown"])


def test_schema_file_and_binding(clone: Path) -> None:
    schema = yaml.safe_load((clone / ".iwe" / "schemas" / "testapp_author.yaml").read_text())
    frontmatter = schema["frontmatter"]
    assert schema["description"] == "Django model testapp.Author (table testapp_author)"
    assert frontmatter["additionalProperties"] is True
    assert frontmatter["required"] == [
        "name",
        "email",
        "birth_date",
        "rating",
        "score",
        "balance",
        "is_active",
        "created",
    ]
    props = frontmatter["properties"]
    assert props["name"] == {"type": "string", "maxLength": 100}
    assert props["birth_date"] == {"type": ["string", "null"], "format": "date"}
    assert props["rating"]["type"] == "integer"
    assert props["balance"]["pattern"]
    assert "metadata" not in props  # JSON lives in a body section
    config = (clone / ".iwe" / "config.toml").read_text()
    assert '[schemas.testapp_author]\nmatch = "testapp_author/*"' in config


def test_choices_become_enum() -> None:
    props = model_schema(Article, connections["markdown"])["frontmatter"]["properties"]
    assert props["status"]["enum"] == ["draft", "published"]
    assert "author_id" not in props and "body" not in props
    assert props["owner_id"]["type"] == ["integer", "null"]


def test_document_schema_is_merged() -> None:
    schema = model_schema(Note, connections["markdown"])
    (section,) = schema["sections"]
    assert section["header"] == {"const": "Field content"}
    assert (section["minContains"], section["maxContains"]) == (1, 1)
    assert section["additionalSections"] is False


def test_writes_violating_the_schema_fail() -> None:
    author = Author.objects.create(name="A")
    with pytest.raises(DataError, match="status"), transaction.atomic(using="markdown"):
        Article.objects.create(title="T", author=author, status="bogus")
    with pytest.raises(DataError, match=r"maxLength|longer"), transaction.atomic(using="markdown"):
        Author.objects.create(name="x" * 101)
    assert Author.objects.count() == 1


def test_body_schema_is_checked() -> None:
    Note.objects.create(title="ok", content="# One\n\ntext")
    with pytest.raises(DataError), transaction.atomic(using="markdown"):
        Note.objects.create(title="bad", content="# One\n\n# Two")


def test_markdown_validate_command(clone: Path) -> None:
    Record.objects.create(name="r")
    out = StringIO()
    call_command("markdown_validate", database="markdown", stdout=out)
    assert "All documents match" in out.getvalue()
    (clone / "testapp_author").mkdir(exist_ok=True)
    (clone / "testapp_author" / "99.md").write_text("---\nname: 5\n---\n")
    out = StringIO()
    with pytest.raises(CommandError):
        call_command("markdown_validate", database="markdown", stdout=out)
    assert f"testapp_author/99{BREADCRUMB}frontmatter" in out.getvalue()
    with pytest.raises(CommandError):
        call_command("markdown_validate", database="default")
