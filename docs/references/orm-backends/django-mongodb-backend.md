# django-mongodb-backend — исследование ORM-бэкенда Django для MongoDB

Commit для permalink'ов: `d7b8fbac220421a227731be3de8b11a72e70cb88`.

## Суть

`django-mongodb-backend` — официальный бэкенд Django ORM для MongoDB, разрабатываемый и
поддерживаемый MongoDB Inc. (пакет `django_mongodb_backend`, репозиторий
`github.com/mongodb/django-mongodb-backend`). Он подключается через `DATABASES["ENGINE"] =
"django_mongodb_backend"` и транслирует SQL-подобное дерево запросов Django (`Query`,
`WhereNode`, `Expression`, `Lookup`) в конвейеры агрегации MongoDB (MQL, `$match`/`$lookup`/
`$group`/...), а не в SQL-текст. Это зрелый пример **secondary-по-духу** (не SQL) бэкенда,
живущего рядом с "полноценными" бэкендами Django и явно документирующего, какая часть ORM не
поддерживается и почему. Для нашего проекта он интересен как готовый шаблон: как минимально
реализовать все обязательные классы бэкенда, как декларативно и тестируемо сообщать о частичной
поддержке (`DatabaseFeatures.django_test_skips` / `django_test_expected_failures` /
`django_test_expected_raises`), и как переиспользовать сам тестовый набор Django вместо
написания всего с нуля.

## Ключевые принципы

### 1. Инфраструктура

**Пакетирование.** Собирается через `hatchling` + `hatch-requirements-txt`, версия читается из
`django_mongodb_backend/__init__.py`, зависимости — из `requirements.txt` (`django>=6.1,<6.2`,
`pymongo>=4.7,<5.0`). Опциональные extra: `docs` (sphinx/furo) и `encryption` (pymongo с
Queryable Encryption).
(`pyproject.toml:1-52`, `requirements.txt:1-2`)

**Линт/типизация.** `ruff` — единственный линтер/форматтер (`line-length = 100`, включён
широкий набор правил `E,F,W,B,I,ARG,C4,EM,ICN,G,PGH,PIE,PL,PTH,RET,RUF,S,SIM,T20,UP,YTT,EXE`).
`mypy` настроен в `[tool.mypy]` как `strict = true` (с исключениями `type-arg`, `no-any-return`,
и послаблением для `test.*`), **но mypy не вызывается ни в pre-commit, ни в GitHub Actions** —
конфиг есть, а исполнения в CI нет (проверено: `grep mypy` не находит его ни в
`.pre-commit-config.yaml`, ни в `.github/workflows/linters.yml`). Отдельно есть `doc8` и
`rstcheck` для `.rst`-документации и `codespell`.
(`pyproject.toml:59-71`, `pyproject.toml:73-140`)

`pre-commit` хуки: стандартные `pre-commit-hooks` (large-files, case-conflict, yaml/toml/json,
trailing-whitespace...), `ruff` + `ruff-format` (автофикс), `blacken-docs` (форматирует
код-блоки внутри `.rst`), `pygrep-hooks`/`rstcheck` для документации, `shellcheck`, `doc8`,
`check-jsonschema` для workflow-файлов и `codespell` — часть хуков помечена `stages: [manual]` и
запускается только явно (`pre-commit run --hook-stage=manual --all-files` в CI).
(`.pre-commit-config.yaml:1-79`)

**Тестирование (test runner).** Это ключевая особенность: тестов **не запускают через
pytest** — используется собственный тестраннер Django (`django-repo/tests/runtests.py`) поверх
форка Django, поддерживаемого самой MongoDB: `mongodb-forks/django`, ветка `mongodb-6.1.x`
(соответствует ветке фичи Django). Контрибьютор клонирует этот форк рядом, ставит его как
Django, копирует туда файл настроек `test_mongo.py`/`django_settings.py` и запускает
`./tests/runtests.py --settings=test_mongo <app_dir>`. Директории тестов самого бэкенда лежат в
`django-mongodb-backend/tests/*_` (с завершающим `_`, чтобы не путаться с одноимёнными
директориями теста Django) и передаются runtests.py как обычные app-директории.
(`docs/internals/contributing/unit-tests.rst:1-90`)

CI (`GitHub Actions`, `.github/workflows/test-python.yml`) автоматизирует то же самое: чекаутит
`django-mongodb-backend`, ставит его (`pip install -e .`), чекаутит `mongodb-forks/django@mongodb-6.1.x`
в `django_repo`, ставит Django и `tests/requirements/py3.txt`, копирует
`.github/workflows/*_settings.py` в `django_repo/tests/`, копирует `.github/workflows/runtests.py`
как `django_repo/tests/runtests_.py`, поднимает MongoDB 7.0 сервисным контейнером
(`supercharge/mongodb-github-action`) и запускает `python3 django_repo/tests/runtests_.py`.
(`.github/workflows/test-python.yml:1-59`)

Матрица CI на **Evergreen** (`.evergreen/config.yml`) шире: build variants
`tests-7-noauth-nossl`, `tests-7-auth-ssl`, `tests-8-noauth-nossl`, `tests-8-auth-ssl` (MongoDB
7.0/8.0 × auth/ssl комбинации), плюс `tests-8-qe-local`/`tests-8-qe-aws` (Queryable Encryption с
локальным и AWS KMS, реплика-сет, `DJANGO_SETTINGS_MODULE=encrypted_settings` /
`encrypted_aws_settings`) и ежедневный `performance-tests` (`batchtime: 1440`). Тесты шифрования
запускаются отдельной задачей `run-encryption-tests` с поднятием csfle-серверов.
(`.evergreen/config.yml:170-260`, `.evergreen/run-tests.sh:1-33`)

