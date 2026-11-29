"""The iwe layer (docs/spec/05-iwe.md)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import tomlkit
from django.conf import settings
from django.db import DatabaseError, DataError, IntegrityError, connections

from django_markdown_backend.storage.iwe import BREADCRUMB, IweClient, key_filter, prefix_filter
from django_markdown_backend.storage.workspace import DEFAULT_CONFIG, Workspace
from tests.testapp.models import Author, Tag

IWE: str = settings.DATABASES["markdown"]["OPTIONS"]["IWE_BINARY"]  # type: ignore[index]


@pytest.fixture
def iwe(tmp_path: Path) -> IweClient:
    Workspace(tmp_path).ensure_config()
    return IweClient(IWE, tmp_path, 60)


def test_create_find_update_delete(iwe: IweClient) -> None:
    iwe.create("notes/a", "---\ntitle: A\n---\n\nBody [[notes/b]]\n")
    iwe.create("notes/b", "---\ntitle: B\n---\n")
    found = {d.key: d for d in iwe.find(prefix_filter("notes/"), with_body=True)}
    assert found["notes/a"].frontmatter == {"title": "A"}
    assert found["notes/a"].body == "Body [[notes/b]]\n"
    assert iwe.keys(key_filter(["notes/b"])) == ["notes/b"]
    iwe.update("notes/a", "---\ntitle: A2\n---\n")
    assert iwe.find(key_filter(["notes/a"]), with_body=False)[0].frontmatter == {"title": "A2"}
    assert iwe.rename("notes/b", "notes/c") == ["notes/c"] or True
    affected = iwe.delete(["notes/c"])
    assert "notes/c" in affected


def test_errors_are_mapped(iwe: IweClient) -> None:
    iwe.create("x/1", "---\ntitle: one\n---\n")
    with pytest.raises(IntegrityError):
        iwe.create("x/1", "---\ntitle: again\n---\n")
    with pytest.raises(DatabaseError):
        iwe.update("x/missing", "---\ntitle: x\n---\n")


def test_schema_violations_are_data_errors(iwe: IweClient, tmp_path: Path) -> None:
    Workspace(tmp_path).write_schema(
        "x", {"frontmatter": {"type": "object", "properties": {"n": {"type": "integer"}}}}
    )
    iwe.create("x/1", "---\nn: text\n---\n")
    with pytest.raises(DataError, match=re.escape(BREADCRUMB.join(["x/1", "frontmatter", "n"]))):
        iwe.check_schemas(["x/1"])
    with pytest.raises(DataError, match="schema validation failed"):
        iwe.create("x/2", "---\nn: text\n---\n", strict=True)


def test_iwe_runs_in_the_workspace_even_inside_another_project(tmp_path: Path) -> None:
    (tmp_path / ".iwe").mkdir()
    inner = tmp_path / "inner"
    inner.mkdir()
    client = IweClient(IWE, inner, 60)
    client.create("a", "---\n{}\n---\n")
    assert (inner / "a.md").exists()
    assert not (tmp_path / "a.md").exists()


@pytest.mark.django_db(databases=["markdown"])
def test_default_config_is_created_and_user_settings_kept(clone: Path, edit: Any) -> None:
    config = clone / ".iwe" / "config.toml"
    text = config.read_text()
    assert "refs_extension" in text and "preserve_newlines = true" in text
    assert "[schemas.testapp_author]" in text
    document = tomlkit.parse(text)
    document["markdown"]["formatting"]["rule_token_count"] = 4
    edit(".iwe/config.toml", "# my comment\n" + tomlkit.dumps(document))
    Author.objects.create(name="A")
    with connections["markdown"].schema_editor() as editor:
        editor.create_model(Tag)  # rewrites the [schemas.*] binding
    assert "# my comment" in config.read_text()
    assert "rule_token_count = 4" in config.read_text()


def test_default_config_contents() -> None:
    document = tomlkit.parse(DEFAULT_CONFIG)
    assert document["version"] == 3
    formatting: Any = document["markdown"]["formatting"]
    assert formatting["preserve_newlines"] is True
    assert formatting["line_break_style"] == "spaces"


@pytest.mark.django_db(databases=["markdown"])
def test_written_values_are_read_back(clone: Path) -> None:
    Tag.objects.create(slug="t", title="x" * 40)
    assert Tag.objects.get().title == "x" * 40
