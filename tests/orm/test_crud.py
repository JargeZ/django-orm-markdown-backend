"""Basic CRUD through the ORM (Django tests: basic, get_or_create, bulk_create, update)."""

from __future__ import annotations

import datetime
import decimal
import uuid

import pytest
from django.core.exceptions import MultipleObjectsReturned, ObjectDoesNotExist
from django.db import IntegrityError
from django.utils import timezone

from tests.testapp.models import Article, Author, Comment, Event, Item, Profile, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


def make_author(name: str = "Ann", **kwargs: object) -> Author:
    return Author.objects.create(name=name, **kwargs)


def test_create_assigns_sequential_auto_pk() -> None:
    first, second = make_author("Ann"), make_author("Bob")
    assert (first.pk, second.pk) == (1, 2)
    assert Author.objects.count() == 2


def test_auto_pk_follows_the_maximum() -> None:
    Author.objects.create(id=10, name="Ten")
    assert make_author("Next").pk == 11


def test_get_returns_typed_values() -> None:
    created = make_author(
        birth_date=datetime.date(1990, 5, 1),
        rating=4,
        score=1.5,
        balance=decimal.Decimal("12.50"),
        is_active=False,
        metadata={"langs": ["ru", "en"], "n": 1},
    )
    author = Author.objects.get(pk=created.pk)
    assert author.name == "Ann"
    assert author.birth_date == datetime.date(1990, 5, 1)
    assert author.rating == 4
    assert author.score == 1.5
    assert author.balance == decimal.Decimal("12.50")
    assert author.is_active is False
    assert author.metadata == {"langs": ["ru", "en"], "n": 1}
    assert author.created == created.created
    assert timezone.is_aware(author.created)


def test_get_errors() -> None:
    with pytest.raises(Author.DoesNotExist):
        Author.objects.get(name="nobody")
    assert issubclass(Author.DoesNotExist, ObjectDoesNotExist)
    make_author("Ann", rating=1)
    make_author("Bob", rating=1)
    with pytest.raises(MultipleObjectsReturned):
        Author.objects.get(rating=1)


def test_save_updates_existing_row() -> None:
    author = make_author()
    author.name = "Anna"
    author.rating = 7
    author.save()
    assert Author.objects.get(pk=author.pk).name == "Anna"
    assert Author.objects.count() == 1


def test_save_update_fields() -> None:
    author = make_author(rating=1)
    Author.objects.filter(pk=author.pk).update(name="Changed elsewhere")
    author.rating = 2
    author.save(update_fields=["rating"])
    fresh = Author.objects.get(pk=author.pk)
    assert (fresh.name, fresh.rating) == ("Changed elsewhere", 2)


def test_refresh_from_db() -> None:
    author = make_author(rating=1)
    Author.objects.filter(pk=author.pk).update(rating=5)
    author.refresh_from_db()
    assert author.rating == 5


def test_delete_instance_and_queryset() -> None:
    a, b, c = make_author("A"), make_author("B"), make_author("C")
    a.delete()
    assert list(Author.objects.values_list("name", flat=True)) == ["B", "C"]
    deleted, per_model = Author.objects.filter(name__in=["B", "C"]).delete()
    assert deleted == 2
    assert per_model == {"testapp.Author": 2}
    assert not Author.objects.exists()
    assert b.pk and c.pk


def test_delete_cascades_and_sets_null() -> None:
    ann, bob = make_author("Ann"), make_author("Bob")
    article = Article.objects.create(title="T", author=ann, editor=bob)
    Comment.objects.create(article=article, text="hi")
    bob.delete()
    article.refresh_from_db()
    assert article.editor is None
    ann.delete()
    assert not Article.objects.exists()
    assert not Comment.objects.exists()


def test_get_or_create_and_update_or_create() -> None:
    author, created = Author.objects.get_or_create(name="Ann", defaults={"rating": 3})
    assert created and author.rating == 3
    again, created = Author.objects.get_or_create(name="Ann", defaults={"rating": 9})
    assert not created and again.pk == author.pk and again.rating == 3
    updated, created = Author.objects.update_or_create(name="Ann", defaults={"rating": 9})
    assert not created and updated.rating == 9
    other, created = Author.objects.update_or_create(name="Bob", create_defaults={"rating": 1})
    assert created and other.rating == 1


def test_bulk_create_returns_pks() -> None:
    authors = Author.objects.bulk_create([Author(name=f"A{i}") for i in range(5)])
    assert [a.pk for a in authors] == [1, 2, 3, 4, 5]
    assert Author.objects.count() == 5


def test_bulk_create_ignore_conflicts_is_not_supported_silently() -> None:
    make_author("Ann")
    with pytest.raises(IntegrityError):
        Author.objects.bulk_create([Author(name="Ann")])


def test_bulk_update() -> None:
    authors = Author.objects.bulk_create([Author(name=f"A{i}") for i in range(3)])
    for index, author in enumerate(authors):
        author.rating = index * 10
    assert Author.objects.bulk_update(authors, ["rating"]) == 3
    assert list(Author.objects.order_by("pk").values_list("rating", flat=True)) == [0, 10, 20]