Отдельный воркфлоу `linters.yml` гоняет: `pre-commit run --hook-stage=manual --all-files`, сборку
документации Sphinx (`make html`) и ежедневный `linkcheck` (только по `schedule`/`workflow_dispatch`,
с 3 повторами по 60 сек., т.к. страницы `mongodb.com/docs` иногда временно 404-ят).
(`.github/workflows/linters.yml:1-79`)

**Локальное окружение (CONTRIBUTING).** `CONTRIBUTING.md` в корне очень короткий и ссылается на
readthedocs-версию `docs/internals/contributing/`: issue tickets → GitHub issues,
bugfix → PR напрямую, крупные изменения → сначала issue для согласования подхода; полные правила
(code style, testing, docs, AI-политика) — в документации.
(`CONTRIBUTING.md:1-16`, `docs/internals/contributing/index.rst:1-16`)

Порядок настройки dev-окружения из `unit-tests.rst`: форкнуть репозиторий → создать venv →
`pip install -e .` → клонировать `mongodb-forks/django` (ветка под версию Django) → `pip install
-e .` этого форка + `pip install -r tests/requirements/py3.txt` → запустить локальный `mongod` →
создать `tests/test_mongo.py` с `DATABASES` (ENGINE=`django_mongodb_backend`,
`DATABASE_ROUTERS=["django_mongodb_backend.routers.MongoRouter"]`,
`DEFAULT_AUTO_FIELD="django_mongodb_backend.fields.ObjectIdAutoField"`) → запускать
`./tests/runtests.py --settings=test_mongo <app>`. Явное предупреждение: не запускать вообще все
тесты без указания конкретных app-директорий — "will take hours".
(`docs/internals/contributing/unit-tests.rst:13-89`)

### 2. Структура ORM-бэкенда

Пакет `django_mongodb_backend/` реализует полный, но нестандартный набор классов Django-бэкенда
плюс собственную "SQL→MQL" инфраструктуру:

- `base.py` — `DatabaseWrapper(BaseDatabaseWrapper)`: связывает все под-классы через атрибуты
  `SchemaEditorClass`, `client_class`, `creation_class`, `features_class`,
  `introspection_class`, `ops_class`, `validation_class`; хранит словари `data_types`,
  `operators`, `mongo_operators`, `mongo_expr_operators` (маппинг lookup'ов Django на
  MQL-операторы `$eq/$gt/$in/$regex/...`); управляет пулом `MongoClient` через
  `_connection_pools` (class-level dict) и предоставляет свой транзакционный API
  (`start_transaction_mongo`/`commit_mongo`/`rollback_mongo`) и свойства для Queryable
  Encryption (`auto_encryption_opts`, `client_encryption`, `key_vault`, `kms_provider`,
  `kms_credentials`). Также определяет класс `Cursor`, все методы которого (`execute`,
  `executemany`, `callproc`) намеренно бросают `NotSupportedError`, так как у MongoDB нет
  DB-API-курсоров.
  (`django_mongodb_backend/base.py:32-52`, `57-224`, `225-247`, `295-343`, `353-407`, `408-462`)
- `features.py` — `DatabaseFeatures(GISFeatures, BaseDatabaseFeatures)`: десятки
  `supports_*`/`has_*`-флагов + три больших словаря/структуры для интеграции с тестовым набором
  Django (см. §3). (`django_mongodb_backend/features.py:16-63`)
- `operations.py` — `DatabaseOperations(GISOperations, BaseDatabaseOperations)`: конвертация
  Python↔BSON значений (`adapt_*field_value`, `convert_*field_value`), `combine_expression`
  (арифметика `F() + F()` → `$add`/`$subtract`/...), `sql_flush`/`execute_sql_flush`
  (`collection.delete_many({})` вместо `TRUNCATE`), а также блок методов, генерирующих
  **фиктивный SQL** (`date_extract_sql`, `datetime_trunc_sql`, `format_for_duration_arithmetic`
  и т.п.) — они существуют только потому, что часть Django (например, часть `Trunc`/`Extract`
  до момента вызова `as_mql`) исторически ожидает SQL-текст на промежуточном шаге.
  (`django_mongodb_backend/operations.py:26-40`, `42-238`, `262-269`, `336-381`)
- `schema.py` — `DatabaseSchemaEditor(GISSchemaEditor, BaseSchemaEditor)`: вместо `CREATE
  TABLE`/`ALTER TABLE`/DDL вызывает методы PyMongo (`create_collection`, `create_indexes`,
  `update_many` с `$rename`/`$unset`/`$set` для правки существующих документов при
  add/remove/alter field, `drop_index`, `rename`). Отдельно обрабатывает индексы полнотекстового
  поиска (`SearchIndexModel`, ожидание готовности индекса поллингом) и построение карты
  зашифрованных полей для Queryable Encryption (`_get_encrypted_fields`). Декоратор
  `ignore_embedded_models` делает большинство DDL-методов no-op для `EmbeddedModel` (у него нет
  своей коллекции). (`django_mongodb_backend/schema.py:16-31`, `34-71`, `197-231`, `368-453`)
