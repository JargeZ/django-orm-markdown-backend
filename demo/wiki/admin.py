from django.contrib import admin

from demo.wiki.models import FeatureFlag, Page, Prompt


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["title", "parent", "updated"]
    search_fields = ["title", "content"]
    list_filter = ["parent"]


@admin.register(Prompt)
class PromptAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["name", "description", "temperature", "max_tokens", "enabled"]
    list_filter = ["enabled"]
    search_fields = ["name", "description", "template"]


@admin.register(FeatureFlag)
class FeatureFlagAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["key", "enabled", "rollout_percent", "expires_at"]
    list_filter = ["enabled"]
    list_editable = ["enabled", "rollout_percent"]
