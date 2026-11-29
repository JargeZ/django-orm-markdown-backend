"""The skip registry of Django's own test suite (docs/spec/11-testing.md TST-007)."""

from __future__ import annotations

import pytest

from django_markdown_backend import django_tests
from django_markdown_backend.compat import DJANGO_VERSION

PRESENT = "django_markdown_backend.storage.repository.Repository.fetch"
MISSING_METHOD = "django_markdown_backend.storage.repository.Repository.no_such_test"
MISSING_MODULE = "django_markdown_backend.no_such_module.Case.test"
OTHER_APP = "basic.tests.ModelTest.test_not_installed_here"


def test_registry_follows_the_django_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        django_tests, "SKIPS", {"why": {PRESENT, MISSING_METHOD, MISSING_MODULE, OTHER_APP}}
    )
    monkeypatch.setattr(
        django_tests,
        "SKIPS_BY_VERSION",
        {
            DJANGO_VERSION: {"this version": {PRESENT, MISSING_METHOD}},
            (1, 0): {"another version": {PRESENT}},
        },
    )
    monkeypatch.setattr(django_tests, "EXPECTED_FAILURES", {PRESENT, MISSING_METHOD})
    # A test of an app the run does not install stays: Django ignores it itself.
    assert django_tests.skips() == {"why": {PRESENT, OTHER_APP}, "this version": {PRESENT}}
    assert django_tests.expected_failures() == {PRESENT}


def test_features_use_the_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    from django.db import connections

    monkeypatch.setattr(django_tests, "SKIPS", {"why": {PRESENT, MISSING_METHOD}})
    monkeypatch.setattr(django_tests, "SKIPS_BY_VERSION", {})
    features = type(connections["markdown"].features)(connections["markdown"])
    assert features.django_test_skips["why"] == {PRESENT}
