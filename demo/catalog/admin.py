from django.contrib import admin

from demo.catalog.models import Category, DigitalProduct, Product, Review


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["name", "slug", "parent"]
    search_fields = ["name"]
    list_filter = ["parent"]


class ReviewInline(admin.StackedInline):  # type: ignore[type-arg]
    model = Review
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["sku", "name", "category", "price", "stock", "available_from"]
    list_filter = ["category", "available_from"]
    search_fields = ["sku", "name"]
    ordering = ["category__name", "name"]
    inlines = [ReviewInline]


@admin.register(DigitalProduct)
class DigitalProductAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["sku", "name", "price", "size_mb"]
    search_fields = ["name"]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["product", "author_email", "rating", "created"]
    list_filter = ["rating"]
