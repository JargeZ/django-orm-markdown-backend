"""Demo content (docs/spec/11-testing.md DEMO-002). Seeding is idempotent."""

from __future__ import annotations

import datetime
import decimal

from django.db import transaction
from django.utils import timezone

from demo.blog.models import Author, Comment, Post, Tag
from demo.catalog.models import Category, DigitalProduct, Product, Review
from demo.wiki.models import FeatureFlag, Page, Prompt


def seed() -> bool:
    """Create the demo content unless it exists. Return True when something was created."""
    if Author.objects.exists():
        return False
    using = Author.objects.db
    with transaction.atomic(using=using):
        _blog()
        _catalog()
        _wiki()
    return True


def _blog() -> None:
    ann = Author.objects.create(name="Ann Writer", email="ann@example.com", is_staff=True)
    bob = Author.objects.create(
        name="Bob Editor", email="bob@example.com", website="https://example.com"
    )
    tags = {
        slug: Tag.objects.create(slug=slug, name=slug.title())
        for slug in ["django", "git", "markdown"]
    }
    now = timezone.now()
    hello = Post.objects.create(
        title="Hello, Markdown backend",
        slug="hello-markdown-backend",
        author=ann,
        status=Post.Status.PUBLISHED,
        published_at=now - datetime.timedelta(days=3),
        rating=decimal.Decimal("4.5"),
        meta={"reading_minutes": 3, "series": "intro"},
        body=(
            "# Why files\n\nEvery row of this blog is a Markdown file in a git repository.\n\n"
            "## What you get\n\n- history for free\n- edits from any editor\n"
            "- review in pull requests\n\n"
            "See also [[blog_post/2]]."
        ),
    )
    hello.tags.set([tags["django"], tags["markdown"]])
    workflow = Post.objects.create(
        title="Editing content with git",
        slug="editing-content-with-git",
        author=bob,
        status=Post.Status.DRAFT,
        meta={"reading_minutes": 5},
        body="Clone the content repository, edit a file, push.\n\n```bash\ngit push\n```",
    )
    workflow.tags.set([tags["git"]])
    first = Comment.objects.create(
        post=hello, author_name="Reader", text="Nice idea!", approved=True
    )
    Comment.objects.create(
        post=hello, author_name="Ann Writer", text="Thanks.", approved=True, reply_to=first
    )


def _catalog() -> None:
    books = Category.objects.create(name="Books", slug="books")
    ebooks = Category.objects.create(name="E-books", slug="e-books", parent=books)
    tools = Category.objects.create(name="Tools", slug="tools")
    guide = Product.objects.create(
        sku="BK-001",
        name="Django Guide",
        category=books,
        price=decimal.Decimal("29.90"),
        stock=12,
        weight_kg=0.8,
        attributes={"pages": 420, "cover": "hard"},
        available_from=datetime.date(2026, 1, 15),
    )
    Product.objects.create(
        sku="TL-001", name="Markdown Pen", category=tools, price=decimal.Decimal("3.50"), stock=100
    )
    DigitalProduct.objects.create(
        sku="EB-001",
        name="Git Pocket Book",
        category=ebooks,
        price=decimal.Decimal("9.99"),
        download_url="https://example.com/git.pdf",
        size_mb=4.2,
    )
    Review.objects.create(
        product=guide, author_email="reader@example.com", rating=5, text="Clear and short."
    )
    Review.objects.create(product=guide, author_email="critic@example.com", rating=3)


def _wiki() -> None:
    home = Page.objects.create(
        title="Home", content="# Welcome\n\nStart with [[wiki_page]] pages below."
    )
    Page.objects.create(
        title="Deployment", parent=home, content="# Deployment\n\n1. Build\n2. Ship"
    )
    Prompt.objects.create(
        name="summarize",
        description="Summarize a document",
        template="Summarize the text below in {{ sentences }} sentences:\n\n{{ text }}",
        temperature=0.2,
    )
    FeatureFlag.objects.create(
        key="new-editor",
        enabled=True,
        rollout_percent=25,
        rules=[{"group": "staff"}],
        cooldown=datetime.timedelta(hours=1),
        note="Gradual rollout.",
    )
    FeatureFlag.objects.create(key="dark-mode", enabled=False)
