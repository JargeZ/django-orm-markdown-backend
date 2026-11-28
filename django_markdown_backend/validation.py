"""System checks for models stored by the markdown backend."""

from __future__ import annotations

from typing import Any

from django.core import checks
from django.db.backends.base.validation import BaseDatabaseValidation


class DatabaseValidation(BaseDatabaseValidation):
    def check(self, **kwargs: Any) -> list[checks.CheckMessage]:
        return list(super().check(**kwargs))

    def check_field(self, field: Any, **kwargs: Any) -> list[checks.CheckMessage]:
        errors = list(super().check_field(field, **kwargs))
        model = getattr(field, "model", None)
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
