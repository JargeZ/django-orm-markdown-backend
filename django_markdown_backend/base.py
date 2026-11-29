"""``DatabaseWrapper`` of the markdown backend (docs/spec/01-architecture.md, 02-connection.md)."""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NoReturn

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.utils import NotSupportedError

from django_markdown_backend import database
from django_markdown_backend.client import DatabaseClient
from django_markdown_backend.creation import DatabaseCreation
from django_markdown_backend.features import DatabaseFeatures
from django_markdown_backend.introspection import DatabaseIntrospection
from django_markdown_backend.operations import DatabaseOperations
from django_markdown_backend.schema import DatabaseSchemaEditor
from django_markdown_backend.storage.iwe import IweClient
from django_markdown_backend.storage.repository import (
    RepositoryConfig,
    get_repository,
    normalize_url,
    redact_url,
)
from django_markdown_backend.storage.session import Session
from django_markdown_backend.storage.tables import TableStore
from django_markdown_backend.validation import DatabaseValidation

OPTION_DEFAULTS: dict[str, Any] = {
    "BRANCH": None,
    "CACHE_DIR": None,
    "IWE_BINARY": None,
    "PUSH": True,
    "FETCH_INTERVAL": 600,
    "AUTHOR": "Django <django@localhost>",
    "DEPTH": None,
    "TIMEOUT": 60,
}


logger = logging.getLogger("django.db.backends")


def default_cache_dir() -> Path:
    return Path(tempfile.gettempdir()) / "django-markdown-backend"


def default_iwe_binary() -> str:
    return os.environ.get("DJANGO_MARKDOWN_IWE") or "iwe"


