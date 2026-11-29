"""WHERE conditions translated into iwe filters (docs/spec/06-queries.md QRY-010)."""

from __future__ import annotations

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.db import connections
from django.db.models import Q, QuerySet

from django_markdown_backend.engine import plan as plan_module
from django_markdown_backend.engine.pushdown import iwe_filter
from django_markdown_backend.storage.codec import ModelCodec
from tests.testapp.models import Author, Record, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


def translate(queryset: QuerySet[Any]) -> Any:
    query = queryset.query
    alias = query.get_initial_alias()
    codec = ModelCodec(query.model, "markdown")  # type: ignore[arg-type]
    return iwe_filter(query.where, codec, alias, connections["markdown"])


def test_translations() -> None:
    assert translate(Author.objects.filter(pk=3)) == {"$key": "testapp_author/3"}
    assert translate(Author.objects.filter(pk__in=[1, 2])) == {
        "$key": {"$in": ["testapp_author/1", "testapp_author/2"]}
    }
    both = translate(Author.objects.filter(rating=2, is_active=True))
    assert sorted(both["$and"], key=str) == [{"is_active": True}, {"rating": 2}]
    assert translate(Author.objects.filter(rating__gte=2)) == {"rating": {"$gte": 2}}
    assert translate(Author.objects.filter(name="Ann")) == {"name": "Ann"}
    assert translate(Author.objects.filter(Q(name="A") | Q(name="B"))) == {
        "$or": [{"name": "A"}, {"name": "B"}]
    }
    assert translate(Author.objects.filter(birth_date=datetime.date(2000, 1, 2))) == {
        "birth_date": "2000-01-02"
    }
    assert translate(Author.objects.filter(score__isnull=True)) == {
        "$or": [{"score": None}, {"score": {"$exists": False}}]
    }
    link = translate(Record.objects.filter(author_id=5))
    assert {"$content": {"$references": "testapp_author/5", "$within": "Field author"}} in link[
        "$or"
    ]


def test_untranslatable_conditions_are_skipped() -> None:
    assert translate(Author.objects.filter(name="5")) is None  # could be `name: 5` in YAML
    assert translate(Author.objects.filter(name="true")) is None
    assert translate(Author.objects.exclude(rating=1)) is None
    assert translate(Author.objects.filter(name__icontains="a")) is None
    assert translate(Author.objects.filter(score__gt=1.5)) is None
    assert translate(Record.objects.filter(summary="x")) is None  # body text
    assert translate(Author.objects.filter(Q(rating=1) | Q(name__contains="x"))) is None
    # A translatable conjunct is kept next to one that is not.
    assert translate(Author.objects.filter(rating=1, name__contains="x")) == {"rating": 1}


@pytest.fixture
def rows() -> None:
    ann = Author.objects.create(name="Ann", rating=2, birth_date=datetime.date(2000, 1, 2))
    bob = Author.objects.create(name="5", rating=3)
    Author.objects.create(name="true", rating=2, score=1.0)
    tag = Tag.objects.create(slug="t", title="T")
    Record.objects.create(name="r1", author=ann, tag=tag, amount=1, code="x")
    Record.objects.create(name="r2", author=bob, amount=None, flag=True)
    Record.objects.create(name="r3", amount=5, day=datetime.date(2026, 1, 1))


QUERIES: list[Callable[[], QuerySet[Any]]] = [
    lambda: Author.objects.filter(rating=2),
    lambda: Author.objects.filter(pk__in=[1, 3, 99]),
    lambda: Author.objects.filter(name="5"),
    lambda: Author.objects.filter(Q(name="Ann") | Q(rating=3)),
    lambda: Author.objects.filter(score__isnull=True),
    lambda: Author.objects.filter(score__isnull=False),
    lambda: Author.objects.filter(birth_date=datetime.date(2000, 1, 2)),
    lambda: Record.objects.filter(author__name="Ann"),
    lambda: Record.objects.filter(author_id__in=[1, 2]),
    lambda: Record.objects.filter(author=None),
    lambda: Record.objects.filter(amount__gt=0),
    lambda: Record.objects.filter(flag=True),
    lambda: Record.objects.filter(tag="t", code="x"),
    lambda: Record.objects.filter(day__gte=datetime.date(2025, 1, 1)),
    lambda: Tag.objects.filter(pk=""),  # not a valid file name: no document matches
]


@pytest.mark.parametrize("index", range(len(QUERIES)))
def test_results_match_a_full_scan(rows: None, index: int, monkeypatch: pytest.MonkeyPatch) -> None:
    pushed = sorted(obj.pk for obj in QUERIES[index]())
    monkeypatch.setattr(plan_module, "iwe_filter", lambda *args: None)
    scanned = sorted(obj.pk for obj in QUERIES[index]())
    assert pushed == scanned


def test_filters_reach_iwe(rows: None, monkeypatch: pytest.MonkeyPatch) -> None:
    session = connections["markdown"].session  # type: ignore[attr-defined]
    seen: list[Any] = []
    original = session.iwe.find

    def spy(filter_: Any, *, with_body: bool) -> Any:
        seen.append(filter_)
        return original(filter_, with_body=with_body)

    monkeypatch.setattr(session.iwe, "find", spy)
    assert Author.objects.get(pk=1).name == "Ann"
    assert seen[-1] == {
        "$and": [{"$key": {"$startsWith": "testapp_author/"}}, {"$key": "testapp_author/1"}]
    }
