"""Models of the test suite: every field type, relations, inheritance and constraints."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from django_markdown_backend.fields import MarkdownField


class Author(models.Model):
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


class Tag(models.Model):
    slug = models.SlugField(primary_key=True)
    title = models.CharField(max_length=50)

    def __str__(self) -> str:
        return self.slug


class Article(models.Model):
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

    def __str__(self) -> str:
        return self.title


class Comment(models.Model):
    article = models.ForeignKey(Article, models.CASCADE, related_name="comments")
    text = models.TextField()
    parent = models.ForeignKey(
        "self", models.CASCADE, null=True, blank=True, related_name="replies"
    )
    likes = models.IntegerField(default=0)


class Profile(models.Model):
    author = models.OneToOneField(Author, models.CASCADE, primary_key=True)
    bio = models.TextField(blank=True)


class Place(models.Model):
    name = models.CharField(max_length=50)
    address = models.CharField(max_length=80, blank=True)


class Restaurant(Place):
    serves_pizza = models.BooleanField(default=False)


class Event(models.Model):
    name = models.CharField(max_length=50)
    when = models.DateTimeField()
    day = models.DateField(null=True, blank=True)
    starts = models.TimeField(null=True, blank=True)
    duration = models.DurationField(null=True, blank=True)
    payload = models.BinaryField(null=True, blank=True)


class Stock(models.Model):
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


class Note(models.Model):
    """A model with a body schema: the body needs one top-level section."""

    title = models.CharField(max_length=100)
    content = MarkdownField(
        blank=True,
        document_schema={
            "sections": [{"header": {"pattern": ".+"}, "maxContains": 1}],
            "additionalSections": False,
        },
    )
