"""Blog: authors, posts with Markdown bodies, tags (M2M) and threaded comments."""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from django_markdown_backend.fields import MarkdownField
from django_markdown_backend.models import MarkdownModelMixin


class Author(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    joined = models.DateField(default=timezone.localdate)
    is_staff = models.BooleanField(default=False)
    website = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Tag(MarkdownModelMixin, models.Model):
    slug = models.SlugField(primary_key=True)
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["slug"]

    def __str__(self) -> str:
        return self.name


class Post(MarkdownModelMixin, models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    author = models.ForeignKey(Author, models.CASCADE, related_name="posts")
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    meta = models.JSONField(default=dict, blank=True)
    body = MarkdownField(blank=True)

    class Meta:
        ordering = ["-published_at", "title"]

    def __str__(self) -> str:
        return self.title


class Comment(MarkdownModelMixin, models.Model):
    post = models.ForeignKey(Post, models.CASCADE, related_name="comments")
    author_name = models.CharField(max_length=100)
    text = models.TextField()
    created = models.DateTimeField(default=timezone.now)
    approved = models.BooleanField(default=False)
    reply_to = models.ForeignKey(
        "self", models.SET_NULL, null=True, blank=True, related_name="replies"
    )

    class Meta:
        ordering = ["created"]

    def __str__(self) -> str:
        return f"{self.author_name}: {self.text[:30]}"
