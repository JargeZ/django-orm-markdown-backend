"""Query engine: evaluates Django's resolved ``Query`` trees in Python.

See docs/spec/06-queries.md. The engine performs no I/O itself: rows come from
:class:`~django_markdown_backend.engine.scope.ExecutionContext`, which reads tables through
the storage layer.
"""
