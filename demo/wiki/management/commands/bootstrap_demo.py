"""``manage.py bootstrap_demo``: prepare everything ``task run:demo`` needs (DEMO-002)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from dulwich.repo import Repo

from demo.seed import seed


class Command(BaseCommand):
    help = "Create the content repository, migrate both databases, seed data, create admin."

    def handle(self, *args: Any, **options: Any) -> None:
        state = Path(getattr(settings, "STATE"))  # noqa: B009 - demo-only settings
        state.mkdir(parents=True, exist_ok=True)
        repository = Path(getattr(settings, "CONTENT_REPOSITORY"))  # noqa: B009
        if not repository.exists():
            Repo.init_bare(str(repository), mkdir=True).close()
            self.stdout.write(f"Created the content repository {repository}")
        call_command("migrate", database="default", verbosity=0)
        call_command("migrate", database="content", verbosity=0)
        self.stdout.write("Demo content created." if seed() else "Demo content already exists.")
        users = get_user_model()
        if not users.objects.filter(username="admin").exists():
            users.objects.create_superuser("admin", "admin@localhost", "admin")
            self.stdout.write("Created superuser admin / admin")
        self.stdout.write(self.style.SUCCESS("Ready: http://127.0.0.1:8000/admin/ (admin / admin)"))
