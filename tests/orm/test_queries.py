"""Ordering, distinct, relations, inheritance and subqueries (Django tests: ordering, queries,
many_to_one, many_to_many, m2m_through, one_to_one, model_inheritance, proxy_models,
select_related, prefetch_related, filtered_relation, null_fk)."""

from __future__ import annotations

import datetime
import sys

import pytest
from django.db import NotSupportedError
from django.db.models import (
    Count,
    Exists,
    F,
    FilteredRelation,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    functions,
)
from django.db.models.functions import Lower

from tests.testapp.models import (
    ActiveAuthor,
    Article,
    Author,
    Comment,
    Group,
    Item,
    Membership,
    Place,
    Restaurant,
    Tag,
)

pytestmark = pytest.mark.django_db(databases=["markdown"])


@pytest.fixture
def data() -> dict[str, object]:
    ann = Author.objects.create(name="Ann", rating=5, score=1.0)
    bob = Author.objects.create(name="Bob", rating=2, score=None)
    cid = Author.objects.create(name="cid", rating=2, score=3.0)
    news = Tag.objects.create(slug="news", title="News")
    tech = Tag.objects.create(slug="tech", title="Tech")
    a1 = Article.objects.create(title="Alpha", author=ann, views=10, status="published")
    a2 = Article.objects.create(title="Beta", author=ann, editor=bob, views=5)
    a3 = Article.objects.create(title="Gamma", author=bob, views=7, status="published")
    a1.tags.add(news, tech)
    a2.tags.add(news)
    Comment.objects.create(article=a1, text="first", likes=3)
    Comment.objects.create(article=a1, text="second", likes=1)
    Comment.objects.create(article=a3, text="third", likes=0)
    return {
        "ann": ann,
        "bob": bob,
        "cid": cid,
        "news": news,
        "tech": tech,
        "a1": a1,
        "a2": a2,
        "a3": a3,
    }


def titles(queryset: object) -> list[str]:
    return [a.title for a in queryset]  # type: ignore[attr-defined]


def test_default_and_explicit_ordering(data: dict[str, object]) -> None:
    assert [a.name for a in Author.objects.all()] == ["Ann", "Bob", "cid"]  # Meta.ordering
    assert [a.name for a in Author.objects.order_by("-name")] == ["cid", "Bob", "Ann"]
    assert [a.name for a in Author.objects.order_by("rating", "-name")] == ["cid", "Bob", "Ann"]
    assert [a.name for a in Author.objects.order_by(Lower("name").desc())] == ["cid", "Bob", "Ann"]
    assert titles(Article.objects.order_by()) == ["Alpha", "Beta", "Gamma"]  # by pk
    assert [a.name for a in Author.objects.order_by("name").reverse()] == ["cid", "Bob", "Ann"]


def test_nulls_ordering(data: dict[str, object]) -> None:
    assert [a.name for a in Author.objects.order_by("score")] == ["Bob", "Ann", "cid"]
    assert [a.name for a in Author.objects.order_by("-score")] == ["cid", "Ann", "Bob"]
    assert [a.name for a in Author.objects.order_by(F("score").asc(nulls_last=True))] == [
        "Ann",
        "cid",
        "Bob",
    ]
    assert [a.name for a in Author.objects.order_by(F("score").desc(nulls_first=True))] == [
        "Bob",
        "cid",
        "Ann",
    ]


def test_ordering_by_related_fields(data: dict[str, object]) -> None:
    assert titles(Article.objects.order_by("author__name", "-views")) == ["Alpha", "Beta", "Gamma"]
    assert titles(Article.objects.order_by("-author__rating", "title")) == [
        "Alpha",
        "Beta",
        "Gamma",
    ]
    assert titles(Article.objects.order_by("editor__name", "title")) == ["Alpha", "Gamma", "Beta"]


def test_random_ordering(data: dict[str, object]) -> None:
    assert sorted(titles(Article.objects.order_by("?"))) == ["Alpha", "Beta", "Gamma"]


def test_distinct_and_multivalued_joins(data: dict[str, object]) -> None:
    # A join over a multi-valued relation repeats rows, like SQL.
    assert titles(Article.objects.filter(tags__slug__in=["news", "tech"]).order_by("title")) == [
        "Alpha",
        "Alpha",
        "Beta",
    ]
    assert titles(
        Article.objects.filter(tags__slug__in=["news", "tech"]).distinct().order_by("title")
    ) == ["Alpha", "Beta"]
    assert list(Article.objects.values_list("status", flat=True).distinct().order_by("status")) == [
        "draft",
        "published",
    ]


