# 06. Запросы

Покрываемые требования: QRY-001 … QRY-012. Состав тестов повторяет модули тестов Django,
которые прогоняет django-mongodb-backend (`lookup`, `null_queries`, `or_lookups`, `ordering`,
`queries`, `many_to_one`, `many_to_many`, `m2m_through`, `one_to_one`, `model_inheritance`,
`proxy_models`, `select_related`, `prefetch_related`, `filtered_relation`, `aggregation`,
`annotations`, `expressions`, `expressions_case`, `db_functions`, `dates`, `datetimes`).

```gherkin
Сценарий: CRUD и методы QuerySet
  Покрывает: QRY-001
  Тест: tests/orm/test_crud.py (все тесты)

Сценарий: Lookup'ы полей
  Покрывает: QRY-003
  Тест: tests/orm/test_lookups.py::test_exact_iexact_and_in
  Тест: tests/orm/test_lookups.py::test_comparisons_and_range
  Тест: tests/orm/test_lookups.py::test_text_patterns
  Тест: tests/orm/test_lookups.py::test_date_lookups
  Тест: tests/orm/test_lookups.py::test_uuid_lookups
  Тест: tests/orm/test_lookups.py::test_lookups_across_relations

Сценарий: NULL в трёхзначной логике
  Покрывает: QRY-002
  Дано score = NULL у одной строки
  Тогда filter(score__lt=3) её не включает, exclude(score__lt=3) включает (как в SQL-бэкендах)
  И TRUE XOR UNKNOWN — UNKNOWN
  Тест: tests/orm/test_lookups.py::test_isnull_and_null_comparisons
  Тест: tests/orm/test_lookups.py::test_exclude_on_nullable_field_matches_sql
  Тест: tests/orm/test_lookups.py::test_q_objects
  Тест: tests/orm/test_lookups.py::test_f_expressions_in_filters

Сценарий: JSON lookup'ы и JSON null
  Покрывает: QRY-003, QRY-011, FMT-014
  Тогда filter(data=JSONNull()) (в Django 5.2 и 6.0 — filter(data=None)) находит JSON null,
    а data__isnull=True — SQL NULL
  Тест: tests/orm/test_lookups.py::test_json_lookups
  Тест: tests/orm/test_lookups.py::test_json_null_is_not_sql_null

Сценарий: Временные зоны
  Покрывает: QRY-011
  Тест: tests/orm/test_lookups.py::test_datetime_lookups_respect_time_zone

Сценарий: Сортировка
  Покрывает: QRY-004
  Тест: tests/orm/test_queries.py::test_default_and_explicit_ordering
  Тест: tests/orm/test_queries.py::test_nulls_ordering
  Тест: tests/orm/test_queries.py::test_ordering_by_related_fields
  Тест: tests/orm/test_queries.py::test_random_ordering

Сценарий: Join'ы и связи
  Покрывает: QRY-005
  Тест: tests/orm/test_queries.py::test_distinct_and_multivalued_joins
  Тест: tests/orm/test_queries.py::test_chained_filters_on_multivalued_relations
  Тест: tests/orm/test_queries.py::test_select_related_and_prefetch_related
  Тест: tests/orm/test_queries.py::test_reverse_relations_and_related_managers
  Тест: tests/orm/test_queries.py::test_m2m_through_model
  Тест: tests/orm/test_queries.py::test_self_referential_relations
  Тест: tests/orm/test_queries.py::test_multi_table_inheritance
  Тест: tests/orm/test_queries.py::test_proxy_model
  Тест: tests/orm/test_queries.py::test_filtered_relation

Сценарий: Агрегаты и группировка
  Покрывает: QRY-006
  Тест: tests/orm/test_aggregation.py::test_empty_aggregate
  Тест: tests/orm/test_aggregation.py::test_single_aggregates
  Тест: tests/orm/test_aggregation.py::test_statistical_aggregates
  Тест: tests/orm/test_aggregation.py::test_aggregate_with_filter
  Тест: tests/orm/test_aggregation.py::test_annotate_counts
  Тест: tests/orm/test_aggregation.py::test_annotate_aggregate_over_annotation
  Тест: tests/orm/test_aggregation.py::test_group_by_values
  Тест: tests/orm/test_aggregation.py::test_conditional_aggregation
  Тест: tests/orm/test_queries.py::test_values_annotate_group_by
  Тест: tests/orm/test_aggregation.py::test_string_agg_and_any_value (Django 6.0+)
  Тест: tests/orm/test_aggregation.py::test_bit_aggregates (Django 6.1+)

Сценарий: Выражения и функции
  Покрывает: QRY-007
  Тест: tests/orm/test_aggregation.py::test_annotate_expressions
  Тест: tests/orm/test_aggregation.py::test_case_when
  Тест: tests/orm/test_aggregation.py::test_text_functions
  Тест: tests/orm/test_aggregation.py::test_math_and_null_functions
  Тест: tests/orm/test_aggregation.py::test_integer_division_and_division_by_zero
  Тест: tests/orm/test_aggregation.py::test_date_functions
  Тест: tests/orm/test_aggregation.py::test_f_expression_updates

Сценарий: UUID4 и UUID7
  Покрывает: QRY-007, ARCH-010
  Дано Django 6.1+
  Тогда UUID4() даёт UUID версии 4
  И UUID7() даёт UUID версии 7 на Python 3.14+, а на более старом Python — NotSupportedError
  Тест: tests/orm/test_queries.py::test_uuid_functions

Сценарий: Комбинированные запросы
  Покрывает: QRY-008
  Тогда values_list() после union() применяется ко всем частям
  Тест: tests/orm/test_queries.py::test_combinators

Сценарий: Подзапросы
  Покрывает: QRY-012
  Тест: tests/orm/test_queries.py::test_subqueries

Сценарий: IN с подзапросом и с выражением
  Покрывает: QRY-003, QRY-012, ARCH-010
  Тогда pk__in=Subquery(qs) — все строки подзапроса (в Django 5.2 правая часть остаётся
    объектом Subquery, с 6.0 — Query)
  И author__in=OuterRef("pk") — одно значение, как `author_id IN (outer.id)` в SQL
  Тест: tests/orm/test_queries.py::test_in_with_subquery_and_expression

Сценарий: Предварительный отбор в iwe
  Покрывает: QRY-010
  Тогда pk, скаляры фронтматтера, isnull и связи-секции транслируются в фильтр iwe
  И неоднозначные строки ("5", "true"), отрицания, текстовые секции не транслируются
  И результат совпадает с полным чтением таблицы
  Тест: tests/backend/test_pushdown.py::test_translations
  Тест: tests/backend/test_pushdown.py::test_untranslatable_conditions_are_skipped
  Тест: tests/backend/test_pushdown.py::test_results_match_a_full_scan
  Тест: tests/backend/test_pushdown.py::test_filters_reach_iwe

Сценарий: select_for_update принимается
  Покрывает: QRY-009
  Тест: tests/orm/test_transactions.py::test_select_for_update_is_accepted
```
