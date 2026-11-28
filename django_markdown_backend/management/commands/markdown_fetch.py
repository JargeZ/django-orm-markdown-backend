"""``manage.py markdown_fetch``: fetch the remote branch now (GIT-010)."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import DEFAULT_DB_ALIAS

import django_markdown_backend


class Command(BaseCommand):
    help = "Fetch the remote branch of a markdown database and update its working clone."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS)

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            changed = django_markdown_backend.fetch(options["database"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Updated." if changed else "Already up to date.")
