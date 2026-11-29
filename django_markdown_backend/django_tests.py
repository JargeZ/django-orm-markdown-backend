"""Tests of Django's own test suite that the markdown backend cannot pass.

``DatabaseFeatures.django_test_skips`` and ``django_test_expected_failures`` read these sets
when Django's ``tests/runtests.py`` runs against the backend (``task test:django``,
docs/spec/11-testing.md TST-007). Every entry has a reason; a test that fails for any other
reason is a backend bug.

``SKIPS`` and ``EXPECTED_FAILURES`` name tests of the newest supported Django version; the
same reasons for older versions, whose tests are named differently, are in
``SKIPS_BY_VERSION``. Entries whose test does not exist in the installed Django version are
dropped (Django would fail to import them).
"""

from __future__ import annotations

from django.conf import settings
from django.utils.module_loading import import_string

from django_markdown_backend.compat import DJANGO_VERSION

RAW_SQL = "Raw SQL (raw(), extra(), RawSQL, cursor()) is not supported (ARCH-005)."
SQL_RENDERING = (
    "The test overrides or inspects the generated SQL (as_sql(), as_<vendor>(), templates, "
    "SQL text); queries are evaluated in Python and the SQL text is never run (ARCH-004)."
)
SQL_ONLY_LOOKUPS = (
    "Custom lookups and transforms defined only by their SQL (as_sql()) have no Python "
    "evaluation (QRY-009)."
)
INTROSPECTION = "Introspection of columns and constraints is not supported (MIG-005)."
EMPTY_PRIMARY_KEY = (
    "An empty string cannot be a primary key: a row is a file named after its key (FMT-002)."
)
DATABASE_TIME_ZONE = (
    "Datetimes are stored with an explicit UTC offset; the database TIME_ZONE option does "
    "not reinterpret stored values (FMT-005)."
)
CURSOR_INTERNALS = (
    "The test mocks cursor-level internals (cursor_iter, chunked fetches); statements run "
    "without a database cursor (ARCH-005)."
)
REFERENCE_CYCLES = (
    "The Python query engine creates reference cycles that the garbage collector frees; the "
    "test requires a query to create no garbage at all."
)

