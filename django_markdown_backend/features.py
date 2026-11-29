"""Capabilities of the markdown backend.

See docs/spec/06-queries.md, 07-writes.md and 08-transactions.md.
"""

from __future__ import annotations

import uuid

from django.db.backends.base.features import BaseDatabaseFeatures
from django.utils.functional import cached_property

from django_markdown_backend import django_tests


class DatabaseFeatures(BaseDatabaseFeatures):
    minimum_database_version = (0, 36, 0)

    # Transactions are working-tree snapshots committed to git (TX-*).
    supports_transactions = True
    uses_savepoints = True
    can_release_savepoints = True
    atomic_transactions = True
    can_rollback_ddl = True
    supports_atomic_references_rename = True

    # Writes (WRT-*).
    supports_foreign_keys = False
    can_create_inline_fk = False
    indexes_foreign_keys = False
    supports_forward_references = True
    can_return_columns_from_insert = True
    can_return_rows_from_bulk_insert = True
    can_return_rows_from_update = False
    has_bulk_insert = True
    supports_ignore_conflicts = False
    supports_update_conflicts = False
    supports_update_conflicts_with_target = False
    supports_default_keyword_in_insert = False
    supports_default_keyword_in_bulk_insert = False
    supports_expression_defaults = True
    supports_stored_generated_columns = False
    supports_virtual_generated_columns = False
    supports_on_delete_db_cascade = False
    supports_on_delete_db_default = False
    supports_on_delete_db_null = False
    can_defer_constraint_checks = False
    supports_deferrable_unique_constraints = False
    supports_nulls_distinct_unique_constraints = True
    supports_column_check_constraints = True
    supports_table_check_constraints = True
    supports_partial_indexes = True
    supports_functions_in_partial_indexes = True
    supports_expression_indexes = True
    supports_covering_indexes = False
    supports_tablespaces = False
    supports_sequence_reset = False
    supports_unlimited_charfield = True
    supports_no_precision_decimalfield = False
    supports_comments = False
    supports_comments_inline = False
    supports_collation_on_charfield = False
    supports_collation_on_textfield = False
    supports_non_deterministic_collations = False
    prohibits_null_characters_in_text_exception = None
    interprets_empty_strings_as_nulls = False

    # Value types are Python objects end to end (QRY-011).
    has_native_boolean_field = True
    has_native_uuid_field = True
    has_native_duration_field = True
    has_native_json_field = True
    has_real_datatype = True
    supports_json_field = True
    supports_primitives_in_json_field = True
    supports_json_field_contains = True
    supports_json_negative_indexing = True
    has_json_object_function = True
    supports_temporal_subtraction = True
    supports_timezones = False
    has_zoneinfo_database = True
    supports_microsecond_precision = True

    # Queries (QRY-*): evaluated by the engine.
    can_use_chunked_reads = False
    allows_group_by_select_index = False
    allows_group_by_selected_pks = False
    supports_subqueries_in_group_by = True
    supports_boolean_expr_in_select_clause = True
    supports_comparing_boolean_expr = True
    supports_order_by_nulls_modifier = True
    nulls_order_largest = False
    order_by_nulls_first = True
    supports_aggregate_filter_clause = True
    supports_aggregate_distinct_multiple_argument = False
    supports_over_clause = False
    supports_select_union = True
    supports_select_intersection = True
    supports_select_difference = True
    supports_slicing_ordering_in_compound = True
    supports_parentheses_in_compound = True
    supports_regex_backreferencing = True
    supports_date_lookup_using_string = False
    supports_tuple_lookups = False
    supports_logical_xor = True
    greatest_least_ignores_nulls = False
    supports_bit_aggregations = True
    supports_default_in_bit_aggregations = True
    supports_any_value = True
    supports_uuid4_function = True
    # uuid.uuid7() is new in Python 3.14, like Django's SQLite backend.
    supports_uuid7_function = hasattr(uuid, "uuid7")
    supports_aggregate_order_by_clause = True
    has_select_for_update = False
    can_distinct_on_fields = False
    supports_select_for_update_with_limit = False
    supports_paramstyle_pyformat = False
    max_query_params = None

    # Introspection (MIG-005).
    supports_inspectdb = False
    can_introspect_default = False
    can_introspect_foreign_keys = False
    can_introspect_check_constraints = False
    can_introspect_json_field = False
    can_introspect_materialized_views = False
    can_clone_databases = True
    test_db_allows_multiple_connections = True

    # Django's own test suite (TST-007).
    @cached_property
    def django_test_skips(self) -> dict[str, set[str]]:  # type: ignore[override]
        skips: dict[str, set[str]] = dict(super().django_test_skips)
        for reason, tests in django_tests.skips().items():
            skips[reason] = skips.get(reason, set()) | tests
        return skips

    @cached_property
    def django_test_expected_failures(self) -> set[str]:  # type: ignore[override]
        return set(super().django_test_expected_failures) | django_tests.expected_failures()
