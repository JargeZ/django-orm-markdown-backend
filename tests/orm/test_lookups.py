"""Field lookups and SQL NULL semantics (Django tests: lookup, null_queries, or_lookups)."""

from __future__ import annotations

import datetime
import decimal

import pytest
from django.db.models import F, Q
from django.utils import timezone

from tests.testapp.models import Article, Author, Event, Item, Record, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


@pytest.fixture
def authors() -> list[Author]:
    return [
        Author.objects.create(
            name="Alice",
            email="alice@example.com",
            rating=5,
            score=4.5,
            birth_date=datetime.date(1990, 3, 15),
        ),
        Author.objects.create(name="bob", email="", rating=3, score=None, birth_date=None),
        Author.objects.create(
            name="Carol",
            email="carol@test.org",
            rating=3,
            score=2.0,
            birth_date=datetime.date(1985, 12, 1),
        ),
        Author.objects.create(
            name="Дмитрий", rating=0, score=-1.0, balance=decimal.Decimal("10.25")
        ),
    ]


def names(queryset: object) -> list[str]:
    return sorted(a.name for a in queryset)  # type: ignore[attr-defined]


def test_exact_iexact_and_in(authors: list[Author]) -> None:
    assert names(Author.objects.filter(name="bob")) == ["bob"]
    assert names(Author.objects.filter(name__iexact="BOB")) == ["bob"]
    assert names(Author.objects.filter(name__in=["Alice", "Carol", "nobody"])) == ["Alice", "Carol"]
    assert names(Author.objects.filter(rating__in=[])) == []
    assert names(Author.objects.filter(pk__in=[authors[0].pk, authors[3].pk])) == [
        "Alice",
        "Дмитрий",
    ]


def test_comparisons_and_range(authors: list[Author]) -> None:
    assert names(Author.objects.filter(rating__gt=3)) == ["Alice"]
    assert names(Author.objects.filter(rating__gte=3)) == ["Alice", "Carol", "bob"]
    assert names(Author.objects.filter(rating__lt=3)) == ["Дмитрий"]
    assert names(Author.objects.filter(score__lte=2)) == ["Carol", "Дмитрий"]
    assert names(Author.objects.filter(rating__range=(1, 4))) == ["Carol", "bob"]
    assert names(Author.objects.filter(balance__gt=decimal.Decimal("10.2"))) == ["Дмитрий"]
    assert names(Author.objects.filter(name__gt="C")) == ["Carol", "bob", "Дмитрий"]


def test_text_patterns(authors: list[Author]) -> None:
    assert names(Author.objects.filter(name__contains="o")) == ["Carol", "bob"]
    assert names(Author.objects.filter(name__icontains="AL")) == ["Alice"]
    assert names(Author.objects.filter(name__contains="AL")) == []
    assert names(Author.objects.filter(name__startswith="C")) == ["Carol"]
    assert names(Author.objects.filter(name__istartswith="b")) == ["bob"]
    assert names(Author.objects.filter(name__endswith="ice")) == ["Alice"]
    assert names(Author.objects.filter(name__iendswith="ИЙ")) == ["Дмитрий"]
    assert names(Author.objects.filter(email__endswith=".org")) == ["Carol"]
    assert names(Author.objects.filter(name__contains="%")) == []
    assert names(Author.objects.filter(name__regex=r"^[A-C]")) == ["Alice", "Carol"]
    assert names(Author.objects.filter(name__iregex=r"^b")) == ["bob"]


def test_isnull_and_null_comparisons(authors: list[Author]) -> None:
    assert names(Author.objects.filter(score__isnull=True)) == ["bob"]
    assert names(Author.objects.filter(score__isnull=False)) == ["Alice", "Carol", "Дмитрий"]
    # filter(x=None) is IS NULL for non-JSON fields
    assert names(Author.objects.filter(score=None)) == ["bob"]
    # SQL three-valued logic: NULL is neither < 3 nor >= 3
    assert names(Author.objects.filter(score__lt=3)) == ["Carol", "Дмитрий"]
    # exclude() keeps NULL rows: NOT (score < 3 AND score IS NOT NULL)
    assert names(Author.objects.exclude(score__lt=3)) == ["Alice", "bob"]
    assert names(Author.objects.filter(~Q(score__lt=3), score__isnull=False)) == ["Alice"]


def test_exclude_on_nullable_field_matches_sql(authors: list[Author]) -> None:
    # NOT (score = 2.0) is UNKNOWN for bob, Django adds "OR score IS NULL" for exclude()
    assert names(Author.objects.exclude(score=2.0)) == ["Alice", "bob", "Дмитрий"]
    assert names(Author.objects.filter(~Q(score=2.0))) == ["Alice", "bob", "Дмитрий"]


def test_q_objects(authors: list[Author]) -> None:
    assert names(Author.objects.filter(Q(rating=5) | Q(name="bob"))) == ["Alice", "bob"]
    assert names(Author.objects.filter(Q(rating=3) & ~Q(name="bob"))) == ["Carol"]
    # XOR in three-valued logic: TRUE XOR UNKNOWN is UNKNOWN (bob), like a native XOR.
    assert names(Author.objects.filter(Q(rating=3) ^ Q(score__gt=1))) == ["Alice"]
    assert names(Author.objects.filter(Q())) == ["Alice", "Carol", "bob", "Дмитрий"]
    assert names(Author.objects.filter(Q(rating=3), name__startswith="C")) == ["Carol"]


