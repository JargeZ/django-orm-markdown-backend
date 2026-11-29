"""Backend-owned files of the iwe workspace: ``.iwe/config.toml`` and ``.iwe/schemas/``.

See docs/spec/05-iwe.md (IWE-004) and docs/spec/09-schemas.md (SCH-001).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import tomlkit
import yaml
from tomlkit.items import Table

from django_markdown_backend.storage.journal import Journal

CONFIG_PATH = Path(".iwe") / "config.toml"
SCHEMAS_DIR = Path(".iwe") / "schemas"
SCHEMA_DIALECT = "https://document-schema.org/draft/2026-06/schema"

DEFAULT_CONFIG = """\
# iwe workspace configuration, created by django-markdown-backend.
# The backend owns the [schemas.*] entries of its tables; everything else is yours.
version = 3

[markdown]
refs_extension = ".md"

[markdown.formatting]
preserve_newlines = true
preserve_line_breaks = true
line_break_style = "spaces"
rule_token_count = 3
"""


def schema_name(table: str) -> str:
    """Name of the schema (and of its config entry) for a table."""
    return table.replace("/", "__")


def table_glob(table: str) -> str:
    return f"{table}/*"


class Workspace:
    """Reads and writes the backend-owned iwe files of one working tree."""

    def __init__(self, root: Path, journal: Journal | None = None) -> None:
        self.root = root
        self.journal = journal

    def _write(self, path: Path, text: str) -> None:
        if self.journal is not None:
            self.journal.save(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    @property
    def config_file(self) -> Path:
        return self.root / CONFIG_PATH

    def schema_file(self, table: str) -> Path:
        return self.root / SCHEMAS_DIR / f"{schema_name(table)}.yaml"

    # ------------------------------------------------------------------ config
    def ensure_config(self) -> bool:
        """Create the default config if it is missing. Return True when it was created."""
        if self.config_file.exists():
            return False
        self._write(self.config_file, DEFAULT_CONFIG)
        return True

    def _load(self) -> tomlkit.TOMLDocument:
        self.ensure_config()
        return tomlkit.parse(self.config_file.read_text(encoding="utf-8"))

    def _save(self, document: tomlkit.TOMLDocument) -> None:
        self._write(self.config_file, tomlkit.dumps(document))

    def bound_tables(self) -> list[str]:
        """Tables that have a backend schema binding (MIG-005)."""
        if not self.config_file.exists():
            return []
        document = tomlkit.parse(self.config_file.read_text(encoding="utf-8"))
        schemas = document.get("schemas")
        tables = []
        if isinstance(schemas, dict):
            for name, entry in schemas.items():
                match = entry.get("match") if isinstance(entry, dict) else None
                if isinstance(match, str) and match.endswith("/*"):
                    table = match[:-2]
                    if schema_name(table) == name:
                        tables.append(table)
        return sorted(tables)

    # ------------------------------------------------------------------ schemas
    def write_schema(self, table: str, schema: dict[str, Any]) -> None:
        path = self.schema_file(table)
        text = yaml.safe_dump(schema, allow_unicode=True, sort_keys=False, width=100)
        self._write(path, text)
        document = self._load()
        schemas = document.get("schemas")
        if not isinstance(schemas, Table):
            schemas = tomlkit.table(is_super_table=True)
            document["schemas"] = schemas
        entry = tomlkit.table()
        entry["match"] = table_glob(table)
        schemas[schema_name(table)] = entry
        self._save(document)

    def remove_schema(self, table: str) -> None:
        path = self.schema_file(table)
        if path.exists():
            if self.journal is not None:
                self.journal.save(path)
            path.unlink()
        if not self.config_file.exists():
            return
        document = self._load()
        schemas = document.get("schemas")
        if isinstance(schemas, Table) and schema_name(table) in schemas:
            del schemas[schema_name(table)]
            if not schemas:
                del document["schemas"]
            self._save(document)

    def read_schema(self, table: str) -> dict[str, Any] | None:
        path = self.schema_file(table)
        if not path.exists():
            return None
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