- `compiler.py` (1394 строки) — аналог `SQLCompiler`/`SQLInsertCompiler`/`SQLDeleteCompiler`/
  `SQLUpdateCompiler`/`SQLAggregateCompiler`, но строит не строку SQL, а список стадий
  aggregation pipeline MongoDB (`self.aggregation_pipeline`, `self.search_pipeline`,
  `self.window_pipeline`, `self.having_match_mql`). Логика `$group`/`$project` для агрегатов —
  например, `_get_replace_expr` заменяет `Sum(..., distinct=True)` на `$addToSet` +
  `NullSafeArraySum`, чтобы обойти отсутствие `DISTINCT` в MQL-аккумуляторах.
  (`django_mongodb_backend/compiler.py:1-49`, `27-126`, `1220-1394`)
- `query.py` — класс `MongoQuery`: держит все части будущего pipeline (`match_mql`,
  `aggregation_pipeline`, `search_pipeline`, `window_pipeline`, `project_fields`,
  `subquery_lookup`...) и собирает их в порядке в `get_pipeline()`; выполняет запрос через
  `collection.aggregate(self.get_pipeline())`. Здесь же — **регистрация MQL-версий базовых узлов
  дерева запроса** Django: `register_nodes()` навешивает метод `as_mql` прямо на классы Django
  `WhereNode`, `Join`, `ExtraWhere`, `NothingNode` (по сути — патчинг чужих классов вместо
  наследования), плюс декоратор `wrap_database_errors`, превращающий
  `DuplicateKeyError`/`BulkWriteError` в `django.db.IntegrityError`, а прочие `PyMongoError` — в
  `DatabaseError`. (`django_mongodb_backend/query.py:17-31`, `34-173`, `190-361`, `432-436`)
- `query_utils.py` — вспомогательные функции `process_lhs`/`process_rhs`/`is_constant_value`,
  общие для lookup'ов и функций при построении MQL-выражений.
  (`django_mongodb_backend/query_utils.py:1-80`)
- `creation.py` — `DatabaseCreation`: создание/уничтожение тестовой БД (`_execute_create_test_db`,
  `_destroy_test_db` дропает все коллекции кроме `system.*`), плюс метод
  `mark_expected_failures_and_skips()`, который **динамически оборачивает** тестовые методы
  Django декоратором `assertRaises(exc, msg)` по данным
  `features.django_test_expected_raises` — это мост между декларативными списками в `features.py`
  и реальным запуском чужого тестового набора. (`django_mongodb_backend/creation.py:33-92`)
- `introspection.py` — `DatabaseIntrospection`: `table_names()` = `list_collections()`,
  `get_constraints()` объединяет обычные MongoDB-индексы (`index_information()`) и
  Atlas Search/Vector Search индексы (`list_search_indexes()`); никакого `get_table_description`
  (соответствует `supports_inspectdb = False` в features).
  (`django_mongodb_backend/introspection.py:1-69`)
- `client.py` — `DatabaseClient`: `dbshell` запускает `mongosh` вместо `psql`/`mysql`.
  (`django_mongodb_backend/client.py:1-51`)
- `validation.py` — `DatabaseValidation`: `check_field_type()` возвращает `checks.Error` для
  `AutoField`/`BigAutoField`/`SmallAutoField` с подсказкой использовать
  `ObjectIdAutoField`. (`django_mongodb_backend/validation.py:1-21`)
- `transaction.py` — собственный `atomic()`/контекст-менеджер `Atomic`, независимый от
  `django.db.transaction.atomic` (тот — no-op на этом бэкенде, см. §3).
  (`django_mongodb_backend/transaction.py:1-63`)
- `routers.py` — `MongoRouter.allow_migrate()` запрещает миграции для `EmbeddedModel`
  (у них нет своей коллекции). (`django_mongodb_backend/routers.py:1-18`)
- `models.py` — `EmbeddedModel(models.Model)` — абстрактная `managed = False` модель для
  embedded-документов; `save()`/`delete()` бросают `NotSupportedError`.
  (`django_mongodb_backend/models.py:1-77`)
- `managers.py`, `queryset.py` — `MongoManager`/`MongoQuerySet` (добавляют, например,
  `raw_aggregate()` вместо `raw()`) и `EmbeddedModelManager`, у которого `all/get/filter/create/
  update/delete` все явно бросают `NotSupportedError`.
  (`django_mongodb_backend/managers.py:1-38`)
- `utils.py` — `check_django_compatibility()` (сверяет мажор.минор версии пакета и Django),
  `OperationDebugWrapper`/`OperationCollector` — обёртки над PyMongo `Collection`/`Database`,
  логирующие вызовы как `db.<collection>.<op>(...)` (аналог SQL-логирования Django), плюс
  `model_has_encrypted_fields()`. (`django_mongodb_backend/utils.py:13-27`, `56-169`)
- Пакеты-подсистемы: `fields/` (ObjectIdField/ObjectIdAutoField, ArrayField, EmbeddedModelField,
  EmbeddedModelArrayField, Polymorphic-варианты, encryption-миксины), `functions/`
  (`base.py`/`comparison.py`/`datetime.py`/`json.py`/`math.py`/`text.py`/`uuid.py`/`window.py`) —
  `as_mql`-реализации для встроенных database functions Django, `lookups.py` — то же для lookup'ов
  (`builtin_lookup_expr`/`builtin_lookup_path`), `expressions/` (`builtins.py`, `expressions.py`,
  `search.py` — `SearchVector`/`SearchExpression` для Atlas Search), `aggregates.py`,
  `constraints.py`, `indexes.py` (обычные + `SearchIndex`/`VectorSearchIndex`), `forms/`,
  `gis/` (GIS-специфичные Features/Operations/SchemaEditor/lookups), `management/commands/`
  (переопределённые `makemigrations`/`migrate`, плюс `showencryptedfieldsmap`), `db/migrations/
  autodetector.py`. Все "register_*" функции вызываются один раз при импорте пакета в
  `__init__.py`, монки-патча классы Django методом `as_mql`:
  ```
  register_aggregates(); register_constraints(); register_expressions();
  register_fields(); register_functions(); register_indexes();
  register_lookups(); register_nodes(); register_urls()
  ```
  (`django_mongodb_backend/__init__.py:1-28`)

