# 11. Тестовый набор и демо-проект

Покрываемые требования: TST-001 … TST-010, ARCH-010, DEMO-001 … DEMO-003.

```gherkin
Сценарий: Гейт task test
  Покрывает: TST-001, TST-004, TST-008
  Когда запускается task test
  Тогда проходят ruff format --check, ruff check, mypy --strict и pytest -n auto
  И перед pytest поднимается git-хост, а тесты удалённого репозитория не пропускаются
    (MARKDOWN_GIT_SERVER=required)
  Тест: Taskfile.yaml (задачи test, pytest, git-server:up)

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

Сценарий: Реестр пропусков сьюта Django зависит от версии
  Покрывает: TST-007, ARCH-010
  Дано запись реестра, теста которой нет в установленной версии Django
  Тогда она не попадает в django_test_skips и django_test_expected_failures
  И записи SKIPS_BY_VERSION добавляются только для своей версии
  Тест: tests/backend/test_django_suite.py::test_registry_follows_the_django_version
  Тест: tests/backend/test_django_suite.py::test_features_use_the_registry
  Тест: tox.ini (среды py313-django{52,60,61}-suite)

Сценарий: Матрица версий Python и Django
  Покрывает: TST-009, ARCH-010
  Дано tox.ini со средами по таблице ARCH-010
  Когда запускается task test:matrix
  Тогда pytest проходит в каждой среде; py314-djangomain не влияет на результат
  Тест: tox.ini (task test:matrix)

Сценарий: Список сред tox совпадает с поддерживаемыми версиями
  Покрывает: TST-009, ARCH-010
  Тогда env_list и метка suite в tox.ini, факторы django*, requires-python, зависимость django и
    классификаторы в pyproject.toml и матрица CI описывают одну таблицу ARCH-010
  И CI не запускает тест-сьют Django (только локально)
  Тест: tests/backend/test_versions.py::test_tox_env_list_is_the_support_table
  Тест: tests/backend/test_versions.py::test_tox_django_factors_pin_each_version
  Тест: tests/backend/test_versions.py::test_package_metadata_matches
  Тест: tests/backend/test_versions.py::test_ci_matrix_matches
  Тест: tests/backend/test_versions.py::test_skip_registry_versions_are_supported

Сценарий: Git-хост поднимается и выгружает клиентские файлы
  Покрывает: TST-008
  Когда выполняется task git-server:up
  Тогда в .tools/git-server/ есть server.json, client_key (0600), known_hosts, ssh_config,
    ca.pem и gitconfig, а повторный up переиспользует запущенный хост
  Тест: tests/backend/test_remote.py (фикстура git_server)

Сценарий: Хуки коммита проходят на всём репозитории
  Покрывает: TST-010
  Когда выполняется task hooks:run (pre-commit run --all-files)
  Тогда gitleaks, TruffleHog, detect-private-key, check-added-large-files, ruff check и
    ruff format проходят, а история коммитов не содержит секретов (gitleaks git, trufflehog git)
  Тест: .pre-commit-config.yaml (task hooks:run)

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
