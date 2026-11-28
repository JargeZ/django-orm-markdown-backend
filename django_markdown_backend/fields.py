"""Model fields specific to the markdown backend (docs/spec/04-format.md FMT-007)."""

from __future__ import annotations

from typing import Any

from django.core import checks
from django.db import models


class MarkdownField(models.TextField):  # type: ignore[type-arg]
    """Text stored as the Markdown body of the record's document.

    ``document_schema`` holds iwe document-schema keywords for the body (``sections``,
    ``blocks``, ``maxTokens``, ...) that are merged into the generated model schema
    (docs/spec/09-schemas.md SCH-003).
    """

    description = "Markdown document body"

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
        if self.null:
            errors.append(
                checks.Error(
                    "MarkdownField does not support null=True; an empty body is ''.",
                    obj=self,
                    id="django_markdown_backend.E001",
                )
            )
        model = getattr(self, "model", None)
        if model is not None:
            body_fields = [f.name for f in model._meta.local_fields if isinstance(f, MarkdownField)]
            if len(body_fields) > 1 and body_fields[0] == self.name:
                errors.append(
                    checks.Error(
                        f"A model can have only one MarkdownField, found {body_fields}.",
                        obj=self,
                        id="django_markdown_backend.E002",
                    )
                )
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