SKIPS: dict[str, set[str]] = {
    RAW_SQL: {
        "aggregation.tests.AggregateTestCase.test_coalesced_empty_result_set",
        "aggregation.tests.AggregateTestCase.test_exists_extra_where_with_aggregate",
        "aggregation_regress.tests.AggregationTests.test_annotate_with_extra",
        "aggregation_regress.tests.AggregationTests.test_annotation",
        "aggregation_regress.tests.AggregationTests.test_extra_select_grouping_with_params",
        "aggregation_regress.tests.AggregationTests.test_values_extra_grouping",
        "annotations.tests.NonAggregateAnnotationTestCase.test_column_field_ordering",
        "annotations.tests.NonAggregateAnnotationTestCase.test_column_field_ordering_with_deferred",
        "annotations.tests.NonAggregateAnnotationTestCase.test_raw_sql_with_inherited_field",
        "basic.tests.ModelFromDbTests.test_old_signature_raw",
        "basic.tests.ModelTest.test_extra_method_select_argument_with_dashes",
        "basic.tests.ModelTest.test_extra_method_select_argument_with_dashes_and_values",
        "defer.tests.DeferTests.test_defer_extra",
        "delete_regress.tests.DeleteLockingTest.test_concurrent_delete",
        "expressions.tests.BasicExpressionsTests.test_annotate_values_filter",
        "expressions.tests.BasicExpressionsTests.test_filtering_on_rawsql_that_is_boolean",
        "expressions.tests.BasicExpressionsTests.test_order_by_multiline_sql",
        "filtered_relation.tests.FilteredRelationTests.test_extra",
        "lookup.tests.LookupTests.test_in_bulk_values_extra_select_all_fields",
        "lookup.tests.LookupTests.test_values_extra",
        "lookup.tests.LookupTests.test_values_list_extra",
        "many_to_one.tests.ManyToOneTests.test_joined_extra",
        "model_fields.test_jsonfield.TestQuerying.test_contains_contained_by_with_key_transform",
        "model_fields.test_jsonfield.TestQuerying.test_in_json_whitespace",
        "model_fields.test_jsonfield.TestQuerying.test_key_transform_raw_expression",
        "model_fields.test_jsonfield.TestQuerying.test_nested_key_transform_raw_expression",
        "ordering.tests.OrderingTests.test_extra_ordering",
        "ordering.tests.OrderingTests.test_extra_ordering_quoting",
        "ordering.tests.OrderingTests.test_extra_ordering_with_table_name",
        "prefetch_related.tests.RawQuerySetTests.test_basic",
        "prefetch_related.tests.RawQuerySetTests.test_clear",
        "prefetch_related.tests.RawQuerySetTests.test_prefetch_before_raw",
        "select_related.tests.SelectRelatedTests.test_select_related_with_extra",
        "timezones.tests.LegacyDatabaseTests.test_cursor_execute_accepts_naive_datetime",
        "timezones.tests.LegacyDatabaseTests.test_cursor_execute_returns_naive_datetime",
        "timezones.tests.LegacyDatabaseTests.test_raw_sql",
        "timezones.tests.NewDatabaseTests.test_cursor_execute_accepts_naive_datetime",
        "timezones.tests.NewDatabaseTests.test_cursor_execute_returns_naive_datetime",
        "timezones.tests.NewDatabaseTests.test_raw_sql",
        "queries.test_qs_combinators.QuerySetSetOperationTests.test_union_multiple_models_with_values_list_and_order_by_extra_select",
        "queries.test_qs_combinators.QuerySetSetOperationTests.test_union_with_extra_and_values_list",
        "queries.test_query.TestQueryNoModel.test_q_annotation",
        "queries.test_query.TestQueryNoModel.test_rawsql_annotation",
        "queries.tests.EscapingTests.test_ticket_7302",
        "queries.tests.Queries1Tests.test_order_by_rawsql",
        "queries.tests.Queries1Tests.test_ticket2496",
        "queries.tests.Queries1Tests.test_ticket7235_extra",
        "queries.tests.Queries1Tests.test_tickets_1878_2939",
        "queries.tests.Queries1Tests.test_tickets_7087_12242",
        "queries.tests.Queries5Tests.test_extra_select_literal_percent_s",
        "queries.tests.Queries5Tests.test_ordering_with_extra",
        "queries.tests.Queries5Tests.test_ticket7256",
        "queries.tests.ValuesQuerysetTests.test_extra_multiple_select_params_values_order_by",
        "queries.tests.ValuesQuerysetTests.test_extra_select_params_values_order_in_extra",
        "queries.tests.ValuesQuerysetTests.test_extra_values",
        "queries.tests.ValuesQuerysetTests.test_extra_values_list",
        "queries.tests.ValuesQuerysetTests.test_extra_values_order_multiple",
        "queries.tests.ValuesQuerysetTests.test_extra_values_order_twice",
        "queries.tests.ValuesQuerysetTests.test_flat_extra_values_list",
        "queries.tests.ValuesQuerysetTests.test_named_values_list_with_fields",
        "queries.tests.ValuesQuerysetTests.test_named_values_list_without_fields",
    },
    SQL_RENDERING: {
        "aggregation.tests.AggregateTestCase.test_add_implementation",
        "aggregation.tests.AggregateTestCase.test_empty_result_optimization",
        "aggregation.tests.AggregateTestCase.test_multi_arg_aggregate",
        "model_fields.test_jsonfield.TestQuerying.test_key_sql_injection_escape",
    },
    SQL_ONLY_LOOKUPS: {
        "custom_lookups.tests.BilateralTransformTests.test_bilateral_fexpr",
        "custom_lookups.tests.BilateralTransformTests.test_bilateral_multi_value",
        "custom_lookups.tests.BilateralTransformTests.test_bilateral_order",
        "custom_lookups.tests.BilateralTransformTests.test_bilateral_upper",
        "custom_lookups.tests.BilateralTransformTests.test_div3_bilateral_extract",
        "custom_lookups.tests.BilateralTransformTests.test_transform_order_by",
        "custom_lookups.tests.LookupTests.test_basic_lookup",
        "custom_lookups.tests.LookupTests.test_custom_lookup_with_subquery",
        "custom_lookups.tests.LookupTests.test_custom_name_lookup",
        "custom_lookups.tests.LookupTests.test_div3_extract",
        "custom_lookups.tests.SubqueryTransformTests.test_subquery_usage",
    },
    INTROSPECTION: {
        "constraints.tests.UniqueConstraintTests.test_name",
    },
    EMPTY_PRIMARY_KEY: {
        "generic_relations_regress.tests.GenericRelationTests.test_gfk_to_model_with_empty_pk",
        "model_fields.test_foreignkey.ForeignKeyTests.test_empty_string_fk",
    },
    DATABASE_TIME_ZONE: {
        "timezones.tests.ForcedTimeZoneDatabaseTests.test_read_datetime",
        "timezones.tests.ForcedTimeZoneDatabaseTests.test_write_datetime",
    },
    CURSOR_INTERNALS: {
        "queries.test_iterator.QuerySetIteratorTests.test_default_iterator_chunk_size",
        "queries.test_iterator.QuerySetIteratorTests.test_iterator_chunk_size",
    },
    REFERENCE_CYCLES: {
        "select_related.tests.SelectRelatedTests.test_select_related_memory_leak",
    },
}