def test_f_expressions_in_filters(authors: list[Author]) -> None:
    assert names(Author.objects.filter(rating__gt=F("score"))) == ["Alice", "Carol", "Дмитрий"]
    assert names(Author.objects.filter(score=F("rating") - 1)) == ["Carol", "Дмитрий"]
    assert names(Author.objects.filter(score__gte=F("rating") * 0.5)) == ["Alice", "Carol"]


def test_date_lookups(authors: list[Author]) -> None:
    assert names(Author.objects.filter(birth_date__year=1990)) == ["Alice"]
    assert names(Author.objects.filter(birth_date__year__gte=1985)) == ["Alice", "Carol"]
    assert names(Author.objects.filter(birth_date__month=12)) == ["Carol"]
    assert names(Author.objects.filter(birth_date__day=15)) == ["Alice"]
    assert names(Author.objects.filter(birth_date__week_day=5)) == ["Alice"]  # Thursday
    assert names(Author.objects.filter(birth_date__iso_week_day=4)) == ["Alice"]
    assert names(Author.objects.filter(birth_date__quarter=4)) == ["Carol"]
    assert names(Author.objects.filter(birth_date__lt=datetime.date(1989, 1, 1))) == ["Carol"]


def test_datetime_lookups_respect_time_zone() -> None:
    # 2026-01-01 23:30 in Moscow is 20:30 UTC
    when = timezone.make_aware(datetime.datetime(2026, 1, 1, 23, 30))
    Event.objects.create(name="late", when=when)
    assert Event.objects.filter(when__date=datetime.date(2026, 1, 1)).count() == 1
    assert Event.objects.filter(when__hour=23).count() == 1
    assert Event.objects.filter(when__minute=30).count() == 1
    assert Event.objects.filter(when__gte=when - datetime.timedelta(seconds=1)).count() == 1
    with timezone.override(datetime.UTC):
        assert Event.objects.filter(when__hour=20).count() == 1


def test_uuid_lookups() -> None:
    author = Author.objects.create(name="A")
    article = Article.objects.create(title="T", author=author)
    assert Article.objects.get(uid=article.uid) == article
    assert Article.objects.filter(uid=str(article.uid)).count() == 1
    assert Article.objects.filter(uid__startswith=article.uid.hex[:6]).count() == 1
    item = Item.objects.create(name="i")
    assert Item.objects.get(pk=str(item.pk)) == item


def test_json_lookups() -> None:
    Author.objects.create(
        name="A", metadata={"lang": "ru", "tags": ["x", "y"], "n": 1, "nested": {"k": None}}
    )
    Author.objects.create(name="B", metadata={"lang": "en", "n": 2.5})
    Author.objects.create(name="C", metadata={})
    assert names(Author.objects.filter(metadata__lang="ru")) == ["A"]
    assert names(Author.objects.filter(metadata__n__gt=1)) == ["B"]
    assert names(Author.objects.filter(metadata__tags__1="y")) == ["A"]
    assert names(Author.objects.filter(metadata__has_key="lang")) == ["A", "B"]
    assert names(Author.objects.filter(metadata__has_keys=["lang", "tags"])) == ["A"]
    assert names(Author.objects.filter(metadata__has_any_keys=["tags", "n"])) == ["A", "B"]
    assert names(Author.objects.filter(metadata__contains={"lang": "en"})) == ["B"]
    assert names(
        Author.objects.filter(metadata__contained_by={"lang": "en", "n": 2.5, "x": 1})
    ) == ["B", "C"]
    assert names(Author.objects.filter(metadata__nested__k=None)) == ["A"]
    assert names(Author.objects.filter(metadata__nested__k__isnull=True)) == ["B", "C"]
    assert names(Author.objects.filter(metadata__lang__icontains="R")) == ["A"]
    assert names(Author.objects.filter(metadata={})) == ["C"]


def test_json_null_is_not_sql_null() -> None:
    from django.db import models
    from django.db.models import JSONField, Value

    Record.objects.create(name="sql-null", data=None)
    Record.objects.create(name="json-null", data=Value(None, JSONField()))
    Record.objects.create(name="value", data={"a": 1})
    # Django 6.1 added JSONNull(); before it, exact=None meant JSON null.
    json_null = models.JSONNull() if hasattr(models, "JSONNull") else None
    assert [r.name for r in Record.objects.filter(data=json_null)] == ["json-null"]
    assert [r.name for r in Record.objects.filter(data__isnull=True)] == ["sql-null"]
    assert Record.objects.get(name="json-null").data is None


def test_lookups_across_relations() -> None:
    ann = Author.objects.create(name="Ann", rating=5)
    bob = Author.objects.create(name="Bob", rating=1)
    news = Tag.objects.create(slug="news", title="News")
    first = Article.objects.create(title="First", author=ann, editor=bob)
    Article.objects.create(title="Second", author=bob)
    first.tags.add(news)
    assert [a.title for a in Article.objects.filter(author__name="Ann")] == ["First"]
    assert [a.title for a in Article.objects.filter(author__rating__gte=1).order_by("title")] == [
        "First",
        "Second",
    ]
    assert [a.title for a in Article.objects.filter(editor__isnull=True)] == ["Second"]
    assert [a.title for a in Article.objects.filter(tags__title__startswith="Ne")] == ["First"]
    assert names(Author.objects.filter(articles__title="Second")) == ["Bob"]
    assert names(Author.objects.filter(edited_articles__isnull=False)) == ["Bob"]
    assert names(Author.objects.filter(articles__tags=news)) == ["Ann"]
    assert [t.slug for t in Tag.objects.filter(articles__author__name="Ann")] == ["news"]
