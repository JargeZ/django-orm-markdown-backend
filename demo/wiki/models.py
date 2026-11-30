"""Wiki and configuration: pages, prompts and feature flags (text content for people and agents)."""

from __future__ import annotations

import uuid

from django.db import models

from django_markdown_backend.fields import MarkdownField
from django_markdown_backend.models import MarkdownModelMixin


class Page(MarkdownModelMixin, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200, unique=True)
    parent = models.ForeignKey(
        "self", models.SET_NULL, null=True, blank=True, related_name="children"
    )
    updated = models.DateTimeField(auto_now=True)
    content = MarkdownField(
        blank=True,
        # Every page body is one document: a single top-level section.
        document_schema={
            "sections": [{"header": {"pattern": ".+"}, "minContains": 0, "maxContains": 1}],
            "additionalSections": False,
        },
    )

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class Prompt(MarkdownModelMixin, models.Model):
    name = models.SlugField(primary_key=True)
    description = models.CharField(max_length=200, blank=True)
    template = MarkdownField()
    temperature = models.FloatField(default=0.7)
    max_tokens = models.PositiveIntegerField(default=512)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class FeatureFlag(MarkdownModelMixin, models.Model):
    key = models.SlugField(primary_key=True)
    enabled = models.BooleanField(default=False)
    rollout_percent = models.PositiveSmallIntegerField(default=100)
    rules = models.JSONField(default=list, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    cooldown = models.DurationField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self) -> str:
        return self.key
