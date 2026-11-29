"""The working clone of the content repository (docs/spec/03-git.md).

One :class:`Repository` object exists per clone directory and process; every connection
that uses the same configuration shares it, together with its lock.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError
from dulwich import porcelain
from dulwich.graph import can_fast_forward
from dulwich.objects import ObjectID
from dulwich.porcelain import DivergedBranches
from dulwich.refs import Ref
from dulwich.repo import Repo

from django_markdown_backend.storage.cache import RowsCache
from django_markdown_backend.storage.journal import Journal

try:  # pragma: no cover - platform dependent
    import fcntl
except ImportError:  # pragma: no cover - Windows has no flock
    fcntl = None  # type: ignore[assignment]

Snapshot = dict[str, bytes]

_SCP_RE = re.compile(r"^(?P<user>[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*|/.*)$")


# ---------------------------------------------------------------------- configuration


def normalize_url(name: str) -> str:
    """Normalize the ``NAME`` setting into something dulwich understands (CONN-001)."""
    url = name.strip()
    if not url:
        raise ImproperlyConfigured("The markdown backend needs NAME: a git repository URL or path")
    for prefix in ("ssh+git://", "git+ssh://"):
        if url.startswith(prefix):
            return "ssh://" + url[len(prefix) :]
    if "://" in url:
        return url
    if _SCP_RE.match(url) and not os.path.exists(url):
        return url
    return os.path.abspath(os.path.expanduser(url))


def redact_url(url: str) -> str:
    """URL without the password, safe for logs, errors and directory names (CONN-005)."""
    if "://" not in url:
        return url
    parts = urlsplit(url)
    if parts.password is None:
        return url
    netloc = parts.netloc.rsplit("@", 1)[1]
    user = parts.username or ""
    return urlunsplit((parts.scheme, f"{user}:***@{netloc}", parts.path, parts.query, ""))


def is_local(url: str) -> bool:
    return url.startswith("file://") or os.path.isabs(url)


def local_path(url: str) -> str:
    return url[len("file://") :] if url.startswith("file://") else url


@dataclass(frozen=True)
class RepositoryConfig:
    url: str
    branch: str | None
    cache_dir: Path
    push: bool
    fetch_interval: float | None
    author: bytes
    depth: int | None

    @property
    def clone_path(self) -> Path:
        digest = hashlib.sha1(f"{self.url}\0{self.branch or ''}".encode()).hexdigest()[:12]
        tail = re.sub(r"\.git$", "", redact_url(self.url).rstrip("/").rsplit("/", 1)[-1])
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", tail).strip("-.") or "repo"
        return self.cache_dir / f"{slug[:40]}-{digest}"


# ---------------------------------------------------------------------- locking


class RepositoryLock:
    """Re-entrant lock: a thread lock inside the process plus ``flock`` across processes."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._depth = 0
        self._fd: int | None = None

    def acquire(self) -> None:
        self._lock.acquire()
        try:
            if self._depth == 0 and fcntl is not None:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o644)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                except BaseException:
                    os.close(fd)
                    raise
                self._fd = fd
            self._depth += 1
        except BaseException:
            self._lock.release()
            raise

    def release(self) -> None:
        self._depth -= 1
        if self._depth == 0 and self._fd is not None:
            assert fcntl is not None
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None
        self._lock.release()

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        self.acquire()
        try:
            yield
        finally:
            self.release()


# ---------------------------------------------------------------------- repository


def _read_ref(repo: Repo, name: bytes) -> ObjectID | None:
    try:
        return repo.refs[Ref(name)]
    except KeyError:
        return None


def _git_error(action: str, url: str, exc: BaseException) -> OperationalError:
    # Some dulwich errors have no message (NotGitRepository() for an HTTP 404): name the class.
    detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    return OperationalError(f"git {action} {redact_url(url)} failed: {detail}")


