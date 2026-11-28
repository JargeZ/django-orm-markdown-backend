"""DATABASES settings of the backend (docs/spec/02-connection.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import NotSupportedError, connections
from dulwich.repo import Repo

import django_markdown_backend
from django_markdown_backend.base import DatabaseWrapper, default_cache_dir
from django_markdown_backend.storage.repository import RepositoryConfig, normalize_url, redact_url
from tests.testapp.models import Author


def wrapper(name: str, **options: Any) -> DatabaseWrapper:
    settings_dict = {
        "ENGINE": "django_markdown_backend",
        "NAME": name,
        "OPTIONS": options,
        "TEST": {},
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
    return DatabaseWrapper(settings_dict, alias="extra")


@pytest.mark.parametrize(
    ("name", "normalized"),
    [
        ("/srv/content.git", "/srv/content.git"),
        ("file:///srv/content.git", "file:///srv/content.git"),
        ("ssh+git://git@host/org/repo.git", "ssh://git@host/org/repo.git"),
        ("git+ssh://git@host/org/repo.git", "ssh://git@host/org/repo.git"),
        ("git@github.com:org/repo.git", "git@github.com:org/repo.git"),
        ("https://host/org/repo.git", "https://host/org/repo.git"),
    ],
)
def test_url_forms(name: str, normalized: str) -> None:
    assert normalize_url(name) == normalized


def test_credentials_are_redacted() -> None:
    url = "https://user:s3cret@github.com/org/repo.git"
    assert "s3cret" not in redact_url(url)
    db = wrapper(url)
    assert "s3cret" not in repr(db)
    config = RepositoryConfig(url, None, Path("/tmp/x"), True, 600.0, b"a <a@a>", None)
    assert "s3cret" not in str(config.clone_path)


def test_defaults_and_unknown_options(tmp_path: Path) -> None:
    params = wrapper(str(tmp_path / "r.git")).get_connection_params()
    config = params["config"]
    assert config.fetch_interval == 600.0
    assert config.push is True
    assert config.cache_dir == default_cache_dir()
    assert params["timeout"] == 60.0
    with pytest.raises(ImproperlyConfigured, match="SYNC_INTERVAL"):
        wrapper(str(tmp_path / "r.git"), SYNC_INTERVAL=1).get_connection_params()
    with pytest.raises(ImproperlyConfigured, match="NAME"):
        wrapper("").get_connection_params()


def test_clone_path_is_stable_per_url_and_branch(tmp_path: Path) -> None:
    a = RepositoryConfig("/srv/a.git", None, tmp_path, True, 600.0, b"x", None)
    b = RepositoryConfig("/srv/a.git", "dev", tmp_path, True, 600.0, b"x", None)
    assert (
        a.clone_path
        == RepositoryConfig("/srv/a.git", None, tmp_path, False, 1.0, b"y", 1).clone_path
    )
    assert a.clone_path != b.clone_path
    assert a.clone_path.parent == tmp_path


def test_missing_or_old_iwe_binary(tmp_path: Path, django_db_blocker: Any) -> None:
    remote = tmp_path / "r.git"
    Repo.init_bare(str(remote), mkdir=True).close()
    db = wrapper(str(remote), CACHE_DIR=str(tmp_path / "c"), IWE_BINARY=str(tmp_path / "nope"))
    old = tmp_path / "iwe"
    old.write_text("#!/bin/sh\necho 'iwe 0.24.2'\n")
    old.chmod(0o755)
    with django_db_blocker.unblock():
        with pytest.raises(ImproperlyConfigured, match="task iwe:install"):
            db.ensure_connection()
        db = wrapper(str(remote), CACHE_DIR=str(tmp_path / "c"), IWE_BINARY=str(old))
        with pytest.raises(ImproperlyConfigured, match="too old"):
            db.ensure_connection()


@pytest.mark.django_db(databases=["markdown"])
def test_raw_sql_and_cursors_are_not_supported() -> None:
    connection = connections["markdown"]
    with pytest.raises(NotSupportedError), connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    with pytest.raises(NotSupportedError):
        list(Author.objects.raw("SELECT * FROM testapp_author"))
    with pytest.raises(NotSupportedError):
        list(Author.objects.extra(where=["1=1"]))


@pytest.mark.django_db(databases=["markdown"])
def test_fetch_api() -> None:
    assert django_markdown_backend.fetch("markdown") is False
    with pytest.raises(ValueError, match="does not use"):
        django_markdown_backend.fetch("default")


@pytest.mark.django_db(databases=["markdown"])
def test_vendor_and_version() -> None:
    connection = connections["markdown"]
    assert connection.vendor == "markdown"
    assert connection.get_database_version() >= (0, 36, 0)
