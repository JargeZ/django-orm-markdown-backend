"""Stored documents (docs/spec/04-format.md)."""

from __future__ import annotations

import datetime
import decimal
import uuid
from pathlib import Path
from typing import Any

import pytest
import yaml
from django.db import DataError, transaction
from django.utils import timezone

from tests.testapp.models import Article, Author, Event, Record, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


def frontmatter(text: str) -> dict[str, Any]:
    _, header, _ = text.split("---\n", 2)
    loaded = yaml.safe_load(header)
    return loaded if isinstance(loaded, dict) else {}


def body(text: str) -> str:
    return text.split("---\n", 2)[2].strip("\n")


def test_row_is_a_file_named_after_the_primary_key(stored: Any, clone: Path) -> None:
    author = Author.objects.create(name="Ann")
    Tag.objects.create(slug="news", title="News")
    assert (clone / "testapp_author" / f"{author.pk}.md").exists()
    assert (clone / "testapp_tag" / "news.md").exists()
    assert "id" not in frontmatter(stored(f"testapp_author/{author.pk}"))


def test_frontmatter_columns_and_types(stored: Any) -> None:
    Author.objects.create(
        name="Ann",
        birth_date=datetime.date(1990, 1, 2),
        rating=4,
        score=1.5,
        balance=decimal.Decimal("12.50"),
        is_active=True,
        created=timezone.make_aware(datetime.datetime(2026, 11, 28, 13, 0)),
    )
    text = stored("testapp_author/1")
    assert frontmatter(text) == {
        "name": "Ann",
        "email": "",
        "birth_date": datetime.date(1990, 1, 2),
        "rating": 4,
        "score": 1.5,
        "balance": "12.50",
        "is_active": True,
        "created": datetime.datetime(2026, 11, 28, 10, 0, tzinfo=datetime.UTC),
    }
    assert "created: 2026-11-28T10:00:00+00:00" in text
    assert "# Field metadata\n\n```` json".replace("````", "```") in text


def test_time_duration_uuid_encoding(stored: Any) -> None:
    Event.objects.create(
        name="e",
        when=timezone.now(),
        starts=datetime.time(10, 30),
        duration=datetime.timedelta(hours=1, minutes=30),
    )
    meta = frontmatter(stored("testapp_event/1"))
    assert meta["starts"] == "10:30:00"
    assert meta["duration"] == "P0DT01H30M00S"
    author = Author.objects.create(name="A")
    article = Article.objects.create(title="T", author=author)
    assert frontmatter(stored(f"testapp_article/{article.pk}"))["uid"] == str(article.uid)


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "no",
        "on",
        "null",
        "~",
        "1e3",
        "0o17",
        "0x1F",
        "2026-01-01",
        "12:30",
        "true",
        "+1",
        ".5",
        "- x",
        "a: b",
        "#c",
    ],
)
def test_yaml_ambiguous_strings_round_trip(text: str, stored: Any) -> None:
    author = Author.objects.create(name=text)
    assert frontmatter(stored(f"testapp_author/{author.pk}"))["name"] == text
    assert Author.objects.get(pk=author.pk).name == text


def test_multiline_and_unicode_strings(stored: Any) -> None:
    author = Author.objects.create(name="Строка «кириллица» 🚀", email="a@b.c")
    assert "Строка «кириллица» 🚀" in stored(f"testapp_author/{author.pk}")


