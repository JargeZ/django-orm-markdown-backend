"""Supported versions and the test matrix agree (docs/spec/01-architecture.md ARCH-010, TST-009)."""

from __future__ import annotations

import configparser
import itertools
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from django_markdown_backend import django_tests

ROOT = Path(__file__).resolve().parent.parent.parent

# ARCH-010: every supported Django version and the Python versions it supports.
SUPPORTED = {
    "5.2": ["3.11", "3.12", "3.13", "3.14"],
    "6.0": ["3.12", "3.13", "3.14"],
    "6.1": ["3.12", "3.13", "3.14", "3.15"],
}
PYTHONS = sorted({python for pythons in SUPPORTED.values() for python in pythons})


def compact(version: str) -> str:
    return version.replace(".", "")


def expand(pattern: str) -> list[str]:
    """tox's generative names: ``py{312,313}-django{52,60}`` -> four names."""
    parts = re.split(r"(\{[^}]*\})", pattern)
    choices = [part[1:-1].split(",") if part.startswith("{") else [part] for part in parts]
    return ["".join(combination) for combination in itertools.product(*choices)]


@pytest.fixture(scope="module")
def tox() -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None)
    config.read(ROOT / "tox.ini")
    return config


def test_tox_env_list_is_the_support_table(tox: configparser.ConfigParser) -> None:
    listed = [name for line in tox["tox"]["env_list"].split() for name in expand(line)]
    expected = [
        f"py{compact(python)}-django{compact(django)}"
        for django, pythons in SUPPORTED.items()
        for python in pythons
    ]
    assert sorted(name for name in listed if re.fullmatch(r"py\d+-django\d+", name)) == sorted(
        expected
    )
    assert "lint" in listed
    assert tox.getboolean("testenv:py314-djangomain", "ignore_outcome")
    suite = expand(tox["tox"]["labels"].split("=", 1)[1].strip())
    assert suite == [f"py313-django{compact(django)}-suite" for django in SUPPORTED]


def test_tox_django_factors_pin_each_version(tox: configparser.ConfigParser) -> None:
    deps = dict(line.split(": ", 1) for line in tox["testenv"]["deps"].split("\n") if ": " in line)
    for django in SUPPORTED:
        major, minor = map(int, django.split("."))
        upper = f"{major}.{minor + 1}" if minor < 2 else f"{major + 1}.0"
        assert deps[f"django{compact(django)}"] == f"Django>={django},<{upper}"


def test_package_metadata_matches() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["requires-python"] == f">={PYTHONS[0]}"
    oldest, newest = min(SUPPORTED), max(SUPPORTED)
    major, minor = map(int, newest.split("."))
    assert f"django>={oldest},<{major}.{minor + 1}" in project["dependencies"]
    classifiers = project["classifiers"]
    assert sorted(
        c.rsplit(" :: ", 1)[1] for c in classifiers if c.startswith("Framework :: Django :: ")
    ) == sorted(SUPPORTED)
    assert (
        sorted(
            c.rsplit(" :: ", 1)[1]
            for c in classifiers
            if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c)
        )
        == PYTHONS
    )


def test_ci_matrix_matches() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["pytest"]["strategy"]["matrix"]["python-version"] == PYTHONS
    # Django's own test suite runs locally only (TST-009): no job runs a *-suite environment.
    assert "suite" not in yaml.safe_dump(workflow)


def test_skip_registry_versions_are_supported() -> None:
    supported = {tuple(map(int, django.split("."))) for django in SUPPORTED}
    assert set(django_tests.SKIPS_BY_VERSION) <= supported
