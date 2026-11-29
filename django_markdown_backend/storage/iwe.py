"""Thin client for the ``iwe`` CLI in its JSON mode (docs/spec/05-iwe.md)."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, DataError, IntegrityError, OperationalError

from django_markdown_backend.storage.cache import RowsCache
from django_markdown_backend.storage.journal import Journal

MIN_VERSION = (0, 36, 0)
INSTALL_HINT = "Install it with `task iwe:install` or set OPTIONS['IWE_BINARY']."

_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True)
class FoundDocument:
    """A document as returned by ``iwe find``: key, frontmatter and (optionally) body."""

    key: str
    frontmatter: dict[str, Any]
    body: str | None


class IweError(DatabaseError):
    """Raised when an iwe command fails in a way that has no better Django exception."""


BREADCRUMB = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "


def violation_lines(reports: list[dict[str, Any]]) -> list[str]:
    """One line per violation of ``iwe schema validate``: key and path, then the message."""
    lines = []
    for report in reports:
        for violation in report.get("violations", []):
            path = [str(report.get("key")), *map(str, violation.get("breadcrumb") or [])]
            lines.append(f"{BREADCRUMB.join(path)}: {violation.get('message')}")
    return lines


# Keys per --filter argument: one argv string may not exceed 128 KiB on Linux.
KEYS_PER_CALL = 300


def chunks(keys: Sequence[str], size: int = KEYS_PER_CALL) -> list[list[str]]:
    return [list(keys[i : i + size]) for i in range(0, len(keys), size)]


def key_filter(keys: Sequence[str]) -> dict[str, Any]:
    """Filter selecting exactly the given document keys."""
    return {"$key": {"$in": list(keys)}}


def prefix_filter(prefix: str) -> dict[str, Any]:
    """Filter selecting every document whose key starts with ``prefix``."""
    return {"$key": {"$startsWith": prefix}}


class IweClient:
    """Runs iwe in one workspace directory. All calls are synchronous subprocesses."""

    def __init__(
        self,
        binary: str,
        workspace: Path,
        timeout: float,
        journal: Journal | None = None,
        cache: RowsCache | None = None,
    ) -> None:
        self.binary = binary
        self.workspace = workspace
        self.timeout = timeout
        self.journal = journal
        self.cache = cache

    def _remember(self, keys: Sequence[str]) -> None:
        if self.journal is not None:
            for key in keys:
                self.journal.save_key(key)
        if self.cache is not None:
            self.cache.invalidate_keys(keys)

    # ------------------------------------------------------------------ helpers
    def _run(
        self, args: list[str], stdin: str | None = None, *, in_workspace: bool = True
    ) -> subprocess.CompletedProcess[str]:
        if in_workspace:
            # iwe finds its project root by walking up to a `.iwe` directory; make sure it
            # stops here (an empty directory is invisible to git, docs/spec/05-iwe.md IWE-002).
            (self.workspace / ".iwe").mkdir(exist_ok=True)
        try:
            return subprocess.run(
                [self.binary, *args],
                cwd=self.workspace if in_workspace else None,
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ImproperlyConfigured(
                f"iwe binary {self.binary!r} was not found. {INSTALL_HINT}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OperationalError(
                f"iwe {args[0]} did not finish within {self.timeout} seconds"
            ) from exc

    @staticmethod
    def _describe(args: list[str], result: subprocess.CompletedProcess[str]) -> str:
        stderr = result.stderr.strip() or result.stdout.strip()
        return f"iwe {args[0]} failed (exit {result.returncode}): {stderr}"

    def _check(self, args: list[str], result: subprocess.CompletedProcess[str]) -> None:
        if result.returncode == 0:
            return
        stderr = result.stderr.strip()
        if "--strict blocked the write" in stderr:
            details = stderr.split("\n", 1)[1] if "\n" in stderr else stderr
            raise DataError(f"Document schema validation failed:\n{details}")
        if "already exists" in stderr:
            raise IntegrityError(self._describe(args, result))
        raise IweError(self._describe(args, result))

    # ------------------------------------------------------------------ commands
    def version(self) -> tuple[int, int, int]:
        args = ["--version"]
        result = self._run(args, in_workspace=False)
        self._check(args, result)
        match = _VERSION_RE.search(result.stdout)
        if match is None:
            raise ImproperlyConfigured(f"Cannot parse iwe version from {result.stdout!r}")
        major, minor, patch = (int(part) for part in match.groups())
        return major, minor, patch

    def check_version(self) -> None:
        found = self.version()
        if found < MIN_VERSION:
            wanted = ".".join(map(str, MIN_VERSION))
            raise ImproperlyConfigured(
                f"iwe {'.'.join(map(str, found))} is too old, {wanted}+ is required. {INSTALL_HINT}"
            )

    def find(self, filter_: dict[str, Any], *, with_body: bool) -> list[FoundDocument]:
        projection = {"key": "$key", "fm": "$frontmatter"}
        if with_body:
            projection["body"] = "$content"
        args = [
            "find",
            "-f",
            "json",
            "-l",
            "0",
            "--filter",
            json.dumps(filter_, ensure_ascii=False),
            "--project",
            json.dumps(projection),
        ]
        result = self._run(args)
        self._check(args, result)
        try:
            items = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise IweError(f"iwe find returned invalid JSON: {exc}") from exc
        documents = []
        for item in items:
            frontmatter = item.get("fm") or {}
            if not isinstance(frontmatter, dict):
                raise DataError(f"Document {item.get('key')!r} has a non-mapping frontmatter")
            body = item.get("body") if with_body else None
            documents.append(FoundDocument(item["key"], frontmatter, body))
        return documents

    def keys(self, filter_: dict[str, Any]) -> list[str]:
        args = ["find", "-f", "keys", "-l", "0", "--filter", json.dumps(filter_)]
        result = self._run(args)
        self._check(args, result)
        return [line for line in result.stdout.splitlines() if line]

    def create(self, key: str, content: str, *, strict: bool = False) -> None:
        self._remember([key])
        args = ["create", key, "--content", "-"] + (["--strict"] if strict else [])
        result = self._run(args, stdin=content)
        self._check(args, result)

    def update(self, key: str, content: str, *, strict: bool = False) -> None:
        self._remember([key])
        args = ["update", "-k", key, "-c", "-", "--quiet"] + (["--strict"] if strict else [])
        result = self._run(args, stdin=content)
        self._check(args, result)

    def check_schemas(self, keys: Sequence[str]) -> None:
        """Validate written documents; violations are a ``DataError`` (SCH-004, WRT-009).

        One ``iwe schema validate`` per statement: iwe compiles every schema of the
        workspace on each call, so validating documents one by one is much slower.
        """
        reports = self.validate(keys)
        if reports:
            lines = violation_lines(reports)
            raise DataError("Document schema validation failed:\n" + "\n".join(lines))

    def find_keys(self, keys: Sequence[str], *, with_body: bool) -> list[FoundDocument]:
        """Documents with the given keys, in as many calls as the argument size needs."""
        found: list[FoundDocument] = []
        for part in chunks(keys):
            found += self.find(key_filter(part), with_body=with_body)
        return found

    def delete(self, keys: Sequence[str]) -> list[str]:
        """Delete documents and return every affected key (deleted and link-cleaned)."""
        affected: list[str] = []
        for part in chunks(keys):
            args = ["delete", "--filter", json.dumps(key_filter(part)), "-f", "keys", "--quiet"]
            if self.journal is not None or self.cache is not None:
                # iwe also rewrites documents that link to the deleted ones: ask which first.
                self._remember(self._dry_run(args))
            result = self._run(args)
            self._check(args, result)
            affected += [line for line in result.stdout.splitlines() if line]
        return affected

    def rename(self, old_key: str, new_key: str) -> list[str]:
        """Move a document and rewrite links to it; return the affected keys."""
        args = ["rename", old_key, new_key, "-f", "keys", "--quiet"]
        if self.journal is not None or self.cache is not None:
            self._remember([old_key, new_key, *self._dry_run(args)])
        result = self._run(args)
        self._check(args, result)
        return [line for line in result.stdout.splitlines() if line]

    def _dry_run(self, args: list[str]) -> list[str]:
        result = self._run([*args, "--dry-run"])
        self._check(args, result)
        return [line for line in result.stdout.splitlines() if line]

    def validate(self, keys: Sequence[str] | None = None) -> list[dict[str, Any]]:
        """Run ``iwe schema validate`` and return the reports that contain violations."""
        args = ["schema", "validate", "-f", "json"]
        wanted: set[str] | None = None
        if keys is not None:
            if not keys:
                return []
            wanted = set(keys)
            by_table: dict[str, list[str]] = {}
            for key in keys:
                by_table.setdefault(key.rsplit("/", 1)[0] if "/" in key else "", []).append(key)
            parts: list[dict[str, Any]] = []
            for table, table_keys in by_table.items():
                if len(table_keys) > KEYS_PER_CALL and table:
                    # One schema compilation per call: validate the table, keep our keys.
                    parts.append(prefix_filter(f"{table}/"))
                else:
                    parts.append(key_filter(table_keys))
            args += ["--filter", json.dumps(parts[0] if len(parts) == 1 else {"$or": parts})]
        result = self._run(args)
        if result.returncode not in (0, 1):
            raise IweError(self._describe(args, result))
        stdout = result.stdout.strip()
        if not stdout:
            return []
        try:
            reports: list[dict[str, Any]] = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise IweError(f"iwe schema validate returned invalid JSON: {exc}") from exc
        return [
            report
            for report in reports
            if report.get("violations") and (wanted is None or report.get("key") in wanted)
        ]
