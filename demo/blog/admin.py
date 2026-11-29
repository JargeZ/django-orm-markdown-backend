from django.contrib import admin
from django.db import models

from demo.blog.models import Author, Comment, Post, Tag


class CommentInline(admin.TabularInline):  # type: ignore[type-arg]
    model = Comment
    extra = 0
    fields = ["author_name", "text", "approved", "created"]


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    # Django 5.2 warns unless the scheme of scheme-less URLs is explicit.
    formfield_overrides = {models.URLField: {"assume_scheme": "https"}}
    list_display = ["name", "email", "joined", "is_staff"]
    list_filter = ["is_staff", "joined"]
    search_fields = ["name", "email"]


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["slug", "name"]
    search_fields = ["slug", "name"]


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["title", "author", "status", "published_at", "rating"]
    list_filter = ["status", "author", "tags", "published_at"]
    search_fields = ["title", "slug", "body"]
    date_hierarchy = "published_at"
    filter_horizontal = ["tags"]
    prepopulated_fields = {"slug": ["title"]}
    list_select_related = ["author"]
    inlines = [CommentInline]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["author_name", "post", "approved", "created"]
    list_filter = ["approved"]
    search_fields = ["author_name", "text"]
    list_editable = ["approved"]
