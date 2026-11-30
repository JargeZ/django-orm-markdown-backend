"""Models of the test suite: every field type, relations, inheritance and constraints."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from django_markdown_backend.fields import MarkdownField, YAMLField
from django_markdown_backend.models import MarkdownModelMixin


class Author(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=100, unique=True)
    email = models.EmailField(blank=True)
    birth_date = models.DateField(null=True, blank=True)
    rating = models.IntegerField(default=0)
    score = models.FloatField(null=True, blank=True)
    balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    created = models.DateTimeField(default=timezone.now)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Tag(MarkdownModelMixin, models.Model):
    slug = models.SlugField(primary_key=True)
    title = models.CharField(max_length=50)

    def __str__(self) -> str:
        return self.slug


class Article(MarkdownModelMixin, models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    title = models.CharField(max_length=200)
    author = models.ForeignKey(Author, models.CASCADE, related_name="articles")
    editor = models.ForeignKey(
        Author, models.SET_NULL, null=True, blank=True, related_name="edited_articles"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="articles")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)
    uid = models.UUIDField(default=uuid.uuid4, unique=True)
    body = MarkdownField(blank=True)
    # A relation to a model of another database: stored as a plain id (FMT-016).
    owner = models.ForeignKey(
        "auth.User",
        models.DO_NOTHING,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="+",
    )

    def __str__(self) -> str:
        return self.title


class Comment(MarkdownModelMixin, models.Model):
    article = models.ForeignKey(Article, models.CASCADE, related_name="comments")
    text = models.TextField()
    parent = models.ForeignKey(
        "self", models.CASCADE, null=True, blank=True, related_name="replies"
    )
    likes = models.IntegerField(default=0)


class Profile(MarkdownModelMixin, models.Model):
    author = models.OneToOneField(Author, models.CASCADE, primary_key=True)
    bio = models.TextField(blank=True)


class Place(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=50)
    address = models.CharField(max_length=80, blank=True)


class Restaurant(Place):
    serves_pizza = models.BooleanField(default=False)


class Event(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=50)
    when = models.DateTimeField()
    day = models.DateField(null=True, blank=True)
    starts = models.TimeField(null=True, blank=True)
    duration = models.DurationField(null=True, blank=True)
    payload = models.BinaryField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)


class Stock(MarkdownModelMixin, models.Model):
    code = models.CharField(max_length=20)
    region = models.CharField(max_length=20)
    quantity = models.IntegerField(default=0)
    active = models.BooleanField(default=True)
    label = models.CharField(max_length=20, null=True, blank=True)

    class Meta:
        unique_together = [("code", "region")]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=0), name="stock_quantity_gte_0"),
            models.UniqueConstraint(
                fields=["label"], condition=Q(active=True), name="unique_active_label"
            ),
        ]


class Note(MarkdownModelMixin, models.Model):
    """A model with a body schema: the body needs one top-level section."""

    title = models.CharField(max_length=100)
    content = MarkdownField(
        blank=True,
        document_schema={
            "sections": [{"header": {"pattern": ".+"}, "maxContains": 1}],
            "additionalSections": False,
        },
    )


class Record(MarkdownModelMixin, models.Model):
    """Every kind of body section (FMT-011..FMT-016)."""

    name = models.CharField(max_length=50, blank=True)
    summary = models.TextField(blank=True)
    details = models.TextField(null=True, blank=True)
    intro = MarkdownField(blank=True)
    outro = MarkdownField(null=True, blank=True)
    data = models.JSONField(null=True, blank=True)
    config = YAMLField(default=dict, blank=True)
    blob = models.BinaryField(null=True, blank=True)
    author = models.ForeignKey(Author, models.DO_NOTHING, null=True, blank=True, related_name="+")
    tag = models.ForeignKey(Tag, models.SET_NULL, null=True, blank=True, related_name="records")
    code = models.CharField(max_length=20, null=True, blank=True)
    amount = models.IntegerField(null=True, blank=True)
    flag = models.BooleanField(null=True)
    day = models.DateField(null=True, blank=True)


# Models of Django's aggregation tests (tests/aggregation/models.py), trimmed.
class Publisher(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=255)
    num_awards = models.IntegerField()
    duration = models.DurationField(blank=True, null=True)

    def __str__(self) -> str:
        return self.name


class Writer(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=100)
    age = models.IntegerField()
    friends = models.ManyToManyField("self", blank=True)

    def __str__(self) -> str:
        return self.name


class Book(MarkdownModelMixin, models.Model):
    isbn = models.CharField(max_length=9)
    name = models.CharField(max_length=255)
    pages = models.IntegerField()
    rating = models.FloatField()
    price = models.DecimalField(decimal_places=2, max_digits=6)
    authors = models.ManyToManyField(Writer, related_name="books")
    contact = models.ForeignKey(Writer, models.CASCADE, related_name="book_contact_set")
    publisher = models.ForeignKey(Publisher, models.CASCADE, related_name="books")
    pubdate = models.DateField()

    def __str__(self) -> str:
        return self.name


class Store(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=255)
    books = models.ManyToManyField(Book, related_name="stores")
    original_opening = models.DateTimeField()
    friday_night_closing = models.TimeField()

    def __str__(self) -> str:
        return self.name


# M2M with an explicit through model (Django's m2m_through tests).
class Group(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=128)
    members = models.ManyToManyField(Author, through="Membership", related_name="member_groups")

    class Meta:
        ordering = ["name"]


class Membership(MarkdownModelMixin, models.Model):
    author = models.ForeignKey(Author, models.CASCADE)
    group = models.ForeignKey(Group, models.CASCADE)
    joined = models.DateField(null=True, blank=True)
    invite_reason = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["joined", "pk"]


class ActiveAuthor(Author):
    """A proxy model (Django's proxy_models tests)."""

    class Meta:
        proxy = True
        ordering = ["-rating"]


class Item(MarkdownModelMixin, models.Model):
    """A model with a UUID primary key and a self-referential nullable FK (null_fk tests)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=50)
    parent = models.ForeignKey("self", models.CASCADE, null=True, blank=True, related_name="kids")
    position = models.IntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]