class Cursor:
    """Placeholder cursor: raw SQL is not supported (ARCH-005)."""

    rowcount = -1
    description = None

    def _unsupported(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise NotSupportedError("Raw SQL is not supported by the markdown backend.")

    execute = executemany = callproc = fetchone = fetchmany = fetchall = _unsupported

    def close(self) -> None:
        pass

    def __enter__(self) -> Cursor:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class DatabaseWrapper(BaseDatabaseWrapper):
    vendor = "markdown"
    display_name = "Markdown (git + iwe)"

    # Types are used for Field.db_type() and in schema generation; they carry no SQL meaning.
    data_types = {
        "AutoField": "integer",
        "BigAutoField": "integer",
        "BinaryField": "binary",
        "BooleanField": "boolean",
        "CharField": "string",
        "DateField": "date",
        "DateTimeField": "datetime",
        "DecimalField": "decimal",
        "DurationField": "duration",
        "FileField": "string",
        "FilePathField": "string",
        "FloatField": "float",
        "IntegerField": "integer",
        "BigIntegerField": "integer",
        "IPAddressField": "string",
        "GenericIPAddressField": "string",
        "JSONField": "json",
        "PositiveBigIntegerField": "integer",
        "PositiveIntegerField": "integer",
        "PositiveSmallIntegerField": "integer",
        "SlugField": "string",
        "SmallAutoField": "integer",
        "SmallIntegerField": "integer",
        "TextField": "string",
        "TimeField": "time",
        "UUIDField": "uuid",
    }
    data_types_suffix: dict[str, str] = {}
    data_type_check_constraints: dict[str, str] = {}

    # Django builds (unused) SQL text while preparing queries; these templates keep it valid.
    operators = {
        "exact": "= %s",
        "iexact": "ILIKE %s",
        "contains": "LIKE %s",
        "icontains": "ILIKE %s",
        "regex": "REGEXP %s",
        "iregex": "IREGEXP %s",
        "gt": "> %s",
        "gte": ">= %s",
        "lt": "< %s",
        "lte": "<= %s",
        "startswith": "LIKE %s",
        "endswith": "LIKE %s",
        "istartswith": "ILIKE %s",
        "iendswith": "ILIKE %s",
    }
    pattern_esc = "ESCAPE({})"
    pattern_ops = {
        "contains": "LIKE CONTAINS({})",
        "icontains": "ILIKE CONTAINS({})",
        "startswith": "LIKE STARTS({})",
        "istartswith": "ILIKE STARTS({})",
        "endswith": "LIKE ENDS({})",
        "iendswith": "ILIKE ENDS({})",
    }

    Database = database
    SchemaEditorClass = DatabaseSchemaEditor
    client_class = DatabaseClient
    creation_class = DatabaseCreation
    features_class = DatabaseFeatures
    introspection_class = DatabaseIntrospection
    ops_class = DatabaseOperations
    validation_class = DatabaseValidation

    connection: Session | None

    def __repr__(self) -> str:
        name = redact_url(str(self.settings_dict.get("NAME") or ""))
        return f"<{type(self).__qualname__} alias={self.alias!r} name={name!r}>"

    # ------------------------------------------------------------------ settings
    def options(self) -> dict[str, Any]:
        raw = dict(self.settings_dict.get("OPTIONS") or {})
        unknown = sorted(set(raw) - set(OPTION_DEFAULTS))
        if unknown:
            raise ImproperlyConfigured(
                f"Unknown OPTIONS for database {self.alias!r}: {unknown}. "
                f"Allowed: {sorted(OPTION_DEFAULTS)}"
            )
        return {**OPTION_DEFAULTS, **raw}

    def get_connection_params(self) -> dict[str, Any]:
        options = self.options()
        name = self.settings_dict.get("NAME")
        if not name:
            raise ImproperlyConfigured(
                f"Database {self.alias!r} needs NAME: a git repository URL or path."
            )
        fetch_interval = options["FETCH_INTERVAL"]
        config = RepositoryConfig(
            url=normalize_url(str(name)),
            branch=options["BRANCH"],
            cache_dir=Path(options["CACHE_DIR"] or default_cache_dir()),
            push=bool(options["PUSH"]),
            fetch_interval=None if fetch_interval is None else float(fetch_interval),
            author=str(options["AUTHOR"]).encode(),
            depth=options["DEPTH"],
        )
        return {
            "config": config,
            "iwe_binary": options["IWE_BINARY"] or default_iwe_binary(),
            "timeout": float(options["TIMEOUT"]),
        }

    def get_new_connection(self, conn_params: dict[str, Any]) -> Session:
        repository = get_repository(conn_params["config"])
        iwe = IweClient(
            conn_params["iwe_binary"],
            repository.path,
            conn_params["timeout"],
            journal=repository.journal,
            cache=repository.rows_cache,
        )
        iwe.check_version()
        repository.ensure_ready()
        return Session(repository, iwe)

    def init_connection_state(self) -> None:
        pass

    def create_cursor(self, name: str | None = None) -> Cursor:
        return Cursor()

    def get_database_version(self) -> tuple[int, ...]:
        assert self.connection is not None
        return self.connection.iwe.version()

    # ------------------------------------------------------------------ transactions
    def _set_autocommit(self, autocommit: bool) -> None:
        assert self.connection is not None
        with self.wrap_database_errors:
            self.connection.set_autocommit(autocommit)

    def _savepoint(self, sid: str) -> None:
        assert self.connection is not None
        with self.wrap_database_errors, self.logged(lambda: self.ops.savepoint_create_sql(sid)):
            self.connection.savepoint(sid)

    def _savepoint_rollback(self, sid: str) -> None:
        assert self.connection is not None
        with self.wrap_database_errors, self.logged(lambda: self.ops.savepoint_rollback_sql(sid)):
            self.connection.savepoint_rollback(sid)

    def _savepoint_commit(self, sid: str) -> None:
        assert self.connection is not None
        with self.wrap_database_errors, self.logged(lambda: self.ops.savepoint_commit_sql(sid)):
            self.connection.savepoint_commit(sid)

    def is_usable(self) -> bool:
        return self.connection is not None and not self.connection.closed

    def begin_statement(self) -> None:
        """What ``cursor()`` does before a statement in SQL backends: connect, then refuse
        to run inside a broken transaction."""
        self.ensure_connection()
        self.validate_no_broken_transaction()

    # ------------------------------------------------------------------ query log
    @contextlib.contextmanager
    def logged(self, describe: Callable[[], str]) -> Iterator[None]:
        """Record one statement in ``queries_log`` like ``CursorDebugWrapper`` does.

        Statements are evaluated without a cursor, so the compilers report them here; the
        text is the (never executed) SQL Django built for the query. ``assertNumQueries``
        and ``CaptureQueriesContext`` work as with SQL backends (TST-007).
        """
        started = time.monotonic()
        try:
            yield
        finally:
            self.record_query(describe, started)

    def record_query(self, describe: Callable[[], str], started: float) -> None:
        if not self.queries_logged:
            return
        duration = time.monotonic() - started
        try:
            sql = describe()
        except Exception as exc:  # the description must never break a statement
            sql = f"/* {type(exc).__name__} */"
        self.queries_log.append({"sql": sql, "time": f"{duration:.3f}"})
        logger.debug(
            "(%.3f) %s; args=%s; alias=%s",
            duration,
            sql,
            None,
            self.alias,
            extra={"duration": duration, "sql": sql, "params": None, "alias": self.alias},
        )

    # ------------------------------------------------------------------ backend API
    @property
    def session(self) -> Session:
        self.ensure_connection()
        assert self.connection is not None
        return self.connection

    def tables(self) -> TableStore:
        return TableStore(self.session)

    def fetch(self) -> bool:
        """Fetch the remote branch now (GIT-010). Return True when the data changed."""
        with self.wrap_database_errors:
            return self.session.fetch()
