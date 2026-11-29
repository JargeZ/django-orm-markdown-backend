# 09. Схемы моделей

Покрываемые требования: SCH-001 … SCH-005.

```gherkin
Сценарий: Файл схемы и привязка
  Покрывает: SCH-001, SCH-002
  Тогда .iwe/schemas/testapp_author.yaml описывает столбцы фронтматтера, привязка match = "testapp_author/*"
  Тест: tests/backend/test_schemas.py::test_schema_file_and_binding

Сценарий: choices — enum, поля секций не в схеме фронтматтера
  Покрывает: SCH-002
  Тест: tests/backend/test_schemas.py::test_choices_become_enum

Сценарий: document_schema описывает секцию поля
  Покрывает: SCH-003
  Тест: tests/backend/test_schemas.py::test_document_schema_is_merged
  Тест: tests/backend/test_schemas.py::test_body_schema_is_checked

Сценарий: Запись с нарушением схемы
  Покрывает: SCH-004
  Тогда неверный choice и превышение max_length — DataError, файлы не меняются
  Тест: tests/backend/test_schemas.py::test_writes_violating_the_schema_fail

Сценарий: markdown_validate
  Покрывает: SCH-005
  Дано файл, исправленный вручную с нарушением схемы
  Тогда команда печатает "<key> › frontmatter ..." и завершается ошибкой
  Тест: tests/backend/test_schemas.py::test_markdown_validate_command
```