def test_queryset_update_returns_matched_count() -> None:
    make_author("A", rating=1)
    make_author("B", rating=1)
    make_author("C", rating=2)
    assert Author.objects.filter(rating=1).update(is_active=False) == 2
    assert Author.objects.filter(is_active=False).count() == 2
    assert Author.objects.filter(rating=5).update(is_active=False) == 0


def test_in_bulk_first_last_exists() -> None:
    a, b = make_author("A"), make_author("B")
    assert Author.objects.in_bulk([a.pk, b.pk, 99]) == {a.pk: a, b.pk: b}
    assert Author.objects.in_bulk(["A"], field_name="name") == {"A": a}
    assert Author.objects.first() == a
    assert Author.objects.last() == b
    assert Author.objects.filter(name="B").exists()
    assert not Author.objects.filter(name="Z").exists()
    assert Author.objects.none().count() == 0


def test_iterator_and_slicing() -> None:
    Author.objects.bulk_create([Author(name=f"A{i:02}") for i in range(12)])
    assert [a.name for a in Author.objects.iterator(chunk_size=5)][:3] == ["A00", "A01", "A02"]
    assert [a.name for a in Author.objects.all()[2:4]] == ["A02", "A03"]
    assert Author.objects.all()[5].name == "A05"
    assert [a.name for a in Author.objects.order_by("-name")[:2]] == ["A11", "A10"]
    assert Author.objects.all()[10:].count() == 2


def test_earliest_latest() -> None:
    old = make_author("Old", birth_date=datetime.date(1950, 1, 1))
    young = make_author("Young", birth_date=datetime.date(2000, 1, 1))
    make_author("Unknown")
    assert Author.objects.filter(birth_date__isnull=False).earliest("birth_date") == old
    assert Author.objects.filter(birth_date__isnull=False).latest("birth_date") == young


def test_string_primary_key() -> None:
    Tag.objects.create(slug="news", title="News")
    tag = Tag.objects.get(pk="news")
    tag.title = "Updated"
    tag.save()
    assert Tag.objects.get(slug="news").title == "Updated"
    assert Tag.objects.count() == 1


def test_uuid_primary_key_and_self_fk() -> None:
    root = Item.objects.create(name="root")
    child = Item.objects.create(name="child", parent=root, position=1)
    assert isinstance(root.pk, uuid.UUID)
    assert Item.objects.get(pk=child.pk).parent == root
    assert list(root.kids.all()) == [child]


def test_one_to_one_primary_key() -> None:
    author = make_author()
    Profile.objects.create(author=author, bio="Writes")
    assert Author.objects.get(pk=author.pk).profile.bio == "Writes"
    assert Profile.objects.get(pk=author.pk).author == author


def test_date_time_binary_and_duration_round_trip() -> None:
    when = timezone.make_aware(datetime.datetime(2026, 11, 28, 10, 30, 15, 123456))
    event = Event.objects.create(
        name="Launch",
        when=when,
        day=datetime.date(2026, 11, 28),
        starts=datetime.time(10, 30),
        duration=datetime.timedelta(hours=1, minutes=30, microseconds=5),
        payload=b"\x00\x01binary\xff",
        notes="Line one\nLine two",
    )
    fresh = Event.objects.get(pk=event.pk)
    assert fresh.when == when
    assert fresh.day == datetime.date(2026, 11, 28)
    assert fresh.starts == datetime.time(10, 30)
    assert fresh.duration == datetime.timedelta(hours=1, minutes=30, microseconds=5)
    assert fresh.payload is not None and bytes(fresh.payload) == b"\x00\x01binary\xff"
    assert fresh.notes == "Line one\nLine two"


def test_values_and_values_list() -> None:
    make_author("Ann", rating=3)
    make_author("Bob", rating=5)
    assert list(Author.objects.values("name", "rating")) == [
        {"name": "Ann", "rating": 3},
        {"name": "Bob", "rating": 5},
    ]
    assert list(Author.objects.values_list("name", "rating")) == [("Ann", 3), ("Bob", 5)]
    named = Author.objects.values_list("name", named=True).first()
    assert named is not None and named.name == "Ann"


def test_only_and_defer() -> None:
    make_author("Ann", rating=3)
    author = Author.objects.only("name").get()
    assert author.get_deferred_fields() >= {"rating", "metadata"}
    assert author.rating == 3
    deferred = Author.objects.defer("metadata").get()
    assert "metadata" in deferred.get_deferred_fields()


def test_dates_and_datetimes() -> None:
    make_author("A", birth_date=datetime.date(1990, 5, 1))
    make_author("B", birth_date=datetime.date(1990, 7, 1))
    make_author("C", birth_date=datetime.date(1991, 1, 1))
    assert list(Author.objects.dates("birth_date", "year")) == [
        datetime.date(1990, 1, 1),
        datetime.date(1991, 1, 1),
    ]
    newest = next(iter(Author.objects.dates("birth_date", "month", order="DESC")))
    assert newest == datetime.date(1991, 1, 1)
    when = timezone.make_aware(datetime.datetime(2026, 1, 1, 23, 30))
    Event.objects.create(name="e", when=when)
    days = list(Event.objects.datetimes("when", "day"))
    assert days == [timezone.make_aware(datetime.datetime(2026, 1, 1))]
