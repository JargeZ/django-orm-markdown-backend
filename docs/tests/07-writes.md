# 07. Запись

Покрываемые требования: WRT-001 … WRT-011.

```gherkin
Сценарий: Автоинкремент pk
  Покрывает: WRT-001
  Тест: tests/orm/test_crud.py::test_create_assigns_sequential_auto_pk
  Тест: tests/orm/test_crud.py::test_auto_pk_follows_the_maximum
  Тест: tests/orm/test_crud.py::test_bulk_create_returns_pks

Сценарий: Повторный pk
  Покрывает: WRT-002
  Тест: tests/orm/test_constraints.py::test_duplicate_primary_key

Сценарий: NOT NULL
  Покрывает: WRT-003
  Тест: tests/orm/test_constraints.py::test_not_null

Сценарий: Уникальность
  Покрывает: WRT-004
  Тест: tests/orm/test_constraints.py::test_unique_field_on_insert_and_update
  Тест: tests/orm/test_constraints.py::test_unique_within_one_statement
  Тест: tests/orm/test_constraints.py::test_unique_together_and_conditional_unique
  Тест: tests/orm/test_constraints.py::test_validate_constraints_through_model_validation

Сценарий: CheckConstraint
  Покрывает: WRT-005
  Тест: tests/orm/test_constraints.py::test_check_constraint

Сценарий: Обновление
  Покрывает: WRT-006
  Тест: tests/orm/test_crud.py::test_save_updates_existing_row
  Тест: tests/orm/test_crud.py::test_save_update_fields
  Тест: tests/orm/test_crud.py::test_queryset_update_returns_matched_count
  Тест: tests/orm/test_crud.py::test_bulk_update

Сценарий: Удаление и каскады
  Покрывает: WRT-007
  Тест: tests/orm/test_crud.py::test_delete_instance_and_queryset
  Тест: tests/orm/test_crud.py::test_delete_cascades_and_sets_null

Сценарий: Проверка схемы при записи
  Покрывает: WRT-009, SCH-004
  Тест: tests/backend/test_schemas.py::test_writes_violating_the_schema_fail

Сценарий: Ошибка в середине оператора откатывает оператор
  Покрывает: WRT-011
  Тест: tests/orm/test_constraints.py::test_failed_statement_leaves_no_trace
```
