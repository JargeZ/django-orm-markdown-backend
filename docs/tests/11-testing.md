# 11. Тестовый набор и демо-проект

Покрываемые требования: TST-001 … TST-007, DEMO-001 … DEMO-003.

```gherkin
Сценарий: Гейт task test
  Покрывает: TST-001, TST-004
  Когда запускается task test
  Тогда проходят ruff format --check, ruff check, mypy --strict и pytest -n auto
  Тест: Taskfile.yaml (задача test)

Сценарий: Временная тестовая БД на процесс pytest-xdist
  Покрывает: TST-002, TST-003
  Тест: tests/settings.py + django_markdown_backend/creation.py (каждый прогон)

Сценарий: Тест-сьют Django проходит против бэкенда
  Покрывает: TST-007
  Дано каталог tests/ Django той же версии, что установлена
  Когда запускается task test:django
  Тогда каждое приложение из django_suite/run.py проходит: падают только тесты, перечисленные
    с причиной в django_markdown_backend/django_tests.py
  Тест: django_suite/run.py (task test:django)

Сценарий: assertNumQueries считает операторы бэкенда
  Покрывает: TST-007
  Тогда каждый execute_sql и каждая точка сохранения — одна запись в connection.queries_log;
    запрос, для которого Django получил EmptyResultSet, не выполняется и не считается
  Тест: Django basic, aggregation, prefetch_related (assertNumQueries)

Сценарий: Наполнение демо идемпотентно
  Покрывает: DEMO-001, DEMO-002
  Тест: tests/demo/test_demo.py::test_seed_is_idempotent

Сценарий: Все страницы админки демо открываются
  Покрывает: DEMO-003
  Тогда список, поиск, добавление, изменение, удаление и история каждой модели — 200
  Тест: tests/demo/test_demo.py::test_every_admin_page_renders
  Тест: tests/demo/test_demo.py::test_admin_filters_and_date_hierarchy

Сценарий: Изменения через админку
  Покрывает: DEMO-003
  Тест: tests/demo/test_demo.py::test_admin_add_change_delete
  Тест: tests/demo/test_demo.py::test_admin_changelist_edit_and_bulk_delete
  Тест: tests/demo/test_demo.py::test_protected_relation_blocks_delete
```
