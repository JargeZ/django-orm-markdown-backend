"""System checks for models stored by the markdown backend."""

from __future__ import annotations

from typing import Any

from django.core import checks
from django.db.backends.base.validation import BaseDatabaseValidation

from django_markdown_backend.storage.codec import RESERVED_COLUMN_PREFIXES


class DatabaseValidation(BaseDatabaseValidation):
    def check(self, **kwargs: Any) -> list[checks.CheckMessage]:
        return list(super().check(**kwargs))

    def check_field(self, field: Any, **kwargs: Any) -> list[checks.CheckMessage]:
        errors = list(super().check_field(field, **kwargs))
        column = getattr(field, "column", None)
        model = getattr(field, "model", None)
        if column and column.startswith(RESERVED_COLUMN_PREFIXES):
            errors.append(
                checks.Error(
                    f"Column {column!r} starts with a character reserved by iwe "
                    f"({' '.join(RESERVED_COLUMN_PREFIXES)}); set db_column.",
                    obj=field,
                    id="django_markdown_backend.E010",
                )
            )
        if (
            model is not None
            and getattr(field, "primary_key", False)
            and model._meta.is_composite_pk
        ):
            errors.append(
                checks.Error(
                    "Composite primary keys are not supported by the markdown backend.",
                    obj=field,
                    id="django_markdown_backend.E011",
                )
            )
        return errors
