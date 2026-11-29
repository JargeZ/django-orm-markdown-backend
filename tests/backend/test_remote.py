"""A remote repository over SSH, HTTP and HTTPS (docs/tests/03-git.md, TST-008).

The git host is the ``git-server`` service of compose.yaml (``task git-server:up``). Every
test gets a new repository on it.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import OperationalError, connections, transaction
from django.test import override_settings
from dulwich import porcelain
from dulwich.repo import Repo

import django_markdown_backend
from tests import git_server as git_server_module
from tests.backend.sessions import IWE, connect, slugs, write
from tests.git_server import GitServer
from tests.routers import MarkdownRouter
from tests.testapp.models import Article, Author, Tag

pytestmark = pytest.mark.git_server

TRANSPORTS = ["https", "https-token", "http", "ssh", "git+ssh", "scp"]


@pytest.fixture(scope="session")
def git_server() -> GitServer:
    server = git_server_module.load()
    problem = None
    if server is None:
        problem = "the test git host is not running"
    elif not server.reachable():
        problem = f"the test git host at {server.host} does not answer"
    if problem is not None:
        message = f"{problem}; start it with `task git-server:up`"
        if os.environ.get(git_server_module.MODE_ENV) == "required":
            pytest.fail(message)
        pytest.skip(message)
    assert server is not None
    return server


@pytest.fixture(autouse=True)
def transport_environment(git_server: GitServer, monkeypatch: pytest.MonkeyPatch) -> None:
    """The host's key, known_hosts and CA, the way a deployment configures git (CONN-005)."""
    monkeypatch.setenv("GIT_SSH_COMMAND", git_server.ssh_command)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_server.gitconfig))


@pytest.fixture
def repository(git_server: GitServer) -> str:
    """Name of a new empty repository on the host (HEAD on main)."""
    name = f"t-{uuid.uuid4().hex[:12]}"
    git_server.create_repository(name)
    return name


def history(url: str, target: Path, branch: str = "main") -> list[str]:
    """Commit messages of ``branch`` on the host, newest first (through a fresh clone)."""
    with porcelain.clone(url, str(target), errstream=io.BytesIO(), branch=branch) as repo:
        return [entry.commit.message.decode() for entry in repo.get_walker()]


# ---------------------------------------------------------------------- transports


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_clone_push_and_fetch(
    transport: str, git_server: GitServer, repository: str, tmp_path: Path
) -> None:
    url = git_server.url(transport, repository)
    first = connect(url, tmp_path / "c1")  # a clone of the empty repository
    write(first, "a")
    second = connect(url, tmp_path / "c2")
    assert slugs(second) == ["a"]
    write(second, "b")
    assert slugs(first) == ["a"]  # within FETCH_INTERVAL
    assert first.fetch() is True
    assert slugs(first) == ["a", "b"]
    assert first.repository.branch == second.repository.branch == b"main"
    https = git_server.url("https", repository)
    assert [m.splitlines()[0] for m in history(https, tmp_path / "check")] == [
        "create testapp_tag/b",
        "create testapp_tag/a",
    ]


@pytest.mark.parametrize("transport", ["https", "ssh"])
def test_remote_head_on_a_missing_branch(
    transport: str, git_server: GitServer, tmp_path: Path
) -> None:
    name = f"t-{uuid.uuid4().hex[:12]}"
    git_server.create_repository(name, branch="trunk")
    url = git_server.url(transport, name)
    write(connect(url, tmp_path / "c1"), "a")  # empty and not local: the branch is main
    later = connect(url, tmp_path / "c2")  # HEAD still points to trunk, which does not exist
    assert later.repository.branch == b"main"
    assert slugs(later) == ["a"]
    with pytest.raises(ImproperlyConfigured, match=r"branches: main"):
        connect(url, tmp_path / "c3", branch="content")  # a non-empty remote without it


@pytest.mark.parametrize("transport", ["https", "ssh"])
def test_branch_option_over_the_network(
    transport: str, git_server: GitServer, repository: str, tmp_path: Path
) -> None:
    url = git_server.url(transport, repository)
    write(connect(url, tmp_path / "c1", branch="content"), "c")  # the first push creates it
    assert slugs(connect(url, tmp_path / "c2", branch="content")) == ["c"]
    https = git_server.url("https", repository)
    assert history(https, tmp_path / "check", branch="content") == ["create testapp_tag/c\n"]


@pytest.mark.parametrize("transport", ["https", "ssh"])
def test_rejected_push_over_the_network(
    transport: str, git_server: GitServer, repository: str, tmp_path: Path
) -> None:
    url = git_server.url(transport, repository)
    mine = connect(url, tmp_path / "c1")
    theirs = connect(url, tmp_path / "c2")
    write(theirs, "base")
    mine.set_autocommit(False)
    write(mine, "mine")  # fetched "base" before this first write
    write(theirs, "theirs")  # pushed in between
    with pytest.raises(OperationalError, match="rejected"):
        mine.commit()
    mine.rollback()
    mine.set_autocommit(True)
    assert slugs(mine) == ["base"]
    write(mine, "retry")  # writes fetch first
    assert slugs(connect(url, tmp_path / "c3")) == ["base", "retry", "theirs"]


@pytest.mark.parametrize("transport", ["https", "ssh"])
def test_shallow_clone_over_the_network(
    transport: str, git_server: GitServer, repository: str, tmp_path: Path
) -> None:
    url = git_server.url(transport, repository)
    writer = connect(url, tmp_path / "c1")
    write(writer, "a")
    write(writer, "b")
    shallow = connect(url, tmp_path / "c2", depth=1)
    clone = shallow.repository.path
    assert (clone / ".git" / "shallow").exists()
    with Repo(str(clone)) as repo:
        assert len(list(repo.get_walker())) == 1
    assert slugs(shallow) == ["a", "b"]
    write(shallow, "c")
    assert writer.fetch() is True
    assert slugs(writer) == ["a", "b", "c"]


