"""Run Django's test suite against the markdown backend, one test app per process.

    uv run python -m django_suite.run                # every app of APPS
    uv run python -m django_suite.run basic lookup   # selected apps
    uv run python -m django_suite.run --list         # print APPS

Django's ``tests/`` directory of the installed Django version is downloaded into
``.tools/django-tests-<version>/`` (or taken from ``$DJANGO_TESTS_DIR``). Tests the backend
cannot pass are listed with a reason in ``django_markdown_backend/django_tests.py``; any other
failure fails the run (docs/spec/11-testing.md TST-007).
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tarfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".tools"
LOGS = TOOLS / f"django-suite-logs-{django.get_version()}"

# Django test apps that exercise the ORM and the parts of Django built on it. The order follows
# django-mongodb-backend's .github/workflows/runtests.py; apps that only test other backends,
# GIS, raw SQL or the HTTP stack are left out.
APPS = [
    "aggregation",
    "aggregation_regress",
    "annotations",
    "basic",
    "bulk_create",
    "constraints",
    "custom_columns",
    "custom_lookups",
    "custom_managers",
    "custom_pk",
    "datatypes",
    "dates",
    "datetimes",
    "db_functions",
    "defer",
    "defer_regress",
    "delete",
    "delete_regress",
    "empty",
    "expressions",
    "expressions_case",
    "field_defaults",
    "filtered_relation",
    "force_insert_update",
    "from_db_value",
    "generic_relations",
    "generic_relations_regress",
    "get_earliest_or_latest",
    "get_object_or_404",
    "get_or_create",
    "known_related_objects",
    "lookup",
    "m2m_and_m2o",
    "m2m_intermediary",
    "m2m_multiple",
    "m2m_recursive",
    "m2m_regress",
    "m2m_signals",
    "m2m_through",
    "m2m_through_regress",
    "m2o_recursive",
    "managers_regress",
    "many_to_many",
    "many_to_one",
    "many_to_one_null",
    "max_lengths",
    "model_fields",
    "model_inheritance",
    "model_inheritance_regress",
    "model_regress",
    "mutually_referential",
    "nested_foreign_keys",
    "null_fk",
    "null_fk_ordering",
    "null_queries",
    "one_to_one",
    "or_lookups",
    "order_with_respect_to",
    "ordering",
    "pagination",
    "prefetch_related",
    "proxy_model_inheritance",
    "proxy_models",
    "queries",
    "queryset_pickle",
    "reserved_names",
    "reverse_lookup",
    "save_delete_hooks",
    "select_related",
    "select_related_onetoone",
    "select_related_regress",
    "signals",
    "string_lookup",
    "timezones",
    "transactions",
    "unmanaged_models",
    "update",
    "update_only_fields",
    "validation",
    "xor_lookups",
]


def tests_dir() -> Path:
    """Django's ``tests/`` directory matching the installed Django version."""
    if os.environ.get("DJANGO_TESTS_DIR"):
        return Path(os.environ["DJANGO_TESTS_DIR"])
    version = django.get_version()
    target = TOOLS / f"django-tests-{version}"
    if (target / "runtests.py").exists():
        return target
    url = f"https://codeload.github.com/django/django/tar.gz/refs/tags/{version}"
    print(f"Downloading Django {version} tests from {url}", flush=True)
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    staging = TOOLS / f".django-tests-{version}.partial"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        prefix = f"django-{version}/tests/"
        members = [m for m in archive.getmembers() if m.name.startswith(prefix)]
        for member in members:
            member.name = member.name[len(prefix) :]
        archive.extractall(staging, members=[m for m in members if m.name], filter="data")
    staging.rename(target)
    return target


def run_app(
    directory: Path, app: str, parallel: int, verbosity: int
) -> tuple[str, int, str, float]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), env.get("PYTHONPATH", "")])
    env.setdefault("DJANGO_MARKDOWN_IWE", str(TOOLS / "bin" / "iwe"))
    command = [
        sys.executable,
        str(directory / "runtests.py"),
        app,
        "--settings=django_suite.settings",
        f"--parallel={parallel}",
        f"-v{verbosity}",
        "--noinput",
    ]
    started = time.monotonic()
    result = subprocess.run(
        command, cwd=directory, env=env, capture_output=True, text=True, check=False
    )
    return app, result.returncode, result.stdout + result.stderr, time.monotonic() - started


def summary_line(output: str) -> str:
    lines = [line for line in output.splitlines() if line.startswith(("Ran ", "OK", "FAILED"))]
    return (
        " ".join(lines[-2:])
        if lines
        else output.strip().splitlines()[-1:][0]
        if output.strip()
        else ""
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("apps", nargs="*", help="test apps (default: all of APPS)")
    parser.add_argument("--list", action="store_true", help="print the test apps and exit")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--parallel", type=int, default=2, help="runtests.py --parallel")
    parser.add_argument("-v", "--verbosity", type=int, default=1)
    parser.add_argument("--show", action="store_true", help="print the output of every app")
    args = parser.parse_args()
    if args.list:
        print("\n".join(APPS))
        return 0
    apps = args.apps or APPS
    directory = tests_dir()
    LOGS.mkdir(parents=True, exist_ok=True)
    failed = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(run_app, directory, app, args.parallel, args.verbosity) for app in apps
        ]
        for future in futures:
            app, code, output, seconds = future.result()
            (LOGS / f"{app}.log").write_text(output, encoding="utf-8")
            status = "ok" if code == 0 else "FAILED"
            print(f"{status:6} {app:32} {seconds:6.1f}s  {summary_line(output)}", flush=True)
            if code != 0:
                failed.append(app)
            if args.show:
                print(output, flush=True)
    if failed:
        print(f"\n{len(failed)} app(s) failed: {' '.join(failed)}; logs in {LOGS}")
        return 1
    print(f"\nAll {len(apps)} app(s) passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