Общая архитектурная идея: **не переписывать Query/Expression/Lookup классы Django, а
дописать в них метод `as_mql()` рядом с существующим `as_sql()`**, и в компиляторе вместо
generate-SQL-строки собирать pipeline вызовами `as_mql()`. Это позволяет reuse почти всего
"верхнего" ORM-слоя Django (построение `Query`, `QuerySet`, менеджеры, миграции) и переписать
только "нижний" слой компиляции.

### 3. Частичная функциональность

Django поддерживает контракт для backend-разработчиков специально для *неполных* бэкендов:
`BaseDatabaseFeatures` определяет как булевы `supports_*`/`has_*` флаги, так и три словаря,
которые **интегрированы с самим тестраннером Django** — именно ими данный проект и пользуется,
чтобы одновременно (а) документировать, что не работает, и (б) не блокировать прогон
неадаптированного тестового набора Django:

- `_django_test_expected_failures` (через `django_test_expected_failures`) — тест должен
  провалиться (`expectedFailure`), пример: JSONField не может отличить JSON `null` от SQL `null`
  (`model_fields.test_jsonfield.TestSaveLoad.test_json_null_different_from_sql_null`).
  (`django_mongodb_backend/features.py:70-148`)
- `_django_test_skips` (через `django_test_skips`) — тест целиком пропускается с человекочитаемой
  причиной как ключом словаря, например `"Database defaults aren't supported by MongoDB."`,
  `"AutoField not supported."`, `"Custom lookups are not supported."`,
  `"Database caching not implemented."` → `{"cache.tests.CreateCacheTableForDBCacheTests",
  "cache.tests.DBCacheTests", "cache.tests.DBCacheWithTimeZoneTests"}`.
  (`django_mongodb_backend/features.py:150-477`)
- `_django_test_expected_raises` (через `django_test_expected_raises`) — тест должен упасть с
  конкретным исключением/сообщением, например `(NotSupportedError, "QuerySet.prefetch_related()
  is not supported on MongoDB.")` привязан к десяткам тестов `prefetch_related.*`. Эти пары
  динамически применяются к тестовым методам через `DatabaseCreation.mark_expected_failures_and_
  skips()` → `assertRaises(exception, message)` (см. §2), т.е. сам код бэкенда *патчит* тесты
  Django во время инициализации тестовой БД. (`django_mongodb_backend/features.py:480-740`,
  `django_mongodb_backend/creation.py:70-92`)

