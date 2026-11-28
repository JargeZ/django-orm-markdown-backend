"""``manage.py seed_demo``: create the demo content (idempotent)."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from demo.seed import seed


class Command(BaseCommand):
    help = "Create the demo content unless it already exists."

    def handle(self, *args: Any, **options: Any) -> None:
        created = seed()
        self.stdout.write("Demo content created." if created else "Demo content already exists.")
