"""The connection object of the backend: transactions over the working clone.

``DatabaseWrapper.connection`` is a :class:`Session` (docs/spec/02-connection.md CONN-007).
Transactions map to git commits (docs/spec/08-transactions.md).
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass

from django.db import OperationalError
from django.db.transaction import TransactionManagementError

from django_markdown_backend.storage.iwe import IweClient
from django_markdown_backend.storage.repository import Repository, Snapshot

MAX_MESSAGE_LINES = 50


def commit_message(changes: list[str]) -> str:
    """Commit message for a list of operations (TX-007)."""
    if len(changes) == 1:
        return changes[0] + "\n"
    lines = changes[:MAX_MESSAGE_LINES]
    if len(changes) > MAX_MESSAGE_LINES:
        lines.append(f"... and {len(changes) - MAX_MESSAGE_LINES} more")
    return f"django: {len(changes)} changes\n\n" + "\n".join(lines) + "\n"


@dataclass
class _Savepoint:
    snapshot: Snapshot
    changes: int


class Session:
    """State of one Django connection: autocommit flag, transaction snapshot, change log."""

    def __init__(self, repository: Repository, iwe: IweClient) -> None:
        self.repository = repository
        self.iwe = iwe
        self.autocommit = True
        self.closed = False
        self._in_transaction = False
        self._snapshot: Snapshot | None = None
        self._savepoints: dict[str, _Savepoint] = {}
        self._changes: list[str] = []
        self._depth = 0  # active read/write operations; nested ones join the outer one

    # ------------------------------------------------------------------ DB-API-ish
    def set_autocommit(self, autocommit: bool) -> None:
        if autocommit == self.autocommit:
            return
        if autocommit:
            if self._in_transaction:
                # Enabling autocommit with pending work commits it, like most drivers.
                self.commit()
                self._end_transaction()
        else:
            self._begin_transaction()
        self.autocommit = autocommit

    def commit(self) -> None:
        if not self._in_transaction:
            return
        assert self._snapshot is not None
        try:
            self._commit_changes(self._snapshot)
        finally:
            self._savepoints.clear()
        self._snapshot = self.repository.snapshot()

    def rollback(self) -> None:
        if not self._in_transaction:
            return
        assert self._snapshot is not None
        self.repository.restore(self._snapshot)
        self._changes.clear()
        self._savepoints.clear()

    def close(self) -> None:
        if self._in_transaction:
            try:
                self.rollback()
            finally:
                self._end_transaction()
        self.autocommit = True
        self.closed = True

    # ------------------------------------------------------------------ savepoints
    def savepoint(self, sid: str) -> None:
        self._savepoints[sid] = _Savepoint(self.repository.snapshot(), len(self._changes))

    def savepoint_rollback(self, sid: str) -> None:
        savepoint = self._savepoints[sid]
        self.repository.restore(savepoint.snapshot)
        del self._changes[savepoint.changes :]

    def savepoint_commit(self, sid: str) -> None:
        self._savepoints.pop(sid, None)

    # ------------------------------------------------------------------ operations
    @contextlib.contextmanager
    def reading(self) -> Iterator[None]:
        """Scope of one read operation."""
        if self._depth:
            yield
            return
        self._depth += 1
        try:
            if self.autocommit:
                with self.repository.lock.held():
                    self.repository.fetch_if_due()
                    yield
            else:
                yield
        finally:
            self._depth -= 1

    @contextlib.contextmanager
    def writing(self) -> Iterator[None]:
        """Scope of one write statement: atomic on its own (WRT-011, TX-002).

        Statements nested in another one (related updates, cascades inside a compiler) are
        part of the outer statement.
        """
        if self._depth:
            yield
            return
        self._depth += 1
        try:
            if self.autocommit:
                with self.repository.lock.held():
                    self.repository.fetch()
                    snapshot = self.repository.snapshot()
                    self._changes.clear()
                    try:
                        yield
                        self._commit_changes(snapshot)
                    except BaseException:
                        self.repository.restore(snapshot)
                        self._changes.clear()
                        raise
            else:
                if not self._changes:
                    # The first write of a transaction starts from the remote state.
                    self._fetch_in_transaction()
                snapshot = self.repository.snapshot()
                mark = len(self._changes)
                try:
                    yield
                except BaseException:
                    self.repository.restore(snapshot)
                    del self._changes[mark:]
                    raise
        finally:
            self._depth -= 1

    def fetch(self) -> bool:
        """Fetch now, regardless of ``FETCH_INTERVAL`` (GIT-010)."""
        if self._in_transaction:
            if self._changes:
                raise TransactionManagementError(
                    "Cannot fetch inside a transaction that has uncommitted changes."
                )
            return self._fetch_in_transaction()
        with self.repository.lock.held():
            return self.repository.fetch()

    def _fetch_in_transaction(self) -> bool:
        changed = self.repository.fetch()
        if changed:
            # Nothing was written yet, so every snapshot equals the old state; move them all.
            snapshot = self.repository.snapshot()
            self._snapshot = snapshot
            for savepoint in self._savepoints.values():
                savepoint.snapshot = snapshot
        return changed

    def record(self, change: str) -> None:
        """Add an operation to the commit message of the current transaction."""
        self._changes.append(change)

    # ------------------------------------------------------------------ internals
    def _begin_transaction(self) -> None:
        self.repository.lock.acquire()
        try:
            self.repository.fetch_if_due()
            self._snapshot = self.repository.snapshot()
        except BaseException:
            self.repository.lock.release()
            raise
        self._in_transaction = True
        self._changes.clear()
        self._savepoints.clear()

    def _end_transaction(self) -> None:
        self._in_transaction = False
        self._snapshot = None
        self._savepoints.clear()
        self.repository.lock.release()

    def _commit_changes(self, snapshot: Snapshot) -> None:
        if not self._changes:
            return
        message = commit_message(self._changes)
        try:
            self.repository.commit_and_push(message)
        except OperationalError:
            self.repository.restore(snapshot)
            self._changes.clear()
            raise
        self._changes.clear()