class Repository:
    """A working clone owned by the backend (GIT-007)."""

    def __init__(self, config: RepositoryConfig) -> None:
        self.config = config
        self.path = config.clone_path
        self.lock = RepositoryLock(self.path.with_name(self.path.name + ".lock"))
        self._ready = False
        self.rows_cache = RowsCache()
        self._cache_token = b""
        self.journal = Journal(self.path, on_rollback=self.rows_cache.clear)
        self._last_fetch = float("-inf")
        self._branch: bytes | None = None

    # ------------------------------------------------------------- setup
    @property
    def branch(self) -> bytes:
        assert self._branch is not None, "Repository.ensure_ready() was not called"
        return self._branch

    @property
    def branch_ref(self) -> bytes:
        return b"refs/heads/" + self.branch

    @property
    def remote_ref(self) -> bytes:
        return b"refs/remotes/origin/" + self.branch

    @contextlib.contextmanager
    def _open(self) -> Iterator[Repo]:
        repo = Repo(str(self.path))
        try:
            yield repo
        finally:
            repo.close()

    def ensure_ready(self) -> None:
        """Clone on first use, or validate an existing clone (GIT-001, GIT-002)."""
        if self._ready:
            return
        with self.lock.held():
            if self._ready:
                return
            self._check_push_target()
            if self.path.exists():
                self._validate_existing_clone()
            else:
                self._clone()
            self._last_fetch = time.monotonic()
            self._ready = True

    def _check_push_target(self) -> None:
        url = self.config.url
        if not (self.config.push and is_local(url)):
            return
        path = local_path(url)
        if not os.path.isdir(os.path.join(path, ".git")):
            return
        try:
            origin = Repo(path)
        except Exception:  # pragma: no cover - not a repository; clone will report it
            return
        try:
            head = origin.refs.read_ref(Ref(b"HEAD")) or b""
        finally:
            origin.close()
        branch = self.config.branch
        checked_out = head.removeprefix(b"ref: refs/heads/").decode()
        if branch is None or branch == checked_out:
            raise ImproperlyConfigured(
                f"{url} is a non-bare repository with branch {checked_out!r} checked out; "
                "pushing there is not supported. Use a bare repository, another BRANCH, "
                "or OPTIONS['PUSH'] = False."
            )

    def _validate_existing_clone(self) -> None:
        if not (self.path / ".git").is_dir():
            raise ImproperlyConfigured(
                f"Cache directory {self.path} exists but is not a git clone; remove it."
            )
        with self._open() as repo:
            config = repo.get_config()
            try:
                origin = config.get((b"remote", b"origin"), b"url").decode()
            except KeyError:
                origin = ""
            if origin != self.config.url:
                raise ImproperlyConfigured(
                    f"Cache directory {self.path} is a clone of {redact_url(origin)!r}, "
                    f"not {redact_url(self.config.url)!r}"
                )
            head = repo.refs.read_ref(Ref(b"HEAD")) or b""
            self._branch = head.removeprefix(b"ref: refs/heads/")

    def _clone(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=self.path.name + ".", dir=self.path.parent))
        target = staging / "clone"
        try:
            repo = self._clone_into(target)
            try:
                head = repo.refs.read_ref(Ref(b"HEAD")) or b""
                current = head.removeprefix(b"ref: refs/heads/")
                wanted = self.config.branch.encode() if self.config.branch else None
                unborn = Ref(b"refs/heads/" + current) not in repo.refs
                if unborn or (wanted is not None and wanted != current):
                    remote_branches = {
                        name
                        for name in repo.refs.keys(base=Ref(b"refs/remotes/origin/"))
                        if name != b"HEAD"
                    }
                    if remote_branches:
                        current = self._pick_branch(wanted, remote_branches)
                        sha = repo.refs[Ref(b"refs/remotes/origin/" + current)]
                        repo.refs[Ref(b"refs/heads/" + current)] = sha
                        repo.refs.set_symbolic_ref(Ref(b"HEAD"), Ref(b"refs/heads/" + current))
                        porcelain.reset(repo, "hard", sha)
                    else:
                        # Empty remote: the configured branch, else the remote's HEAD
                        # branch (local remotes) or `main`, gets the first commit.
                        current = wanted or self._empty_remote_head() or b"main"
                        repo.refs.set_symbolic_ref(Ref(b"HEAD"), Ref(b"refs/heads/" + current))
                self._branch = current
            finally:
                repo.close()
            os.replace(target, self.path)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _pick_branch(self, wanted: bytes | None, branches: set[Ref]) -> bytes:
        if wanted is not None:
            if wanted in branches:
                return wanted
        elif len(branches) == 1:
            return next(iter(branches))
        else:
            for name in (b"main", b"master"):
                if name in branches:
                    return name
        listed = ", ".join(sorted(b.decode() for b in branches))
        what = f"Branch {self.config.branch!r}" if wanted else "The default branch"
        raise ImproperlyConfigured(
            f"{what} not found in {redact_url(self.config.url)} (branches: {listed}); "
            "set OPTIONS['BRANCH']."
        )

    def _empty_remote_head(self) -> bytes | None:
        if not is_local(self.config.url):
            return None
        try:
            with Repo(local_path(self.config.url)) as remote:
                head = remote.refs.read_ref(Ref(b"HEAD")) or b""
        except Exception:
            return None
        name = head.removeprefix(b"ref: refs/heads/")
        return name if name and name != head else None

    def _clone_into(self, target: Path) -> Repo:
        sink = io.BytesIO()
        url, depth, branch = self.config.url, self.config.depth, self.config.branch
        try:
            return porcelain.clone(url, str(target), errstream=sink, depth=depth, branch=branch)
        except ValueError:
            # dulwich cannot pick the branch to check out: BRANCH does not exist yet, or the
            # remote is empty or its HEAD is unknown (git protocol v0 does not announce an
            # unborn HEAD, e.g. over ssh). Fetch into an empty repository; _clone() decides.
            pass
        except Exception as exc:
            raise _git_error("clone", url, exc) from exc
        shutil.rmtree(target, ignore_errors=True)
        repo = Repo.init(str(target), mkdir=True)
        try:
            config = repo.get_config()
            config.set((b"remote", b"origin"), b"url", url.encode())
            config.set((b"remote", b"origin"), b"fetch", b"+refs/heads/*:refs/remotes/origin/*")
            config.write_to_path()
            porcelain.fetch(repo, "origin", errstream=sink, depth=depth)
        except Exception as exc:
            repo.close()
            raise _git_error("clone", url, exc) from exc
        return repo

    # ------------------------------------------------------------- cache validity
    def _head_token(self) -> bytes:
        """Cheap identity of the clone's HEAD commit (reads the ref file directly)."""
        git = self.path / ".git"
        try:
            head = (git / "HEAD").read_bytes().strip()
            if head.startswith(b"ref: "):
                ref = head[len(b"ref: ") :].decode()
                loose = git / ref
                if loose.exists():
                    return loose.read_bytes().strip()
                packed = git / "packed-refs"
                if packed.exists():
                    for line in packed.read_bytes().splitlines():
                        if line.endswith(b" " + ref.encode()):
                            return line.split(b" ", 1)[0]
                return b""
            return head
        except OSError:
            return b""

    def check_cache(self) -> None:
        """Drop cached rows when another process committed to this clone (caller locks)."""
        token = self._head_token()
        if token != self._cache_token:
            self.rows_cache.clear()
            self._cache_token = token

    def _cache_committed(self) -> None:
        # Our own commit: the cache already reflects it (writes invalidated their tables).
        self._cache_token = self._head_token()

    # ------------------------------------------------------------- state
    def head(self) -> ObjectID | None:
        with self._open() as repo:
            return _read_ref(repo, self.branch_ref)

    def fetch_if_due(self) -> bool:
        """Fetch before a read when ``FETCH_INTERVAL`` has passed (GIT-003)."""
        interval = self.config.fetch_interval
        if interval is None:
            return False
        if time.monotonic() - self._last_fetch >= interval:
            return self.fetch()
        return False

    def fetch(self) -> bool:
        """Fetch and fast-forward the clone to the remote branch (GIT-003).

        The caller holds the lock. Return True when the working tree changed.
        """
        sink = io.BytesIO()
        with self._open() as repo:
            try:
                result = porcelain.fetch(repo, "origin", errstream=sink, depth=self.config.depth)
            except Exception as exc:
                raise _git_error("fetch", self.config.url, exc) from exc
            remote = result.refs.get(Ref(self.branch_ref))
            local = _read_ref(repo, self.branch_ref)
            self._last_fetch = time.monotonic()
            if remote is None or remote == local:
                return False
            if local is None or can_fast_forward(repo, local, remote):
                porcelain.reset(repo, "hard", remote)
                self.rows_cache.clear()
                return True
            if can_fast_forward(repo, remote, local):
                return False  # local commits not pushed yet (PUSH=False)
            if self.config.push:
                porcelain.reset(repo, "hard", remote)
                self.rows_cache.clear()
                return True
            raise OperationalError(
                f"Local branch {self.branch.decode()} diverged from "
                f"{redact_url(self.config.url)}; resolve it manually in {self.path}"
            )

    def snapshot(self) -> Snapshot:
        """Contents of every file outside ``.git`` (GIT-008)."""
        files: Snapshot = {}
        root = str(self.path)
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath == root and ".git" in dirnames:
                dirnames.remove(".git")
            for filename in filenames:
                full = os.path.join(dirpath, filename)
                files[os.path.relpath(full, root)] = Path(full).read_bytes()
        return files

    def restore(self, snapshot: Snapshot) -> None:
        current = self.snapshot()
        for relpath, content in snapshot.items():
            if current.get(relpath) != content:
                target = self.path / relpath
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
        for relpath in current.keys() - snapshot.keys():
            (self.path / relpath).unlink()
        self._remove_empty_dirs()

    def _remove_empty_dirs(self) -> None:
        root = str(self.path)
        for dirpath, dirnames, filenames in os.walk(root, topdown=False):
            if dirpath == root or os.path.relpath(dirpath, root).split(os.sep)[0] in (
                ".git",
                ".iwe",
            ):
                continue
            if not dirnames and not filenames:
                with contextlib.suppress(OSError):
                    os.rmdir(dirpath)

    # ------------------------------------------------------------- commit
    def commit_and_push(self, message: str) -> bytes | None:
        """Commit every change in the working tree and push it (GIT-004, GIT-005).

        Returns the new commit id, or ``None`` when there was nothing to commit. On a push
        failure the commit is undone and :class:`OperationalError` is raised; the caller
        restores the working tree.
        """
        with self._open() as repo:
            previous = _read_ref(repo, self.branch_ref)
            if not self._stage_all(repo):
                return None
            author = self.config.author
            commit_id: bytes = porcelain.commit(
                repo, message=message.encode(), author=author, committer=author
            )
            if not self.config.push:
                self._cache_committed()
                return commit_id
            sink = io.BytesIO()
            try:
                porcelain.push(repo, "origin", self.branch, errstream=sink)
            except Exception as exc:
                self._undo_commit(repo, previous)
                if isinstance(exc, DivergedBranches):
                    raise OperationalError(
                        f"Push to {redact_url(self.config.url)} was rejected: the remote "
                        "branch has new commits. The transaction was rolled back; retry it."
                    ) from exc
                raise _git_error("push", self.config.url, exc) from exc
            repo.refs[Ref(self.remote_ref)] = ObjectID(commit_id)
            self._cache_committed()
            return commit_id

    def _stage_all(self, repo: Repo) -> bool:
        status = porcelain.status(repo, untracked_files="all")
        paths: list[str] = [os.fsdecode(p) for p in status.unstaged]
        paths += [os.fsdecode(p) for p in status.untracked]
        if paths:
            porcelain.add(repo, paths=[os.path.join(repo.path, p) for p in paths])
            status = porcelain.status(repo, untracked_files="no")
        staged: dict[str, Any] = status.staged
        return any(staged.get(kind) for kind in ("add", "delete", "modify"))

    def _undo_commit(self, repo: Repo, previous: ObjectID | None) -> None:
        if previous is not None:
            porcelain.reset(repo, "hard", previous)
            return
        # The failed commit was the first one: make the branch unborn again.
        del repo.refs[Ref(self.branch_ref)]
        index = repo.open_index()
        for path in list(index):
            del index[path]
        index.write()


# ---------------------------------------------------------------------- registry

_REGISTRY: dict[Path, Repository] = {}
_REGISTRY_LOCK = threading.Lock()


def get_repository(config: RepositoryConfig) -> Repository:
    """The shared :class:`Repository` for ``config`` in this process (CONN-003)."""
    with _REGISTRY_LOCK:
        repository = _REGISTRY.get(config.clone_path)
        if repository is None or repository.config != config:
            repository = Repository(config)
            _REGISTRY[config.clone_path] = repository
        return repository


def forget_repository(path: Path) -> None:
    with _REGISTRY_LOCK:
        _REGISTRY.pop(path, None)