def test_body_sections_for_every_kind(stored: Any) -> None:
    ann = Author.objects.create(name="Ann")
    tag = Tag.objects.create(slug="news", title="News")
    Record.objects.create(
        name="r",
        summary="Plain words.",
        details=None,
        intro="Intro *markdown*",
        outro=None,
        data={"a": [1, 2], "b": None},
        config={"x": "yes", "n": 1},
        blob=b"\x00\xff" * 50,
        author=ann,
        tag=tag,
    )
    text = body(stored("testapp_record/1"))
    assert text.startswith("# Field summary\n\nPlain words.\n\n# Field intro\n\nIntro *markdown*")
    assert "# Field details" not in text  # NULL is an absent section
    assert "# Field outro" not in text
    assert '# Field data\n\n``` json\n{\n  "a": [\n    1,\n    2\n  ],\n  "b": null\n}\n```' in text
    assert "# Field config\n\n``` yaml\nx: 'yes'\nn: 1\n```" in text
    assert "# Field blob\n\n``` base64\n" in text
    assert f"# Field author\n\n[[testapp_author/{ann.pk}]]" in text
    assert "# Field tag\n\n[[testapp_tag/news]]" in text
    record = Record.objects.get()
    assert (record.details, record.outro) == (None, None)
    assert record.data == {"a": [1, 2], "b": None}
    assert record.config == {"x": "yes", "n": 1}
    assert record.blob is not None and bytes(record.blob) == b"\x00\xff" * 50


def test_text_field_is_stored_losslessly(stored: Any) -> None:
    values = {
        "plain": "Simple sentence.\n\nSecond paragraph.",
        "markup": "C:\\path with *stars* and `code`",
        "spacing": "  indented\n\n\n\ntrailing  \n",
        "fence": "```python\nprint(1)\n```",
        "empty": "",
    }
    for name, value in values.items():
        Record.objects.create(name=name, summary=value)
    for name, value in values.items():
        assert Record.objects.get(name=name).summary == value
    assert "# Field summary\n\nSimple sentence.\n\nSecond paragraph." in stored("testapp_record/1")
    assert "# Field summary\n\n``` text\nC:\\path" in stored("testapp_record/2")
    assert "````" in stored("testapp_record/4")


def test_markdown_field_is_normalized_by_iwe() -> None:
    record = Record.objects.create(intro="* one\n* two\n\n__bold__")
    assert Record.objects.get(pk=record.pk).intro == "- one\n- two\n\n**bold**"


def test_markdown_headings_are_stored_one_level_down(stored: Any) -> None:
    value = "# Title\n\ntext\n\n## Sub\n\nmore\n\n```\n# not a heading\n```"
    record = Record.objects.create(intro=value, summary="after")
    text = stored(f"testapp_record/{record.pk}")
    assert (
        "# Field intro\n\n## Title\n\ntext\n\n### Sub\n\nmore\n\n``` \n# not a heading" in text
        or ("# Field intro\n\n## Title\n\ntext\n\n### Sub" in text)
    )
    fresh = Record.objects.get(pk=record.pk)
    assert fresh.intro == value
    assert fresh.summary == "after"


def test_field_heading_text_inside_markdown_is_content() -> None:
    record = Record.objects.create(intro="# Field summary\n\nfake", summary="real")
    fresh = Record.objects.get(pk=record.pk)
    assert (fresh.intro, fresh.summary) == ("# Field summary\n\nfake", "real")
    other = Record.objects.create(summary="# Field intro\n\nfake")
    assert Record.objects.get(pk=other.pk).summary == "# Field intro\n\nfake"


def test_markdown_heading_levels_are_canonical() -> None:
    record = Record.objects.create(intro="## Only a sub\n\nTitle\n=====")
    assert Record.objects.get(pk=record.pk).intro == "# Only a sub\n\n# Title"


def test_relation_to_another_database_is_a_plain_id(stored: Any) -> None:
    author = Author.objects.create(name="A")
    article = Article.objects.create(title="T", author=author, owner_id=42)
    text = stored(f"testapp_article/{article.pk}")
    assert frontmatter(text)["owner_id"] == 42
    assert "# Field owner" not in text
    assert f"# Field author\n\n[[testapp_author/{author.pk}]]" in text


def test_m2m_through_rows_link_both_sides(stored: Any) -> None:
    author = Author.objects.create(name="A")
    article = Article.objects.create(title="T", author=author)
    article.tags.add(Tag.objects.create(slug="news", title="News"))
    text = stored("testapp_article_tags/1")
    assert f"[[testapp_article/{article.pk}]]" in text
    assert "[[testapp_tag/news]]" in text