def test_chained_filters_on_multivalued_relations(data: dict[str, object]) -> None:
    # Same filter() call: one tag must match both conditions; chained: any tags.
    assert titles(Article.objects.filter(tags__slug="news", tags__title="Tech")) == []
    assert titles(Article.objects.filter(tags__slug="news").filter(tags__title="Tech")) == ["Alpha"]


def test_select_related_and_prefetch_related(data: dict[str, object]) -> None:
    article = Article.objects.select_related("author", "editor").get(title="Beta")
    assert (
        article.author.name == "Ann" and article.editor is not None and article.editor.name == "Bob"
    )
    nothing = Article.objects.select_related("editor").get(title="Alpha")
    assert nothing.editor is None
    authors = list(Author.objects.prefetch_related("articles__tags").order_by("name"))
    assert [sorted(t.slug for a in au.articles.all() for t in a.tags.all()) for au in authors] == [
        ["news", "news", "tech"],
        [],
        [],
    ]
    prefetched = Author.objects.prefetch_related(
        Prefetch("articles", queryset=Article.objects.filter(views__gt=6), to_attr="popular")
    ).get(name="Ann")
    assert titles(prefetched.popular) == ["Alpha"]


def test_reverse_relations_and_related_managers(data: dict[str, object]) -> None:
    ann, news = data["ann"], data["news"]
    assert isinstance(ann, Author) and isinstance(news, Tag)
    assert titles(ann.articles.order_by("title")) == ["Alpha", "Beta"]
    assert titles(news.articles.order_by("title")) == ["Alpha", "Beta"]
    created = ann.articles.create(title="Delta")
    assert created.author == ann
    news.articles.remove(created)
    news.articles.add(created)
    assert news.articles.count() == 3
    news.articles.clear()
    assert news.articles.count() == 0
    news.articles.set([created])
    assert titles(news.articles.all()) == ["Delta"]


def test_m2m_through_model(data: dict[str, object]) -> None:
    ann, bob = data["ann"], data["bob"]
    assert isinstance(ann, Author) and isinstance(bob, Author)
    group = Group.objects.create(name="Writers")
    Membership.objects.create(
        author=ann, group=group, joined=datetime.date(2020, 1, 1), invite_reason="founder"
    )
    group.members.add(bob, through_defaults={"invite_reason": "friend"})
    assert sorted(a.name for a in group.members.all()) == ["Ann", "Bob"]
    assert [g.name for g in ann.member_groups.all()] == ["Writers"]
    assert Author.objects.filter(membership__invite_reason="friend").get() == bob
    assert Membership.objects.filter(group__name="Writers").count() == 2


def test_self_referential_relations() -> None:
    root = Item.objects.create(name="root")
    a = Item.objects.create(name="a", parent=root, position=2)
    b = Item.objects.create(name="b", parent=root, position=1)
    Item.objects.create(name="a1", parent=a, position=1)
    assert [i.name for i in root.kids.all()] == ["b", "a"]
    assert [i.name for i in Item.objects.filter(parent__parent=root)] == ["a1"]
    assert [i.name for i in Item.objects.filter(parent__isnull=True)] == ["root"]
    assert sorted(i.name for i in Item.objects.filter(kids__isnull=False).distinct()) == [
        "a",
        "root",
    ]
    assert b.parent == root


def test_multi_table_inheritance() -> None:
    Place.objects.create(name="Park")
    pizzeria = Restaurant.objects.create(name="Pizzeria", address="Main st", serves_pizza=True)
    assert Restaurant.objects.get(serves_pizza=True).name == "Pizzeria"
    assert sorted(p.name for p in Place.objects.all()) == ["Park", "Pizzeria"]
    place = Place.objects.get(name="Pizzeria")
    assert place.restaurant == pizzeria
    assert Restaurant.objects.filter(address__startswith="Main").count() == 1
    pizzeria.name = "Pizzeria 2"
    pizzeria.save()
    assert Place.objects.get(pk=pizzeria.pk).name == "Pizzeria 2"
    pizzeria.delete()
    assert [p.name for p in Place.objects.all()] == ["Park"]


