"""Catalog: a category tree, products with string primary keys, inheritance, reviews."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from django_markdown_backend.models import MarkdownModelMixin


class Category(MarkdownModelMixin, models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    parent = models.ForeignKey(
        "self", models.CASCADE, null=True, blank=True, related_name="children"
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return self.name


class Product(MarkdownModelMixin, models.Model):
    sku = models.CharField(max_length=32, primary_key=True)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(Category, models.PROTECT, related_name="products")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    weight_kg = models.FloatField(null=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    available_from = models.DateField(null=True, blank=True)
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="product_price_gte_0"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"


class DigitalProduct(Product):
    download_url = models.URLField()
    size_mb = models.FloatField(default=0)


class Review(MarkdownModelMixin, models.Model):
    product = models.ForeignKey(Product, models.CASCADE, related_name="reviews")
    author_email = models.EmailField()
    rating = models.PositiveSmallIntegerField(choices=[(i, str(i)) for i in range(1, 6)])
    text = models.TextField(blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "author_email"], name="one_review_per_author"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_id}: {self.rating}"
