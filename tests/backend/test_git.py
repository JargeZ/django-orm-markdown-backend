"""Clone, commit, push and fetch through dulwich (docs/spec/03-git.md)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError
from django.db.transaction import TransactionManagementError
from dulwich import porcelain
from dulwich.refs import Ref
from dulwich.repo import Repo

from django_markdown_backend.storage.codec import ModelCodec
from django_markdown_backend.storage.iwe import IweClient
from django_markdown_backend.storage.repository import Repository, RepositoryConfig
from django_markdown_backend.storage.session import Session
from django_markdown_backend.storage.tables import TableStore
from tests.testapp.models import Tag

IWE: str = settings.DATABASES["markdown"]["OPTIONS"]["IWE_BINARY"]  # type: ignore[index]
CODEC = ModelCodec(Tag, "markdown")


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    path = tmp_path / "remote.git"
    Repo.init_bare(str(path), mkdir=True).close()
    return path


def connect(remote: Path, cache: Path, **options: Any) -> Session:
    config = RepositoryConfig(
        url=str(remote),
        branch=options.get("branch"),
        cache_dir=cache,
        push=options.get("push", True),
        fetch_interval=options.get("fetch_interval", 600.0),
        author=b"Test <test@localhost>",
        depth=None,
    )
    repository = Repository(config)
    iwe = IweClient(IWE, repository.path, 60, journal=repository.journal)
    repository.ensure_ready()
    return Session(repository, iwe)


def write(session: Session, slug: str, title: str = "t") -> None:
    with session.writing():
        TableStore(session).insert(CODEC, [{"slug": slug, "title": title}])


def slugs(session: Session) -> list[str]:
    with session.reading():
        return [row["slug"] for row in TableStore(session).rows(CODEC)]


def commits(remote: Path, branch: bytes = b"master") -> list[str]:
    with Repo(str(remote)) as repo:
        head = repo.refs[Ref(b"refs/heads/" + branch)]
        return [entry.commit.message.decode() for entry in repo.get_walker(include=[head])]


def test_first_write_to_empty_remote_creates_the_branch(remote: Path, tmp_path: Path) -> None:
    # The branch of an empty local remote is its HEAD branch (`master` for init_bare).
    session = connect(remote, tmp_path / "c1")
    write(session, "a")
    assert commits(remote) == ["create testapp_tag/a\n"]
    clone = session.repository.path
    assert (clone / "testapp_tag" / "a.md").exists()
    assert (clone / ".iwe" / "config.toml").exists()


def test_another_clone_sees_pushed_rows(remote: Path, tmp_path: Path) -> None:
    write(connect(remote, tmp_path / "c1"), "a")
    assert slugs(connect(remote, tmp_path / "c2")) == ["a"]


def test_reads_fetch_at_most_every_interval(remote: Path, tmp_path: Path) -> None:
    writer = connect(remote, tmp_path / "c1")
    write(writer, "a")
    reader = connect(remote, tmp_path / "c2", fetch_interval=3600.0)
    assert slugs(reader) == ["a"]
    write(writer, "b")
    assert slugs(reader) == ["a"]  # within FETCH_INTERVAL: no network
    assert reader.fetch() is True
    assert slugs(reader) == ["a", "b"]
    assert reader.fetch() is False
    eager = connect(remote, tmp_path / "c3", fetch_interval=0.0)
    write(writer, "c")
    assert slugs(eager) == ["a", "b", "c"]


def test_writes_always_fetch_first(remote: Path, tmp_path: Path) -> None:
    first = connect(remote, tmp_path / "c1")
    second = connect(remote, tmp_path / "c2", fetch_interval=None)
    write(first, "a")
    write(second, "b")  # fetches "a" first, so the push is a fast-forward
    assert slugs(second) == ["a", "b"]
    assert [m.splitlines()[0] for m in commits(remote)] == [
        "create testapp_tag/b",
        "create testapp_tag/a",
    ]


def test_transaction_is_one_commit_and_rollback_none(remote: Path, tmp_path: Path) -> None:
    session = connect(remote, tmp_path / "c1")
    session.set_autocommit(False)
    write(session, "a")
    write(session, "b")
    session.commit()
    session.set_autocommit(True)
    assert commits(remote) == ["django: 2 changes\n\ncreate testapp_tag/a\ncreate testapp_tag/b\n"]
    session.set_autocommit(False)
    write(session, "c")
    session.rollback()
    session.set_autocommit(True)
    assert len(commits(remote)) == 1
    assert slugs(session) == ["a", "b"]


def test_savepoint_rollback_restores_files(remote: Path, tmp_path: Path) -> None:
    session = connect(remote, tmp_path / "c1")
    session.set_autocommit(False)
    write(session, "a")
    session.savepoint("s1")
    write(session, "b")
    session.savepoint_rollback("s1")
    session.commit()
    session.set_autocommit(True)
    assert slugs(session) == ["a"]
    assert not (session.repository.path / "testapp_tag" / "b.md").exists()


def test_rejected_push_rolls_the_transaction_back(remote: Path, tmp_path: Path) -> None:
    mine = connect(remote, tmp_path / "c1")
    theirs = connect(remote, tmp_path / "c2")
    write(theirs, "base")
    mine.set_autocommit(False)
    write(mine, "mine")  # fetched "base" before this first write
    write(theirs, "theirs")  # someone pushes in between
    with pytest.raises(OperationalError, match="rejected"):
        mine.commit()
    mine.rollback()
    mine.set_autocommit(True)
    assert slugs(mine) == ["base"]
    assert mine.fetch() is True
    assert slugs(mine) == ["base", "theirs"]
    write(mine, "retry")
    assert slugs(connect(remote, tmp_path / "c3")) == ["base", "retry", "theirs"]


def test_fetch_inside_a_dirty_transaction_is_refused(remote: Path, tmp_path: Path) -> None:
    session = connect(remote, tmp_path / "c1")
    session.set_autocommit(False)
    assert session.fetch() is False  # nothing written yet: allowed
    write(session, "a")
    with pytest.raises(TransactionManagementError):
        session.fetch()
    session.rollback()
    session.set_autocommit(True)


def test_push_false_keeps_commits_local(remote: Path, tmp_path: Path) -> None:
    session = connect(remote, tmp_path / "c1", push=False)
    write(session, "a")
    with Repo(str(remote)) as repo:
        assert Ref(b"refs/heads/master") not in repo.refs.allkeys()
    with Repo(str(session.repository.path)) as clone:
        assert len(list(clone.get_walker())) == 1


def test_existing_directory_that_is_not_a_clone_is_refused(remote: Path, tmp_path: Path) -> None:
    session = connect(remote, tmp_path / "c1")
    path = session.repository.path
    other = tmp_path / "other.git"
    Repo.init_bare(str(other), mkdir=True).close()
    with Repo(str(path)) as repo:
        config = repo.get_config()
        config.set((b"remote", b"origin"), b"url", str(other).encode())
        config.write_to_path()
    with pytest.raises(ImproperlyConfigured, match="is a clone of"):
        Repository(session.repository.config).ensure_ready()
    junk = tmp_path / "c2"
    stray = RepositoryConfig(str(remote), None, junk, True, 600.0, b"x <x@x>", None)
    stray.clone_path.mkdir(parents=True)
    (stray.clone_path / "file.txt").write_text("not a repository")
    with pytest.raises(ImproperlyConfigured):
        Repository(stray).ensure_ready()


def test_pushing_to_a_checked_out_branch_is_refused(tmp_path: Path) -> None:
    work = tmp_path / "work"
    porcelain.init(str(work))
    (work / "README.md").write_text("x")
    porcelain.add(str(work), [str(work / "README.md")])
    porcelain.commit(str(work), message=b"init", author=b"a <a@a>", committer=b"a <a@a>")
    with pytest.raises(ImproperlyConfigured, match="checked out"):
        connect(work, tmp_path / "c1")
    connect(work, tmp_path / "c2", push=False)  # reading a working repository is fine


def test_existing_branch_option(remote: Path, tmp_path: Path) -> None:
    write(connect(remote, tmp_path / "c1", branch="content"), "a")
    assert commits(remote, b"content")
    with pytest.raises(ImproperlyConfigured):
        connect(remote, tmp_path / "c2", branch="missing")


def test_dulwich_does_not_print(
    remote: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    session = connect(remote, tmp_path / "c1")
    write(session, "a")
    session.fetch()
    connect(remote, tmp_path / "c2")
    out, err = capfd.readouterr()
    assert (out, err) == ("", "")


def test_unreachable_remote_is_an_operational_error(tmp_path: Path) -> None:
    with pytest.raises(OperationalError):
        connect(tmp_path / "missing.git", tmp_path / "c1")
    assert not any((tmp_path / "c1").glob("*/.git")) if (tmp_path / "c1").exists() else True
    assert os.listdir(tmp_path) is not None


def test_rows_cache_follows_other_processes_on_the_same_clone(
    remote: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = connect(remote, tmp_path / "shared")
    write(first, "a")
    assert slugs(first) == ["a"]
    calls: list[object] = []
    original = first.iwe.find

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(first.iwe, "find", spy)
    assert slugs(first) == ["a"]
    assert calls == []  # served from the in-memory cache
    other = connect(remote, tmp_path / "shared")  # another process, same clone directory
    assert other.repository.path == first.repository.path
    write(other, "b")
    assert slugs(first) == ["a", "b"]  # HEAD moved: the cache was dropped
