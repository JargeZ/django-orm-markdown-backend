from __future__ import annotations

import pytest

from tests.testapp.models import Article, Author, Tag

pytestmark = pytest.mark.django_db(databases=["markdown"])


def test_create_and_read() -> None:
    author = Author.objects.create(name="Ann", rating=3)
    assert author.pk == 1
    Article.objects.create(title="Hello", author=author, body="# Hi\n\nText")
    assert Author.objects.get(pk=1).name == "Ann"
    article = Article.objects.select_related("author").get(title="Hello")
    assert article.author.name == "Ann"
    assert article.body == "# Hi\n\nText"
    tag = Tag.objects.create(slug="news", title="News")
    article.tags.add(tag)
    assert list(Article.objects.filter(tags__slug="news")) == [article]
    assert Author.objects.filter(rating__gte=3).count() == 1
