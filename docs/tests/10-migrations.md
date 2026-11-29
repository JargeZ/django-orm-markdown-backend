# 10. Миграции

Покрываемые требования: MIG-001 … MIG-006. Операции миграций выполняются над временной
моделью `Pony`, как в `tests/migrations/test_operations.py` Django.

```gherkin
Сценарий: CreateModel пишет схему
  Покрывает: MIG-002, MIG-005, SCH-001
  Тест: tests/backend/test_migrations.py::test_create_model_writes_schema_and_binding

Сценарий: AddField дописывает значения по умолчанию
  Покрывает: MIG-002
  Тест: tests/backend/test_migrations.py::test_add_field_writes_defaults

Сценарий: AlterField переносит значение между фронтматтером и секцией
  Покрывает: MIG-002, FMT-004
  Тест: tests/backend/test_migrations.py::test_alter_field_moves_between_frontmatter_and_sections
  Тест: tests/backend/test_migrations.py::test_alter_field_converts_types_and_fills_nulls

Сценарий: RenameField переименовывает ключи и секции
  Покрывает: MIG-002
  Тест: tests/backend/test_migrations.py::test_rename_field_renames_keys_and_sections

Сценарий: RemoveField удаляет ключи и секции
  Покрывает: MIG-002
  Тест: tests/backend/test_migrations.py::test_remove_field_removes_keys_and_sections

Сценарий: Связи и промежуточные таблицы M2M
  Покрывает: MIG-002, FMT-016
  Тест: tests/backend/test_migrations.py::test_relations_and_m2m_tables

Сценарий: AlterModelTable и DeleteModel
  Покрывает: MIG-002
  Тест: tests/backend/test_migrations.py::test_rename_table_and_delete_model

Сценарий: RunSQL и RunPython
  Покрывает: MIG-004
  Тест: tests/backend/test_migrations.py::test_run_sql_is_not_supported_and_run_python_works

Сценарий: История миграций в репозитории, sqlmigrate
  Покрывает: MIG-001
  Тест: tests/backend/test_migrations.py::test_migration_history_lives_in_the_repository

Сценарий: flush
  Покрывает: MIG-006
  Тест: tests/backend/test_migrations.py::test_flush_deletes_documents_but_keeps_schemas
```
