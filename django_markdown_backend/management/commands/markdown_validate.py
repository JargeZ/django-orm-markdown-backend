"""``manage.py markdown_validate``: check every document against its schema (SCH-005)."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import DEFAULT_DB_ALIAS, connections

from django_markdown_backend.storage.iwe import violation_lines


class Command(BaseCommand):
    help = "Validate the documents of a markdown database against their iwe schemas."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS)

    def handle(self, *args: Any, **options: Any) -> None:
        connection = connections[options["database"]]
        if connection.vendor != "markdown":
            raise CommandError(f"Database {options['database']!r} is not a markdown database.")
        session = connection.session  # type: ignore[attr-defined]
        with session.reading():
            reports = session.iwe.validate()
        lines = violation_lines(reports)
        for line in lines:
            self.stdout.write(line)
        if lines:
            raise CommandError(f"{len(lines)} schema violation(s) found.", returncode=1)
        self.stdout.write(self.style.SUCCESS("All documents match their schemas."))
