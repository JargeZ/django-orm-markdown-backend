# 11. Тестовый набор и демо-проект

Покрываемые требования: TST-001 … TST-006, DEMO-001 … DEMO-003.

```gherkin
Сценарий: Гейт task test
  Покрывает: TST-001, TST-004
  Когда запускается task test
  Тогда проходят ruff format --check, ruff check, mypy --strict и pytest -n auto
  Тест: Taskfile.yaml (задача test)

Сценарий: Временная тестовая БД на процесс pytest-xdist
  Покрывает: TST-002, TST-003
  Тест: tests/settings.py + django_markdown_backend/creation.py (каждый прогон)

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