Флаги `supports_*` явно False с комментариями-обоснованиями: `supports_transactions = False`
("django.db.transaction.atomic() — no-op на этом бэкенде", хотя MongoDB *умеет* транзакции —
см. `_supports_transactions`/`supports_queryable_encryption`), `supports_foreign_keys = False`,
`can_introspect_foreign_keys = False`, `supports_microsecond_precision = False` ("BSON Date
не хранит микросекунды"), `supports_timezones = False` ("MongoDB хранит datetime в UTC"),
`supports_ignore_conflicts = False`, `supports_inspectdb = False`, `uses_savepoints = False`.
(`django_mongodb_backend/features.py:16-62`)

Помимо статических флагов есть **вычисляемые во время выполнения** флаги через
`cached_property`, зависящие от реальной версии/топологии сервера:
`mongodb_version`/`is_mongodb_8_0`/`is_mongodb_8_3` (запрос версии сервера один раз и кэш на
время жизни соединения), `supports_search` (проба `list_search_indexes()`, ловит
`OperationFailure`, если сервер не Atlas), `_supports_transactions` (реплика-сет/шардированный
кластер через команду `hello`), `supports_queryable_encryption` (комбинация enterprise/Atlas +
транзакции + версия ≥8.0). (`django_mongodb_backend/features.py:757-816`)

Прямые `raise NotSupportedError(...)` встречаются по всему коду в местах, где у MongoDB
принципиально нет аналога: `Cursor.execute/executemany/callproc` (`base.py`), `EmbeddedModels
cannot be deleted/saved/queried/created/updated` (`models.py`, `managers.py`),
`extra_where()` → `"QuerySet.extra() is not supported on MongoDB."` (`query.py:176-177`),
`MongoQuery.delete()` → `"Cannot use QuerySet.delete() when a subquery is required."`
(`query.py:70-71`).

Стратегия "минимум-сначала, потом флаги": по коммитам в `docs/releases/` видно, что фичи
добавлялись поэтапно (например, `difference()`/`intersection()` добавлены только в 6.0.2, кэш
добавили и затем убрали — см. §8). Практический рецепт для нового бэкенда, который читается из
этого проекта: (1) реализовать минимальный набор классов с `supports_*` по умолчанию из
`BaseDatabaseFeatures` (в основном `False`/безопасные значения), (2) поднять маленький "happy
path" (create/read через минимальный `Cursor`/`SchemaEditor`), (3) прогнать чужой тестовый набор,
(4) на каждый провал — решить: чинить, или задокументировать как `django_test_skips` /
`django_test_expected_failures` / `django_test_expected_raises` с текстовой причиной, которая
одновременно документация и работающий тест.

### 4. Тест-кейсы: где и как описаны

Тесты **не описываются в отдельных Gherkin/spec-файлах** — они либо (а) код самого Django
(unittest-классы) в форкнутом репозитории `mongodb-forks/django`, либо (б) обычный Python-код в
`tests/*_` этого репозитория. Выбор, какие app'ы (директории) Django запускаются, зашит как
**список включения** `test_apps` в `.github/workflows/runtests.py` (191 строка): большой
статический список имён Django test-app'ов (`admin_changelist`, `aggregation`, `annotations`,
..., `xor_lookups` — порядка 140 записей) плюс динамически добавленный список директорий
`tests/*_` из этого репозитория (кроме `gis_tests_`, который включается отдельно только если
доступны GDAL/GEOS). Для каждого app'а скрипт вызывает
`python3 runtests.py <app_name> --settings <settings_module> -v 2`, используя
`mongodb_settings` (с `DATABASE_ROUTERS=["...MongoRouter"]`) для директорий с суффиксом `_`
(собственные тесты) и `django_settings` (обычный `DATABASES`, без роутера — "some of Django's
tests aren't compatible with extra DATABASE_ROUTERS") для немодифицированных тестов Django.
(`.github/workflows/runtests.py:8-191`)

Файлы настроек Django-тестов лежат прямо в `.github/workflows/*_settings.py` и копируются в
`django_repo/tests/` перед прогоном: `django_settings.py` (обычный `DATABASES` с
`ENGINE=django_mongodb_backend`, `DEFAULT_AUTO_FIELD=...ObjectIdAutoField`,
`PASSWORD_HASHERS=(MD5PasswordHasher,)`, `USE_TZ=False`), `mongodb_settings.py` (наследует
`django_settings`, добавляет алиас `"encrypted"` и роутер), `encrypted_settings.py`/
`encrypted_aws_settings.py` (наследуют по цепочке, добавляют `AutoEncryptionOpts` для Queryable
Encryption). (`.github/workflows/django_settings.py:1-37`, `.github/workflows/mongodb_settings.py:1-5`)

Нет отдельного файла с "exclusion list" по имени — вместо явного списка исключений (как,
например, в некоторых других сторонних бэкендах) *исключения выражены декларативно внутри
исходного кода бэкенда* (`DatabaseFeatures.django_test_skips` и соседи в §3), а не в
конфигурации тестраннера. Список `test_apps` в `runtests.py` — это, по сути, "какие каталоги
запускать вообще", а не "какие тесты внутри исключить"; тонкая настройка (какие именно тесты
внутри app'а пропустить/ожидать ошибку) происходит через `features.py`.

`django_mongodb_backend/test.py` определяет `MongoTestCaseMixin` — набор ассертов
(`assertAggregateQuery`, `assertInsertQuery`, `assertUpdateQuery`, `assertUpdateOneQuery`),
которые парсят строку залогированного запроса вида `db.<collection>.aggregate(<pipeline>)` (та же
форма, что выдаёт `OperationDebugWrapper.log`, см. §2) и сравнивают распарсенный pipeline с
ожидаемым — это Mongo-специфичный аналог `assertNumQueries`/`captured-sql` тестов Django.
(`django_mongodb_backend/test.py:1-61`)

### 5. Общие и специфичные тест-кейсы

**Общие (запускаются как есть, без адаптации, только с другим `ENGINE`)** — все app'ы из
статического списка `test_apps` в `runtests.py` (см. §4): `basic`, `queries`, `lookup`,
`expressions`, `aggregation`, `annotations`, `migrations`, `model_fields`, `schema`, `backends`,
`async`, `auth_tests`, `admin_*`, `serializers`, `transactions`, `introspection`,
`invalid_models_tests` и т.д. Это самый настоящий Django test suite — файлы физически лежат в
клонированном `mongodb-forks/django/tests/<app>/`, а не в этом репозитории; иногда Django-форк
содержит минимальные "test suite adaptations" (по формулировке `unit-tests.rst`:
"This fork has some test suite adaptions for Django MongoDB Backend"), но сам список тестов —
общий с апстримом Django. (`docs/internals/contributing/unit-tests.rst:36-38`,
`.github/workflows/runtests.py:8-165`)

**Специфичные (только в этом репозитории, суффикс `_`)** — каталоги `tests/*_`, каждый
соответствует одноимённому app'у Django, но содержит **дополнительные** файлы для Mongo-only
функциональности:
- `tests/model_fields_/test_embedded_model.py`, `tests/model_fields_/test_arrayfield.py` —
  `EmbeddedModelField`/`ArrayField` (нет аналога в SQL-бэкендах).
- `tests/schema_/test_embedded_model.py`, `tests/constraints_/test_embedded_fields.py`,
  `tests/indexes_/test_embedded_fields.py` — DDL/индексы/констрейнты для embedded-документов.
- `tests/queries_/test_mql.py`, `tests/aggregation_/test_mql.py` — прямая проверка
  сгенерированного MQL/aggregation pipeline (аналог "проверка сгенерированного SQL" в других
  бэкендах, но выражена через `assertAggregateQuery` из `test.py`).
- `tests/queries_/test_objectid.py` — специфика `ObjectId` как первичного ключа.
- `tests/search_/test_search.py` — Atlas full-text/vector search индексы.
- `tests/encryption_/*` — Queryable Encryption (шифрованные поля, `showencryptedfieldsmap`).
- `tests/raw_query_/test_raw_aggregate.py` — `MongoQuerySet.raw_aggregate()`, замена
  недоступного `QuerySet.raw()` (raw SQL).
- `tests/gis_tests_/` — GIS/геопространственные индексы и lookup'ы специфично для Mongo-бэкенда
  GIS-слоя (`django_mongodb_backend/gis/`).
- `tests/models_/test_routers.py` — поведение `MongoRouter.allow_migrate()` для `EmbeddedModel`.
- `tests/dbshell_/tests.py` — специфика запуска `mongosh` вместо `psql`/`mysql`/`sqlite3`.
(листинг подтверждён `find tests/*_ -maxdepth 1 -name "*.py"`, август 2026 снимок дерева)

### 6. Минимальная реализация бэкенда

Судя по фактическому размеру и содержанию файлов, минимально необходимый и неизбежно сложный
костяк выглядит так (размеры — реальные `wc -l` на момент исследования):

| Класс/файл | Обязателен? | Насколько тривиален здесь |
|---|---|---|
| `DatabaseWrapper` (`base.py`, 463 строки) | да, всегда | Нетривиален: держит словари операторов, пул соединений, транзакционный API, Queryable Encryption. Ядро проекта. |
| `DatabaseFeatures` (`features.py`, 817 строк) | да | Технически "просто атрибуты", но здесь разрослась до полноценной базы данных "что не работает и почему" — самый большой файл после `compiler.py`. |
| `DatabaseOperations` (`operations.py`, 381 строка) | да | Средне: обязательные конвертеры значений (`adapt_*`/`convert_*`) плюс SQL-заглушки для функций типа `EXTRACT`. |
| `DatabaseClient` (`client.py`, 51 строка) | да, но может быть минимальным | Тривиален — только сборка аргументов для `mongosh`. |
| `DatabaseCreation` (`creation.py`, 92 строки) | да | Средне: обязательна для test-runner'а Django, здесь усложнена интеграцией с `django_test_expected_raises`. |
| `DatabaseIntrospection` (`introspection.py`, 69 строк) | да (Django требует атрибут), но может быть почти пустой | Здесь минимальна и осознанно урезана: `supports_inspectdb=False`, `can_introspect_foreign_keys=False` — реализованы только `table_names()`/`get_constraints()`. |
| `DatabaseValidation` (`validation.py`, 21 строка) | нет (есть базовая реализация в Django) | Тривиальна: единственный кастомный чек — запрет AutoField. |
| `SchemaEditor` (`schema.py`, 459 строк) | да | Нетривиален и неизбежен: DDL MongoDB (индексы, коллекции, миграция данных при alter) принципиально отличается от SQL DDL. |
| `SQLCompiler`+ друзья (`compiler.py`, 1394 строки) | да | Самый большой и неизбежно сложный файл — вся трансляция ORM-запроса в aggregation pipeline. |
| `MongoQuery`/`query.py` (436 строк) | да (или эквивалент) | Неизбежен: без него `SQLCompiler` не может собрать финальный pipeline. |

Вывод: **DatabaseClient, DatabaseValidation, DatabaseIntrospection** — тривиальны и почти
"обязательная формальность" (Django ожидает атрибуты класса, но реализация может быть на
несколько строк или заглушками). **DatabaseFeatures** тривиален по механике (это просто
атрибуты класса), но становится большим документом по объёму, если бэкенд неполный — то есть
"минимальный" размер кода тут заменяется "минимальным по усилиям, но длинным по перечислению"
файлом. **DatabaseWrapper, DatabaseOperations, SchemaEditor и компилятор/query-слой** —
неизбежная сложность: именно они кодируют реальную семантику хранилища (соединение, DDL,
трансляция запроса), и здесь их нельзя сократить без потери функциональности.

### 7. Асинхронность

Собственного асинхронного кода в бэкенде **нет**. Поиск по всему пакету (`grep -rn async`)
находит только: (1) импорт и применение стандартного Django-декоратора `@async_unsafe` из
`django.utils.asyncio` на нескольких синхронных методах `DatabaseWrapper` — `get_new_connection`,
`close`, `cursor`, `start_transaction_mongo`, `commit_mongo`, `rollback_mongo`
(`django_mongodb_backend/base.py:12`, `295`, `322`, `345`, `354`, `362`, `370`); (2) упоминания
в `features.py` про тест `async.test_async_queryset.AsyncQuerySetTest.test_raw`, который просто
помечен как ожидающий `NotSupportedError` (raw SQL не поддерживается) — то есть даже
Mongo-специфичной логики под async нет, это тот же самый "raw не поддерживается", что и для
sync-кода. (`django_mongodb_backend/features.py:442-443`, `671`)

Иначе говоря, бэкенд **полностью синхронный** и работает с асинхронным ORM Django ровно так же,
как и любой другой синхронный бэкенд: Django оборачивает вызовы синхронного `DatabaseWrapper` в
`sync_to_async` на уровне `QuerySet`/менеджеров (`aget`, `acreate`, `.filter(...).all()` через
`aiterator()` и т.п.), а `@async_unsafe` — это защитный декоратор Django (не специфичный для
Mongo), который бросает `SynchronousOnlyOperation`, если синхронный метод соединения вызван
напрямую из event loop без `sync_to_async`. Ни `aselect`, ни собственных async-курсоров, ни
асинхронного pymongo-клиента (`AsyncMongoClient`) в коде не обнаружено — проект использует
синхронный `pymongo.mongo_client.MongoClient`.
(`django_mongodb_backend/base.py:14-17`)

### 8. Кеширование

Собственного слоя кеширования запросов или произвольных данных в бэкенде нет. То, что есть —
три конкретные вещи:

1. **Пул соединений MongoClient** — `DatabaseWrapper._connection_pools = {}` — атрибут класса
   (общий на все инстансы), в который `get_new_connection()` кладёт один `MongoClient` на
   `alias` через `setdefault()` (защита от гонки потоков), а `close_pool()` явно удаляет запись
   и закрывает клиента. Обычный `close()` — no-op, так как сам `MongoClient` уже является пулом
   соединений и не должен закрываться на каждый Django `connection.close()`.
   (`django_mongodb_backend/base.py:113`, `295-343`)
2. **Кеширование метаданных сервера через `cached_property`** — `mongodb_version`,
   `is_mongodb_8_0`, `is_mongodb_8_3`, `supports_search`, `_supports_transactions`,
   `supports_queryable_encryption` в `DatabaseFeatures` — каждое значение вычисляется через
   сетевой запрос к серверу (`server_info()`, `hello`, `list_search_indexes()`, `buildInfo`) один
   раз за жизнь объекта `connection.features` и переиспользуется — это единственная форма
   "кеша метаданных схемы/интроспекции" в проекте.
   (`django_mongodb_backend/features.py:757-816`)
3. **Явный отказ от Django cache framework (DB-backed cache)** — раньше поддержка была: в
   релизе 5.1.0 beta 2 "Added support for database caching", но уже в 5.1.0 beta 4 её
   **убрали как backward-incompatible изменение**: "the MongoDB security team considers the
   cache backend's `pickle` encoding of cached values a vulnerability. If an attacker
   compromises the database, they could run arbitrary commands on the application server."
   (`docs/releases/5.1.x.rst:10-13`, `47`). Документация прямо фиксирует это как
   "Known issue": раздел `Caching` в `docs/topics/known-issues.rst` — "Database caching...
   is not supported." (`docs/topics/known-issues.rst:91-94`). В `features.py` это же выражено
   тестово: `django_test_skips["Database caching not implemented."]` покрывает
   `cache.tests.CreateCacheTableForDBCacheTests`, `cache.tests.DBCacheTests`,
   `cache.tests.DBCacheWithTimeZoneTests`. (`django_mongodb_backend/features.py:370-374`)

Никакого собственного query-result кеша (типа "кеш результатов агрегации" или "кеш плана
запроса") в коде не найдено — `explain_query_prefix`/`explain_options` (`operations.py:39-40`,
`298-309`) касаются только `db.command('explain', ...)`, а не кеша.

## Выдержки из документации

> "Django MongoDB Backend uses the Django test suite, located in `django-repo/tests`, as well as
> additional tests of its own, located in the `tests` directory of the Django MongoDB Backend
> repository."
[docs/internals/contributing/unit-tests.rst:5-7](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/internals/contributing/unit-tests.rst#L5-L7)

> "Don't try to invoke `runtests.py` without specifying any test apps (directories) as running
> all the tests at once will take hours."
[docs/internals/contributing/unit-tests.rst:81-84](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/internals/contributing/unit-tests.rst#L81-L84)

> "get and install a copy of MongoDB's Django fork. This fork has some test suite adaptions for
> Django MongoDB Backend. There is a branch for each feature release of Django."
[docs/internals/contributing/unit-tests.rst:36-38](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/internals/contributing/unit-tests.rst#L36-L38)

> "Backward-incompatible: Removed support for database caching as the MongoDB security team
> considers the cache backend's `pickle` encoding of cached values a vulnerability. If an
> attacker compromises the database, they could run arbitrary commands on the application
> server."
[docs/releases/5.1.x.rst:10-13](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/releases/5.1.x.rst#L10-L13)

> "Due to the lack of ability to introspect MongoDB collection schema, `inspectdb` and
> `migrate --fake-initial` aren't supported."
[docs/topics/known-issues.rst:88-89](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/topics/known-issues.rst#L88-L89)

> "Django's transaction management APIs are not supported. Instead, this package provides its
> own transaction APIs."
[docs/topics/known-issues.rst:81-83](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/topics/known-issues.rst#L81-L83)

> "Like any database, MongoDB has some particularities. Also keep in mind that because MongoDB
> is a NoSQL database, it's impossible to implement SQL-specific functionality."
[docs/topics/known-issues.rst:9-11](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/topics/known-issues.rst#L9-L11)

## Ссылки на исходный код

Формат: `https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/<path>#L<start>-L<end>`

**1. Инфраструктура**
- pyproject.toml (packaging, ruff, mypy strict): [pyproject.toml#L1-L140](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/pyproject.toml#L1-L140)
- requirements.txt: [requirements.txt#L1-L2](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/requirements.txt#L1-L2)
- .pre-commit-config.yaml: [.pre-commit-config.yaml#L1-L79](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.pre-commit-config.yaml#L1-L79)
- CONTRIBUTING.md: [CONTRIBUTING.md#L1-L16](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/CONTRIBUTING.md#L1-L16)
- docs/internals/contributing/unit-tests.rst: [docs/internals/contributing/unit-tests.rst#L1-L90](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/internals/contributing/unit-tests.rst#L1-L90)
- docs/internals/contributing/coding-style.rst: [docs/internals/contributing/coding-style.rst#L1-L36](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/internals/contributing/coding-style.rst#L1-L36)
- .github/workflows/test-python.yml: [.github/workflows/test-python.yml#L1-L59](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/test-python.yml#L1-L59)
- .github/workflows/linters.yml: [.github/workflows/linters.yml#L1-L79](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/linters.yml#L1-L79)
- .evergreen/config.yml (build variants matrix): [.evergreen/config.yml#L170-L260](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.evergreen/config.yml#L170-L260)
- .evergreen/run-tests.sh: [.evergreen/run-tests.sh#L1-L33](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.evergreen/run-tests.sh#L1-L33)

**2. Структура ORM-бэкенда**
- base.py (DatabaseWrapper full): [django_mongodb_backend/base.py#L1-L463](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/base.py#L1-L463)
- operations.py: [django_mongodb_backend/operations.py#L1-L381](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/operations.py#L1-L381)
- schema.py: [django_mongodb_backend/schema.py#L1-L459](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/schema.py#L1-L459)
- compiler.py (class map): [django_mongodb_backend/compiler.py#L1-L130](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/compiler.py#L1-L130)
- query.py (MongoQuery, register_nodes): [django_mongodb_backend/query.py#L1-L436](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/query.py#L1-L436)
- query_utils.py: [django_mongodb_backend/query_utils.py#L1-L80](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/query_utils.py#L1-L80)
- creation.py: [django_mongodb_backend/creation.py#L1-L92](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/creation.py#L1-L92)
- introspection.py: [django_mongodb_backend/introspection.py#L1-L69](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/introspection.py#L1-L69)
- client.py: [django_mongodb_backend/client.py#L1-L51](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/client.py#L1-L51)
- validation.py: [django_mongodb_backend/validation.py#L1-L21](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/validation.py#L1-L21)
- transaction.py: [django_mongodb_backend/transaction.py#L1-L63](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/transaction.py#L1-L63)
- routers.py: [django_mongodb_backend/routers.py#L1-L18](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/routers.py#L1-L18)
- models.py (EmbeddedModel): [django_mongodb_backend/models.py#L1-L77](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/models.py#L1-L77)
- managers.py: [django_mongodb_backend/managers.py#L1-L38](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/managers.py#L1-L38)
- utils.py: [django_mongodb_backend/utils.py#L1-L169](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/utils.py#L1-L169)
- __init__.py (register_* calls): [django_mongodb_backend/__init__.py#L1-L28](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/__init__.py#L1-L28)
- lookups.py (as_mql pattern for Lookup): [django_mongodb_backend/lookups.py#L1-L40](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/lookups.py#L1-L40)
- indexes.py (search/vector indexes): [django_mongodb_backend/indexes.py#L1-L40](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/indexes.py#L1-L40)

**3. Частичная функциональность**
- features.py (full, all three dicts + capability flags): [django_mongodb_backend/features.py#L1-L817](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/features.py#L1-L817)
- creation.py (mark_expected_failures_and_skips): [django_mongodb_backend/creation.py#L70-L92](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/creation.py#L70-L92)
- docs/topics/known-issues.rst: [docs/topics/known-issues.rst#L1-L95](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/topics/known-issues.rst#L1-L95)

**4-5. Тест-кейсы и общие/специфичные тесты**
- .github/workflows/runtests.py (test_apps list + loop): [.github/workflows/runtests.py#L1-L191](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/runtests.py#L1-L191)
- .github/workflows/django_settings.py: [.github/workflows/django_settings.py#L1-L37](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/django_settings.py#L1-L37)
- .github/workflows/mongodb_settings.py: [.github/workflows/mongodb_settings.py#L1-L5](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/mongodb_settings.py#L1-L5)
- .github/workflows/encrypted_settings.py / encrypted_aws_settings.py: [.github/workflows/encrypted_settings.py#L1-L41](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/.github/workflows/encrypted_settings.py#L1-L41)
- django_mongodb_backend/test.py (MongoTestCaseMixin): [django_mongodb_backend/test.py#L1-L61](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/test.py#L1-L61)
- tests/ directory layout (backend-specific, `_`-suffixed dirs): [tests/](https://github.com/mongodb/django-mongodb-backend/tree/d7b8fbac220421a227731be3de8b11a72e70cb88/tests)

**6. Минимальная реализация**
- base.py, features.py, operations.py, schema.py, compiler.py, query.py, client.py, creation.py,
  introspection.py, validation.py — см. ссылки в разделе 2 выше (размеры файлов подтверждены
  `wc -l` на момент исследования).

**7. Асинхронность**
- base.py (@async_unsafe usages): [django_mongodb_backend/base.py#L295-L376](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/base.py#L295-L376)
- features.py (async test skip): [django_mongodb_backend/features.py#L438-L444](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/features.py#L438-L444)

**8. Кеширование**
- base.py (connection pool cache): [django_mongodb_backend/base.py#L113](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/base.py#L113), [django_mongodb_backend/base.py#L295-L343](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/base.py#L295-L343)
- features.py (cached_property version/capability flags): [django_mongodb_backend/features.py#L757-L816](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/features.py#L757-L816)
- features.py (cache skip list): [django_mongodb_backend/features.py#L370-L374](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/django_mongodb_backend/features.py#L370-L374)
- docs/releases/5.1.x.rst (DB cache removed for security reasons): [docs/releases/5.1.x.rst#L1-L50](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/releases/5.1.x.rst#L1-L50)
- docs/topics/known-issues.rst (Caching section): [docs/topics/known-issues.rst#L91-L95](https://github.com/mongodb/django-mongodb-backend/blob/d7b8fbac220421a227731be3de8b11a72e70cb88/docs/topics/known-issues.rst#L91-L95)
