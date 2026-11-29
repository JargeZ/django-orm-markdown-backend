"""Transactions, savepoints and on_commit (Django tests: transactions, transaction_hooks)."""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from tests.testapp.models import Author

pytestmark = pytest.mark.django_db(databases=["markdown"])


def names() -> list[str]:
    return list(Author.objects.order_by("name").values_list("name", flat=True))


def test_atomic_rollback_on_error() -> None:
    Author.objects.create(name="kept")
    with pytest.raises(RuntimeError), transaction.atomic(using="markdown"):
        Author.objects.create(name="lost")
        assert names() == ["kept", "lost"]
        raise RuntimeError
    assert names() == ["kept"]


def test_nested_atomic_savepoints() -> None:
    with transaction.atomic(using="markdown"):
        Author.objects.create(name="outer")
        try:
            with transaction.atomic(using="markdown"):
                Author.objects.create(name="inner")
                raise ValueError
        except ValueError:
            pass
        assert names() == ["outer"]
        with transaction.atomic(using="markdown"):
            Author.objects.create(name="inner2")
    assert names() == ["inner2", "outer"]


def test_manual_savepoints() -> None:
    # savepoint_create() is the Django 6.1 name of savepoint().
    savepoint_create = getattr(transaction, "savepoint_create", transaction.savepoint)
    with transaction.atomic(using="markdown"):
        Author.objects.create(name="a")
        sid = savepoint_create(using="markdown")
        Author.objects.create(name="b")
        transaction.savepoint_rollback(sid, using="markdown")
        sid2 = savepoint_create(using="markdown")
        Author.objects.create(name="c")
        transaction.savepoint_commit(sid2, using="markdown")
    assert names() == ["a", "c"]


def test_failed_statement_inside_atomic_needs_savepoint() -> None:
    Author.objects.create(name="dup")
    with transaction.atomic(using="markdown"):
        Author.objects.create(name="ok")
        with pytest.raises(IntegrityError), transaction.atomic(using="markdown"):
            Author.objects.create(name="dup")
        Author.objects.create(name="after")
    assert names() == ["after", "dup", "ok"]


def test_on_commit_runs_after_commit(django_capture_on_commit_callbacks: object) -> None:
    called: list[str] = []
    with django_capture_on_commit_callbacks(using="markdown", execute=True):  # type: ignore[operator]
        with transaction.atomic(using="markdown"):
            Author.objects.create(name="x")
            transaction.on_commit(lambda: called.append("done"), using="markdown")
        assert called == []
    assert called == ["done"]


def test_select_for_update_is_accepted() -> None:
    Author.objects.create(name="locked")
    with transaction.atomic(using="markdown"):
        assert [a.name for a in Author.objects.select_for_update()] == ["locked"]
