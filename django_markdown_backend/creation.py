"""Test database creation: a temporary bare repository per alias (docs/spec/11-testing.md).

See TST-003.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from django.db.backends.base.creation import BaseDatabaseCreation
from dulwich.repo import Repo

from django_markdown_backend.storage.repository import forget_repository

if TYPE_CHECKING:
    from django_markdown_backend.base import DatabaseWrapper

_TEST_MARKER = ".django-markdown-test"


class DatabaseCreation(BaseDatabaseCreation):
    connection: DatabaseWrapper

    _generated_name: str | None = None

    def _get_test_db_name(self) -> str:
        name = self.connection.settings_dict["TEST"].get("NAME")
        # An explicit location is used as is. Runners such as pytest-xdist derive names like
        # "test_<NAME>_gw0"; those are not locations, so a temporary repository is generated.
        if name and (Path(str(name)).is_absolute() or "://" in str(name)):
            return str(name)
        if self._generated_name is None:
            prefix = f"django-markdown-test-{self.connection.alias}-"
            root = Path(tempfile.mkdtemp(prefix=prefix))
            (root / _TEST_MARKER).touch()
            self._generated_name = str(root / "repository.git")
        return self._generated_name

    def _test_cache_dir(self, test_database_name: str) -> Path:
        return Path(test_database_name).parent / "clones"

    def _create_test_db(self, verbosity: int, autoclobber: bool, keepdb: bool = False) -> str:
        test_database_name = self._get_test_db_name()
        path = Path(test_database_name)
        if path.exists() and not keepdb:
            shutil.rmtree(path)
            shutil.rmtree(self._test_cache_dir(test_database_name), ignore_errors=True)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            Repo.init_bare(str(path), mkdir=True).close()
        options = self.connection.settings_dict.setdefault("OPTIONS", {})
        options["CACHE_DIR"] = str(self._test_cache_dir(test_database_name))
        return test_database_name

    def _destroy_test_db(self, test_database_name: str, verbosity: int) -> None:
        self.connection.close()
        path = Path(test_database_name)
        cache = Path(
            self.connection.settings_dict.get("OPTIONS", {}).get("CACHE_DIR")
            or self._test_cache_dir(test_database_name)
        )
        if cache.exists():
            for clone in cache.iterdir():
                forget_repository(clone)
        shutil.rmtree(cache, ignore_errors=True)
        shutil.rmtree(path, ignore_errors=True)
        if (path.parent / _TEST_MARKER).exists():
            shutil.rmtree(path.parent, ignore_errors=True)

    # ------------------------------------------------------------------ parallel test runs
    def get_test_db_clone_settings(self, suffix: str) -> dict[str, Any]:
        """Settings of the clone ``suffix`` used by ``runtests.py --parallel``."""
        orig = self.connection.settings_dict
        source = Path(orig["NAME"])
        name = str(source.with_name(f"{source.stem}_{suffix}{source.suffix}"))
        options = {**orig.get("OPTIONS", {}), "CACHE_DIR": str(source.parent / f"clones_{suffix}")}
        return {**orig, "NAME": name, "OPTIONS": options}

    def _clone_test_db(self, suffix: str, verbosity: int, keepdb: bool = False) -> None:
        source = Path(self.connection.settings_dict["NAME"])
        target = Path(self.get_test_db_clone_settings(suffix)["NAME"])
        if target.exists() and not keepdb:
            shutil.rmtree(target)
        if not target.exists():
            shutil.copytree(source, target)

    def test_db_signature(self) -> tuple[Any, ...]:
        settings_dict = self.connection.settings_dict
        return (settings_dict["ENGINE"], self._get_test_db_name_no_create())

    def _get_test_db_name_no_create(self) -> str:
        return str(self.connection.settings_dict["TEST"].get("NAME") or self.connection.alias)
