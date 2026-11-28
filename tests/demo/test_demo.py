"""The demo project as part of the test suite (docs/spec/11-testing.md DEMO-003)."""

from __future__ import annotations

import datetime
from typing import Any

import pytest
from django.contrib import admin
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from demo.blog.models import Comment, Post, Tag
from demo.catalog.models import Category, Product
from demo.seed import seed
from demo.wiki.models import FeatureFlag, Page, Prompt

pytestmark = pytest.mark.django_db(databases=["default", "markdown"])

CONTENT_APPS = {"blog", "catalog", "wiki"}


@pytest.fixture
def client_admin() -> Client:
    user = User.objects.create_superuser("admin", "admin@localhost", "admin")
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def seeded() -> None:
    assert seed() is True


def content_models() -> list[Any]:
    return [model for model in admin.site._registry if model._meta.app_label in CONTENT_APPS]


def test_seed_is_idempotent(seeded: None) -> None:
    assert seed() is False
    assert Post.objects.count() == 2
    hello = Post.objects.get(slug="hello-markdown-backend")
    assert sorted(t.slug for t in hello.tags.all()) == ["django", "markdown"]
    assert hello.body.startswith("# Why files")
    assert Comment.objects.filter(reply_to__isnull=False).count() == 1
    assert Product.objects.filter(category__parent__slug="books").count() == 1
    assert Page.objects.get(title="Deployment").parent == Page.objects.get(title="Home")


def test_every_admin_page_renders(seeded: None, client_admin: Client) -> None:
    for model in content_models():
        info = model._meta.app_label, model._meta.model_name
        changelist = reverse("admin:{}_{}_changelist".format(*info))
        assert client_admin.get(changelist).status_code == 200, changelist
        assert client_admin.get(changelist, {"q": "a"}).status_code == 200, changelist
        assert client_admin.get(reverse("admin:{}_{}_add".format(*info))).status_code == 200
        obj = model.objects.first()
        if obj is None:
            continue
        for view in ("change", "delete", "history"):
            url = reverse(f"admin:{info[0]}_{info[1]}_{view}", args=[obj.pk])
            assert client_admin.get(url).status_code == 200, url


def test_admin_filters_and_date_hierarchy(seeded: None, client_admin: Client) -> None:
    url = reverse("admin:blog_post_changelist")
    for params in (
        {"status__exact": "published"},
        {"author__id__exact": "1"},
        {"tags__slug__exact": "git"},
        {"published_at__year": str(datetime.date.today().year)},
        {"o": "-3"},
    ):
        response = client_admin.get(url, params)
        assert response.status_code == 200, params
    published = client_admin.get(url, {"status__exact": "published"})
    assert published.context["cl"].result_count == 1
    assert (
        client_admin.get(
            reverse("admin:catalog_product_changelist"), {"category__id__exact": "1"}
        ).status_code
        == 200
    )


def test_admin_add_change_delete(seeded: None, client_admin: Client) -> None:
    response = client_admin.post(
        reverse("admin:blog_tag_add"), {"slug": "admin-made", "name": "Admin made"}
    )
    assert response.status_code == 302
    assert Tag.objects.get(pk="admin-made").name == "Admin made"
    flag = FeatureFlag.objects.get(pk="dark-mode")
    response = client_admin.post(
        reverse("admin:wiki_featureflag_change", args=[flag.pk]),
        {
            "key": "dark-mode",
            "enabled": "on",
            "rollout_percent": "50",
            "rules": '[{"group": "beta"}]',
            "expires_at_0": "",
            "expires_at_1": "",
            "cooldown": "",
            "note": "Now on.",
        },
    )
    assert response.status_code == 302, response.content[:2000]
    flag.refresh_from_db()
    assert (flag.enabled, flag.rollout_percent, flag.rules, flag.note) == (
        True,
        50,
        [{"group": "beta"}],
        "Now on.",
    )
    response = client_admin.post(
        reverse("admin:wiki_prompt_delete", args=["summarize"]), {"post": "yes"}
    )
    assert response.status_code == 302
    assert not Prompt.objects.exists()


def test_admin_changelist_edit_and_bulk_delete(seeded: None, client_admin: Client) -> None:
    url = reverse("admin:blog_comment_changelist")
    ids = [str(pk) for pk in Comment.objects.values_list("pk", flat=True)]
    response = client_admin.post(
        url, {"action": "delete_selected", "_selected_action": ids, "post": "yes"}
    )
    assert response.status_code == 302
    assert not Comment.objects.exists()


def test_protected_relation_blocks_delete(seeded: None, client_admin: Client) -> None:
    books = Category.objects.get(slug="books")
    response = client_admin.get(reverse("admin:catalog_category_delete", args=[books.pk]))
    assert response.status_code == 200
    assert (
        b"protected" in response.content.lower()
        or b"would require deleting" in response.content.lower()
    )