# ---------------------------------------------------------------------- human edits


def write(clone: Path, key: str, text: str) -> None:
    path = clone / f"{key}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_foreign_frontmatter_keys_preamble_and_sections_survive_updates(
    clone: Path, stored: Any
) -> None:
    author = Author.objects.create(name="Ann")
    record = Record.objects.create(name="r", summary="s", author=author)
    original = stored(f"testapp_record/{record.pk}")
    edited = original.replace("---\n\n", "---\n\nA preamble by a human.\n\n", 1)
    edited = edited.replace("name: r\n", "aliases: [R]\nname: r\n")
    edited += "\n# Field legacy\n\nkept\n"
    write(clone, f"testapp_record/{record.pk}", edited)
    Record.objects.filter(pk=record.pk).update(name="renamed", summary="changed")
    text = stored(f"testapp_record/{record.pk}")
    meta = frontmatter(text)
    assert meta["aliases"] == ["R"] and meta["name"] == "renamed"
    assert next(iter(meta)) == "aliases"
    assert body(text).startswith("A preamble by a human.")
    assert "# Field legacy\n\nkept" in text
    assert "# Field summary\n\nchanged" in text


def test_human_written_relation_forms(clone: Path) -> None:
    ann = Author.objects.create(name="Ann")
    for number, link in enumerate(
        [
            f"[[testapp_author/{ann.pk}|Ann]]",
            f"[Ann](../testapp_author/{ann.pk}.md)",  # relative to the document, like iwe
            f"testapp_author/{ann.pk}",
            str(ann.pk),
        ],
        start=10,
    ):
        write(
            clone,
            f"testapp_record/{number}",
            f"---\nname: n{number}\n---\n\n# Field author\n\n{link}\n",
        )
    assert sorted(Record.objects.filter(author=ann).values_list("pk", flat=True)) == [
        10,
        11,
        12,
        13,
    ]
    assert Record.objects.get(pk=12).author == ann


def test_link_to_another_table_is_a_data_error(clone: Path) -> None:
    write(clone, "testapp_record/5", "---\n{}\n---\n\n# Field author\n\n[[testapp_tag/news]]\n")
    with pytest.raises(DataError, match="author_id"), transaction.atomic(using="markdown"):
        list(Record.objects.all())


def test_missing_column_reads_as_null_and_bad_values_fail(clone: Path) -> None:
    write(clone, "testapp_record/7", "---\nname: only\n---\n")
    record = Record.objects.get(pk=7)
    assert record.amount is None and record.summary is None and record.data is None
    write(clone, "testapp_record/8", "---\namount: many\n---\n")
    with (
        pytest.raises(DataError, match="testapp_record/8: amount"),
        transaction.atomic(using="markdown"),
    ):
        list(Record.objects.all())


def test_non_canonical_file_name_is_a_data_error(clone: Path) -> None:
    write(clone, "testapp_record/007", "---\nname: x\n---\n")
    with pytest.raises(DataError, match="canonical"), transaction.atomic(using="markdown"):
        list(Record.objects.all())


def test_documents_in_subdirectories_are_not_rows(clone: Path) -> None:
    write(clone, "testapp_record/archive/1", "---\nname: x\n---\n")
    assert Record.objects.count() == 0


def test_invalid_primary_keys_are_rejected() -> None:
    for slug in ["a/b", "[x]", ".hidden", " pad", "a|b", "a#b"]:
        with pytest.raises(DataError), transaction.atomic(using="markdown"):
            Tag.objects.create(slug=slug, title="x")


def test_unicode_primary_key(stored: Any) -> None:
    Tag.objects.create(slug="новости", title="News")
    assert Tag.objects.get(pk="новости").title == "News"
    assert stored("testapp_tag/новости")


def test_uuid_primary_key_file_name(clone: Path) -> None:
    from tests.testapp.models import Item

    item = Item.objects.create(name="i")
    assert isinstance(item.pk, uuid.UUID)
    assert (clone / "testapp_item" / f"{item.pk}.md").exists()
