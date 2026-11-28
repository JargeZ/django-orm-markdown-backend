"""Tests of Django's own test suite that the markdown backend cannot pass.

``DatabaseFeatures.django_test_skips`` and ``django_test_expected_failures`` read these sets
when Django's ``tests/runtests.py`` runs against the backend (``task test:django``,
docs/spec/11-testing.md TST-007). Every entry has a reason; a test that fails for any other
reason is a backend bug.
"""

from __future__ import annotations

RAW_SQL = "Raw SQL (raw(), extra(), RawSQL, cursor()) is not supported (ARCH-005)."

SKIPS: dict[str, set[str]] = {
    RAW_SQL: {
        "basic.tests.ModelFromDbTests.test_old_signature_raw",
        "basic.tests.ModelTest.test_extra_method_select_argument_with_dashes",
        "basic.tests.ModelTest.test_extra_method_select_argument_with_dashes_and_values",
    },
}

EXPECTED_FAILURES: set[str] = set()