# The backend explains its Python plan (QuerySet.explain()); Django expects backends without
# SQL EXPLAIN to refuse.
EXPECTED_FAILURES: set[str] = {
    "queries.test_explain.ExplainUnsupportedTests.test_message",
}

# Django 6.1 split these tests into a part with extra() (named *_extra, in SKIPS) and a part
# without it; before 6.1 the whole test uses extra().
_EXTRA_BEFORE_6_1 = {
    "aggregation_regress.tests.AggregationTests.test_more_more",
    "aggregation_regress.tests.AggregationTests.test_more_more_more",
    "lookup.tests.LookupTests.test_values",
    "lookup.tests.LookupTests.test_values_list",
    "many_to_one.tests.ManyToOneTests.test_selects",
    "queries.tests.Queries1Tests.test_ticket7235",
    "queries.tests.Queries5Tests.test_ordering",
}

# The same reasons for tests that older Django versions name differently.
SKIPS_BY_VERSION: dict[tuple[int, int], dict[str, set[str]]] = {
    (5, 2): {RAW_SQL: _EXTRA_BEFORE_6_1},
    (6, 0): {RAW_SQL: _EXTRA_BEFORE_6_1},
}


def _exists(test_name: str) -> bool:
    """Whether ``app.module.Class.method`` exists; tests of other apps are kept as is."""
    if test_name.split(".", 1)[0] not in settings.INSTALLED_APPS:
        return True  # Django skips the entries of apps it does not run
    case_name, _, method = test_name.rpartition(".")
    try:
        case = import_string(case_name)
    except ImportError:
        return False
    return hasattr(case, method)


def skips() -> dict[str, set[str]]:
    """Skipped tests of the installed Django version, by reason."""
    merged: dict[str, set[str]] = {}
    for registry in (SKIPS, SKIPS_BY_VERSION.get(DJANGO_VERSION, {})):
        for reason, tests in registry.items():
            merged.setdefault(reason, set()).update(t for t in tests if _exists(t))
    return {reason: tests for reason, tests in merged.items() if tests}


def expected_failures() -> set[str]:
    """Expected failures of the installed Django version."""
    return {test for test in EXPECTED_FAILURES if _exists(test)}
