"""Model fields specific to the markdown backend (docs/spec/04-format.md)."""

from __future__ import annotations

from typing import Any

from django.core import checks
from django.db import models


class MarkdownField(models.TextField):  # type: ignore[type-arg]
    """Text stored as a Markdown section of the record's document (FMT-007).

    ``document_schema`` holds iwe document-schema keywords for the body (``sections``,
    ``blocks``, ``maxTokens``, ...) that are merged into the generated model schema
    (docs/spec/09-schemas.md SCH-003).
    """

    description = "Markdown text"

    def __init__(self, *args: Any, document_schema: dict[str, Any] | None = None, **kwargs: Any):
        self.document_schema = dict(document_schema or {})
        super().__init__(*args, **kwargs)

    def deconstruct(self) -> Any:
        name, path, args, kwargs = super().deconstruct()
        if self.document_schema:
            kwargs["document_schema"] = self.document_schema
        return name, path, args, kwargs

    def check(self, **kwargs: Any) -> list[checks.CheckMessage]:
        errors = super().check(**kwargs)
        if "frontmatter" in self.document_schema:
            errors.append(
                checks.Error(
                    "document_schema describes the body; 'frontmatter' is generated from "
                    "the model fields.",
                    obj=self,
                    id="django_markdown_backend.E003",
                )
            )
        return errors


class YAMLField(models.JSONField):
    """A ``JSONField`` whose value is written as a ``yaml`` code block (FMT-014).

    Queries behave exactly like ``JSONField``; only the stored text differs.
    """

    description = "JSON data stored as YAML"