# ---------------------------------------------------------------------- errors


def _ssh_config_with(server: GitServer, tmp_path: Path, **replace: Path) -> str:
    """``GIT_SSH_COMMAND`` with another known_hosts or client key than the host's own."""
    text = server.ssh_config.read_text()
    for name, path in replace.items():
        text = text.replace(str(server.directory / name), str(path))
    config = tmp_path / "ssh_config"
    config.write_text(text)
    return f"ssh -F {config}"


# Case: why the clone fails, as the message says it.
ERRORS = {
    "wrong password": "No valid credentials",
    "no credentials": "No valid credentials",
    "missing repository over https": "NotGitRepository",
    "missing repository over ssh": "does not appear to be a git repository",
    "unknown host key": "Host key verification failed",
    "foreign client key": "Permission denied",
    "untrusted certificate": "CERTIFICATE_VERIFY_FAILED",
}


@pytest.mark.parametrize("case", list(ERRORS))
def test_transport_errors_are_operational_errors(
    case: str,
    git_server: GitServer,
    repository: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = git_server.url("https", repository)
    if case == "wrong password":
        url = git_server.url("https", repository, userinfo="markdown:WrongSecret1")
    elif case == "no credentials":
        url = git_server.url("https", repository, userinfo="")
    elif case == "missing repository over https":
        url = git_server.url("https", "missing")
    elif case == "missing repository over ssh":
        url = git_server.url("ssh", "missing")
    elif case == "unknown host key":
        url = git_server.url("ssh", repository)
        command = _ssh_config_with(git_server, tmp_path, known_hosts=tmp_path / "empty")
        monkeypatch.setenv("GIT_SSH_COMMAND", command)
    elif case == "foreign client key":
        url = git_server.url("scp", repository)
        key = tmp_path / "other_key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        monkeypatch.setenv(
            "GIT_SSH_COMMAND", _ssh_config_with(git_server, tmp_path, client_key=key)
        )
    elif case == "untrusted certificate":
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-ca.gitconfig"))
    cache = tmp_path / "cache"
    with pytest.raises(OperationalError, match=ERRORS[case]) as raised:
        connect(url, cache)
    message = str(raised.value)
    assert message.startswith("git clone ")
    assert "WrongSecret1" not in message
    assert git_server.password not in message
    assert [path for path in cache.iterdir() if path.is_dir()] == []  # no half-made clone


# ---------------------------------------------------------------------- Django


@contextlib.contextmanager
def database(alias: str, url: str, cache: Path) -> Iterator[Any]:
    """A DATABASES alias of the markdown backend on ``url``, for the duration of a test."""
    connections.settings[alias] = {
        "ENGINE": "django_markdown_backend",
        "NAME": url,
        "OPTIONS": {"CACHE_DIR": str(cache), "IWE_BINARY": IWE},
        "TEST": {"NAME": None, "MIRROR": None, "MIGRATE": True, "DEPENDENCIES": []},
        "ATOMIC_REQUESTS": False,
        "AUTOCOMMIT": True,
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": False,
        "TIME_ZONE": None,
        "USER": "",
        "PASSWORD": "",
        "HOST": "",
        "PORT": "",
    }
    try:
        yield connections[alias]
    finally:
        connections[alias].close()
        del connections[alias]
        del connections.settings[alias]


def routed_to(alias: str) -> MarkdownRouter:
    """The test router with the content apps on ``alias``."""
    router = MarkdownRouter()
    router.alias = alias
    return router


@pytest.mark.parametrize("transport", ["https", "ssh"])
def test_django_database_over_the_network(
    transport: str,
    git_server: GitServer,
    repository: str,
    tmp_path: Path,
    django_db_blocker: Any,
) -> None:
    url = git_server.url(transport, repository)
    with (
        django_db_blocker.unblock(),
        database("remote", url, tmp_path / "c1"),
        database("remote2", url, tmp_path / "c2"),
        override_settings(DATABASE_ROUTERS=[routed_to("remote")]),
    ):
        call_command("migrate", "testapp", database="remote", verbosity=0)
        ann = Author.objects.create(name="Ann")
        Tag.objects.create(slug="news", title="News")
        before = len(history(git_server.url("https", repository), tmp_path / "h1"))
        with transaction.atomic(using="remote"):
            article = Article.objects.create(title="Hello", author=ann)
            article.tags.add(Tag.objects.get(slug="news"))
            Author.objects.filter(pk=ann.pk).update(name="Ann B.")
        after = history(git_server.url("https", repository), tmp_path / "h2")
        assert len(after) == before + 1  # one transaction, one commit
        remote: Any = connections["remote"]
        document = remote.session.repository.path / "testapp_article"
        assert f"[[testapp_author/{ann.pk}]]" in (document / f"{article.pk}.md").read_text()

        # Another process: the same settings, its own clone.
        with override_settings(DATABASE_ROUTERS=[routed_to("remote2")]):
            articles = Article.objects.select_related("author")
            assert [(a.title, a.author.name) for a in articles] == [("Hello", "Ann B.")]
            Tag.objects.filter(slug="news").delete()
        assert Tag.objects.filter(slug="news").exists()  # within FETCH_INTERVAL
        assert django_markdown_backend.fetch("remote") is True
        assert not Tag.objects.exists()
        assert list(Article.objects.get(pk=article.pk).tags.all()) == []