def test_proxy_model(data: dict[str, object]) -> None:
    # Proxy Meta.ordering is ["-rating"]; ties keep primary key order.
    assert [a.name for a in ActiveAuthor.objects.all()] == ["Ann", "Bob", "cid"]
    proxy = ActiveAuthor.objects.get(name="Ann")
    assert isinstance(proxy, ActiveAuthor) and proxy.pk == Author.objects.get(name="Ann").pk


def test_subqueries(data: dict[str, object]) -> None:
    newest = Article.objects.filter(author=OuterRef("pk")).order_by("-views")
    authors = Author.objects.annotate(top=Subquery(newest.values("title")[:1])).order_by("name")
    assert [(a.name, a.top) for a in authors] == [("Ann", "Alpha"), ("Bob", "Gamma"), ("cid", None)]
    has_published = Article.objects.filter(author=OuterRef("pk"), status="published")
    assert [a.name for a in Author.objects.filter(Exists(has_published))] == ["Ann", "Bob"]
    assert [a.name for a in Author.objects.filter(~Exists(has_published))] == ["cid"]
    editors = Article.objects.filter(editor__isnull=False).values("editor")
    assert [a.name for a in Author.objects.filter(pk__in=editors)] == ["Bob"]
    assert [a.name for a in Author.objects.exclude(pk__in=Article.objects.values("author"))] == [
        "cid"
    ]


def test_in_with_subquery_and_expression(data: dict[str, object]) -> None:
    # x__in=Subquery(...) is every row of the subquery (Django 5.2 keeps the Subquery object).
    editors = Subquery(Article.objects.filter(editor__isnull=False).values("editor"))
    assert [a.name for a in Author.objects.filter(pk__in=editors)] == ["Bob"]
    # x__in=<expression> is `x IN (expression)`: one value (Django's own suite before 6.1).
    wrote = Article.objects.filter(author__in=OuterRef("pk"))
    assert [a.name for a in Author.objects.filter(Exists(wrote)).order_by("name")] == [
        "Ann",
        "Bob",
    ]


def test_filtered_relation(data: dict[str, object]) -> None:
    authors = (
        Author.objects.annotate(
            published=FilteredRelation("articles", condition=Q(articles__status="published"))
        )
        .filter(published__isnull=False)
        .order_by("name")
    )
    assert [a.name for a in authors] == ["Ann", "Bob"]


def test_combinators(data: dict[str, object]) -> None:
    high = Author.objects.filter(rating__gte=5)
    two = Author.objects.filter(rating=2)
    assert sorted(a.name for a in high.union(two)) == ["Ann", "Bob", "cid"]
    assert [a.name for a in two.union(two, all=True).order_by("name")] == [
        "Bob",
        "Bob",
        "cid",
        "cid",
    ]
    assert [a.name for a in Author.objects.intersection(two).order_by("name")] == ["Bob", "cid"]
    assert [a.name for a in Author.objects.difference(two)] == ["Ann"]
    assert list(high.union(two).order_by("-name").values_list("name", flat=True)[:2]) == [
        "cid",
        "Bob",
    ]


def test_values_annotate_group_by(data: dict[str, object]) -> None:
    rows = list(
        Article.objects.values("author__name")
        .annotate(n=Count("pk"), total=Count("comments"))
        .order_by("author__name")
    )
    assert rows == [
        # Count("pk") counts joined rows: Alpha has two comments, Beta none (LEFT JOIN).
        {"author__name": "Ann", "n": 3, "total": 2},
        {"author__name": "Bob", "n": 1, "total": 1},
    ]
    counts = Author.objects.annotate(n=Count("articles")).filter(n__gte=1).order_by("-n", "name")
    assert [(a.name, a.n) for a in counts] == [("Ann", 2), ("Bob", 1)]
    distinct = Author.objects.annotate(t=Count("articles__tags", distinct=True)).get(name="Ann")
    assert distinct.t == 2


@pytest.mark.skipif(not hasattr(functions, "UUID4"), reason="UUID4 and UUID7 are Django 6.1+")
def test_uuid_functions() -> None:
    Author.objects.create(name="Ann")
    four = Author.objects.annotate(u=functions.UUID4()).get()
    assert four.u.version == 4
    seven = Author.objects.annotate(u=functions.UUID7())
    if sys.version_info >= (3, 14):
        assert seven.get().u.version == 7
    else:  # uuid.uuid7() is new in Python 3.14
        with pytest.raises(NotSupportedError, match=r"Python 3\.14"):
            seven.get()
