"""Undo log of working-tree changes (docs/spec/03-git.md GIT-008).

Before a file is written, created or removed its previous content is recorded; rolling back
to a mark restores the files in reverse order. Statements, savepoints and transactions are
marks in one journal, so a rollback costs as much as the files it touched, not as much as
the whole working tree.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable
from pathlib import Path


class Journal:
    def __init__(self, root: Path, on_rollback: Callable[[], None] | None = None) -> None:
        self.root = root
        self._entries: list[tuple[Path, bytes | None]] = []
        self._on_rollback = on_rollback

    def mark(self) -> int:
        return len(self._entries)

    def save(self, path: Path) -> None:
        """Remember the current content of ``path`` (``None``: the file does not exist)."""
        self._entries.append((path, path.read_bytes() if path.is_file() else None))

    def save_key(self, key: str) -> None:
        self.save(self.root / f"{key}.md")

    def rollback(self, mark: int) -> None:
        """Restore every file changed since ``mark``."""
        entries = self._entries[mark:]
        del self._entries[mark:]
        if entries and self._on_rollback is not None:
            self._on_rollback()
        for path, content in reversed(entries):
            if content is None:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
                self._prune(path.parent)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

    def forget(self) -> None:
        """Drop the log once its changes are committed (or discarded by a fetch)."""
        self._entries.clear()

    def _prune(self, directory: Path) -> None:
        while directory != self.root and self.root in directory.parents:
            if directory.name in (".git", ".iwe"):
                return
            try:
                os.rmdir(directory)
            except OSError:
                return
            directory = directory.parent
