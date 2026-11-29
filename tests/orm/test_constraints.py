"""Constraints enforced on write (Django tests: constraints, model_fields null, unique)."""

from __future__ import annotations

import re

import pytest
from django.db import IntegrityError, transaction

from tests.testapp.models import Article, Author, Stock, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


def test_not_null() -> None:
    author = Author.objects.create(name="A")
    with (
        pytest.raises(
            IntegrityError, match=re.escape("NOT NULL constraint failed: testapp_article.title")
        ),
        transaction.atomic(using="markdown"),
    ):
        Article.objects.create(title=None, author=author)  # type: ignore[misc]
    with pytest.raises(IntegrityError, match="NOT NULL"), transaction.atomic(using="markdown"):
        Article.objects.create(title="x", author_id=None)  # type: ignore[misc]


def test_unique_field_on_insert_and_update() -> None:
    Author.objects.create(name="A")
    with (
        pytest.raises(
            IntegrityError, match=re.escape("UNIQUE constraint failed: testapp_author.name")
        ),
        transaction.atomic(using="markdown"),
    ):
        Author.objects.create(name="A")
    b = Author.objects.create(name="B")
    with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
        Author.objects.filter(pk=b.pk).update(name="A")
    assert Author.objects.get(pk=b.pk).name == "B"


def test_unique_within_one_statement() -> None:
    with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
        Author.objects.bulk_create([Author(name="same"), Author(name="same")])
    assert not Author.objects.exists()
    Author.objects.bulk_create([Author(name="x"), Author(name="y")])
    with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
        Author.objects.all().update(name="z")
    assert sorted(Author.objects.values_list("name", flat=True)) == ["x", "y"]


def test_duplicate_primary_key() -> None:
    Tag.objects.create(slug="news", title="News")
    with (
        pytest.raises(
            IntegrityError, match=re.escape("UNIQUE constraint failed: testapp_tag.slug")
        ),
        transaction.atomic(using="markdown"),
    ):
        Tag.objects.create(slug="news", title="Other")
    assert Tag.objects.get(pk="news").title == "News"


def test_unique_together_and_conditional_unique() -> None:
    Stock.objects.create(code="A", region="eu", label="L1")
    Stock.objects.create(code="A", region="us")
    with (
        pytest.raises(IntegrityError, match=re.escape("testapp_stock.code, testapp_stock.region")),
        transaction.atomic(using="markdown"),
    ):
        Stock.objects.create(code="A", region="eu")
    # unique_active_label: the label must be unique among active rows only
    Stock.objects.create(code="B", region="eu", label="L1", active=False)
    with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
        Stock.objects.create(code="C", region="eu", label="L1", active=True)
    # NULL labels never collide
    Stock.objects.create(code="D", region="eu", label=None)
    Stock.objects.create(code="E", region="eu", label=None)


def test_check_constraint() -> None:
    with (
        pytest.raises(IntegrityError, match="CHECK constraint failed: stock_quantity_gte_0"),
        transaction.atomic(using="markdown"),
    ):
        Stock.objects.create(code="A", region="eu", quantity=-1)
    stock = Stock.objects.create(code="A", region="eu", quantity=1)
    with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
        Stock.objects.filter(pk=stock.pk).update(quantity=-5)


def test_failed_statement_leaves_no_trace() -> None:
    with transaction.atomic(using="markdown"):
        Author.objects.create(name="first")
        with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
            Author.objects.bulk_create([Author(name="second"), Author(name="first")])
        assert list(Author.objects.values_list("name", flat=True)) == ["first"]


def test_validate_constraints_through_model_validation() -> None:
    from django.core.exceptions import ValidationError

    Stock.objects.create(code="A", region="eu")
    with pytest.raises(ValidationError):
        Stock(code="A", region="eu").full_clean()
    with pytest.raises(ValidationError):
        Stock(code="Z", region="eu", quantity=-1).validate_constraints()
