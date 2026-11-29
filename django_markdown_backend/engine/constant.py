"""Evaluation of expressions that do not depend on any row (inserted values, db_default)."""

from __future__ import annotations

from typing import Any

from django.db.models import Field
from django.db.models.sql.query import Query

from django_markdown_backend.engine.expressions import ExpressionCompiler
from django_markdown_backend.engine.scope import ExecutionContext, Scope
from django_markdown_backend.storage.codec import coerce_value


def evaluate_expression(expression: Any, connection: Any, model: Any = None) -> Any:
    """Evaluate a row-independent expression with the query engine."""
    query = Query(model)
    if not getattr(expression, "is_resolved", False) and hasattr(expression, "resolve_expression"):
        expression = expression.resolve_expression(query, allow_joins=False, for_save=True)
    compiler = query.get_compiler(connection=connection)
    evaluate = ExpressionCompiler(compiler).compile(expression)
    return evaluate(Scope(ExecutionContext(connection)))


def evaluate_constant(expression: Any, field: Field[Any, Any], connection: Any) -> Any:
    """Value of ``expression`` stored in ``field`` (WRT-010)."""
    if not hasattr(expression, "resolve_expression"):
        return field.get_db_prep_save(expression, connection=connection)
    value = evaluate_expression(expression, connection, getattr(field, "model", None))
    return coerce_value(field, value)
