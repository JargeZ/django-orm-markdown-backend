"""Migrations through the schema editor (docs/spec/10-migrations.md)."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Any

import pytest
import yaml
from django.core.management import call_command
from django.db import NotSupportedError, connections, migrations, models
from django.db.migrations.state import ProjectState

from tests.testapp.models import Author

pytestmark = pytest.mark.django_db(databases=["markdown"])

APP = "testapp"


def apply(operations: list[Any], state: ProjectState | None = None) -> ProjectState:
    state = state or ProjectState()
    connection = connections["markdown"]
    with connection.schema_editor() as editor:
        for operation in operations:
            new_state = state.clone()
            operation.state_forwards(APP, new_state)
            operation.database_forwards(APP, editor, state, new_state)
            state = new_state
    return state


def pony(state: ProjectState) -> Any:
    return state.apps.get_model(APP, "Pony")


@pytest.fixture
def ponies() -> ProjectState:
    state = apply(
        [
            migrations.CreateModel(
                "Pony",
                [
                    ("id", models.AutoField(primary_key=True)),
                    ("name", models.CharField(max_length=50)),
                    ("weight", models.FloatField(null=True)),
                ],
            )
        ]
    )
    model = pony(state)
    model.objects.create(name="Rainbow", weight=1.5)
    model.objects.create(name="Shadow", weight=None)
    return state


def text(clone: Path, key: str) -> str:
    return (clone / f"{key}.md").read_text()


def test_create_model_writes_schema_and_binding(ponies: ProjectState, clone: Path) -> None:
    schema = yaml.safe_load((clone / ".iwe" / "schemas" / "testapp_pony.yaml").read_text())
    assert set(schema["frontmatter"]["properties"]) == {"name", "weight"}
    assert "testapp_pony" in connections["markdown"].introspection.table_names()


def test_add_field_writes_defaults(ponies: ProjectState, clone: Path) -> None:
    state = apply(
        [
            migrations.AddField("Pony", "rank", models.IntegerField(default=3)),
            migrations.AddField("Pony", "notes", models.TextField(default="Hello there.")),
        ],
        ponies,
    )
    assert "rank: 3" in text(clone, "testapp_pony/1")
    assert "# Field notes\n\nHello there." in text(clone, "testapp_pony/2")
    assert list(pony(state).objects.values_list("rank", "notes")) == [
        (3, "Hello there."),
        (3, "Hello there."),
    ]


def test_alter_field_moves_between_frontmatter_and_sections(
    ponies: ProjectState, clone: Path
) -> None:
    state = apply([migrations.AlterField("Pony", "name", models.TextField())], ponies)
    stored = text(clone, "testapp_pony/1")
    assert "name:" not in stored and "# Field name\n\nRainbow" in stored
    assert list(pony(state).objects.values_list("name", flat=True)) == ["Rainbow", "Shadow"]
    state = apply([migrations.AlterField("Pony", "name", models.CharField(max_length=50))], state)
    assert "name: Rainbow" in text(clone, "testapp_pony/1")


def test_alter_field_converts_types_and_fills_nulls(ponies: ProjectState) -> None:
    state = apply([migrations.AlterField("Pony", "weight", models.IntegerField(default=7))], ponies)
    assert list(pony(state).objects.values_list("weight", flat=True)) == [1, 7]


def test_rename_field_renames_keys_and_sections(ponies: ProjectState, clone: Path) -> None:
    state = apply(
        [
            migrations.AddField("Pony", "notes", models.TextField(default="n")),
            migrations.RenameField("Pony", "notes", "remarks"),
            migrations.RenameField("Pony", "weight", "mass"),
        ],
        ponies,
    )
    stored = text(clone, "testapp_pony/1")
    assert "# Field remarks\n\nn" in stored and "# Field notes" not in stored
    assert "mass: 1.5" in stored and "weight" not in stored
    assert pony(state).objects.get(pk=1).remarks == "n"


def test_remove_field_removes_keys_and_sections(ponies: ProjectState, clone: Path) -> None:
    state = apply([migrations.AddField("Pony", "notes", models.TextField(default="n"))], ponies)
    apply(
        [migrations.RemoveField("Pony", "notes"), migrations.RemoveField("Pony", "weight")], state
    )
    stored = text(clone, "testapp_pony/1")
    assert "# Field notes" not in stored and "weight" not in stored


def test_relations_and_m2m_tables(ponies: ProjectState, clone: Path) -> None:
    state = apply(
        [
            migrations.CreateModel(
                "Stable",
                [
                    ("id", models.AutoField(primary_key=True)),
                    ("ponies", models.ManyToManyField("Pony")),
                ],
            ),
            migrations.AddField(
                "Pony", "friend", models.ForeignKey("Pony", models.SET_NULL, null=True)
            ),
        ],
        ponies,
    )
    assert (clone / ".iwe" / "schemas" / "testapp_stable_ponies.yaml").exists()
    model = pony(state)
    first = model.objects.get(pk=1)
    first.friend_id = 2
    first.save()
    assert "# Field friend\n\n[[testapp_pony/2]]" in text(clone, "testapp_pony/1")
    stable = state.apps.get_model(APP, "Stable").objects.create()
    stable.ponies.add(first)
    apply([migrations.RemoveField("Stable", "ponies")], state)
    assert not (clone / ".iwe" / "schemas" / "testapp_stable_ponies.yaml").exists()


def test_rename_table_and_delete_model(ponies: ProjectState, clone: Path) -> None:
    state = apply([migrations.AlterModelTable("Pony", "content/ponies")], ponies)
    assert (clone / "content" / "ponies" / "1.md").exists()
    assert not (clone / "testapp_pony").exists()
    assert pony(state).objects.count() == 2
    config = (clone / ".iwe" / "config.toml").read_text()
    assert '[schemas.content__ponies]\nmatch = "content/ponies/*"' in config
    apply([migrations.DeleteModel("Pony")], state)
    assert not (clone / "content" / "ponies").exists()
    assert "content__ponies" not in (clone / ".iwe" / "config.toml").read_text()


def test_run_sql_is_not_supported_and_run_python_works(ponies: ProjectState) -> None:
    with pytest.raises(NotSupportedError):
        apply([migrations.RunSQL("SELECT 1")], ponies)

    def forwards(apps: Any, schema_editor: Any) -> None:
        apps.get_model(APP, "Pony").objects.filter(name="Shadow").update(weight=2.0)

    state = apply([migrations.RunPython(forwards)], ponies)
    assert pony(state).objects.get(name="Shadow").weight == 2.0


def test_migration_history_lives_in_the_repository(clone: Path) -> None:
    assert any((clone / "django_migrations").iterdir())
    out = StringIO()
    call_command("sqlmigrate", APP, "0001", database="markdown", stdout=out)
    assert "-- create table testapp_author" in out.getvalue()


def test_flush_deletes_documents_but_keeps_schemas(clone: Path) -> None:
    Author.objects.create(name="A")
    call_command("flush", database="markdown", interactive=False, verbosity=0)
    assert not Author.objects.exists()
    assert (clone / ".iwe" / "schemas" / "testapp_author.yaml").exists()
