# django-async-backend — исследование асинхронного ORM-бэкенда Django

## Суть

`django-async-backend` (автор — Arfey, GitHub: `Arfey/django-async-backend`) — это
production-ready замена синхронного PostgreSQL-бэкенда Django на бэкенд с «настоящей»
асинхронностью: запросы идут через нативный асинхронный драйвер `psycopg` 3
(`AsyncConnection`, асинхронные курсоры, опциональный connection pooling), без
`sync_to_async`/threadpool-эмуляции, которую использует ORM Django «из коробки» для
методов `aget`/`acreate`/… Проект одновременно служит upstreaming-экспериментом: большая
часть ORM-слоя (`db/models/{base,query,deletion}.py`, `db/models/sql/{compiler,query,subqueries}.py`)
не пишется руками, а генерируется кодмодом (`codemon/`) из исходников самого Django,
версия за версией, чтобы облегчить возможное слияние подхода в апстрим. Для нашего проекта
он интересен не как источник кода (мы не делаем async ORM), а как источник архитектурных
уроков: где в бэкенде живёт I/O, что должно быть асинхронно-совместимым с самого начала,
как обеспечить совместимость sync/async без переписывания, и как устроено кеширование
соединений в конкурентной среде.

## Ключевые принципы

### 1. Инфраструктура

- Сборка: **Poetry** (`pyproject.toml`), пакет `django-async-backend`, зависимости —
  `django>=6.1`, `psycopg^3` (опциональные `extras`: `binary`, `pool`).
  См. `pyproject.toml:1-49`.
- Версионирование жёстко привязано к минорной версии Django (`6.1.5` ↔ Django `6.1.0`),
  потому что большая часть кода генерируется из исходников конкретной версии Django
  (`README.md:26-38`, `pyproject.toml:1-4`).
- Тестирование: task-runner **lets** (`lets.yaml`), а не make/tox.
  - `lets test` — юнит/интеграционные тесты (`tests/`) на реальном PostgreSQL,
    автоматически поднимаемом через `docker compose up postgres -d`
    (`lets.yaml:18-26,74-96`).
  - `lets test_django` — прогон **собственного тестового набора Django** (клонируется в
    Docker-образе) против этого бэкенда, целиком в Docker
    (`lets.yaml:97-101`, `tests_django/Dockerfile:1-34`, `tests_django/entrypoint.sh`).
  - `lets coverage`, `lets lint`, `lets docs`, `lets docs_serve`, `lets generate` (кодоген),
    `lets test_app` (демо-приложение) — все команды в одном `lets.yaml:1-108`.
- CI (`.github/workflows/test.yml`): 4 параллельные джобы —
  1. `lint` — `pre-commit run --all-files`;
  2. `generated` — перегенерирует ORM (`lets generate`) и фейлится, если diff не пуст,
     т.е. гарантирует, что сгенерированные файлы не редактировались руками
     (`.github/workflows/test.yml:23-75`);
  3. `docs` — сборка Sphinx-документации;
  4. `test` — реальный PostgreSQL 15 как `services:` в GitHub Actions, затем
     `cd tests && python manage.py test` (`.github/workflows/test.yml:113-169`).
- Локальное окружение: `docker-compose.yml` поднимает только один сервис — `postgres:15`
  с health-check-ом (`docker-compose.yml:1-16`). Отдельный `tests_django/docker-compose.yaml`
  поднимает `postgres` + образ `test_django_integration`, который клонирует Django и
  запускает его тестраннер (`tests_django/docker-compose.yaml:1-21`).
- Линтеры/типизация: **pre-commit** (`.pre-commit-config.yaml`) — `darker` (черновой
  black+isort только на diff), `flake8` (+ `flake8-debugger`, `flake8-print`, и т.д.),
  `bandit` (security), стандартные hooks (`trailing-whitespace`, `end-of-file-fixer`,
  `detect-private-key`); специальные исключения для сгенерированных файлов
  (`.pre-commit-config.yaml:1-47`). `mypy` включён в конфиг (`pyproject.toml:127-139`,
  `strict_optional`, `disallow_untyped_defs`), но сам pre-commit-hook для mypy закомментирован
  (`.pre-commit-config.yaml:5-8`). `.sourcery.yaml` отключает только sequence-диаграммы в
  GitHub-комментариях (`.sourcery.yaml:1-2`) — Sourcery используется, но не настраивается
  глубоко.

### 2. Структура ORM-бэкенда

Дерево `django_async_backend/` (полная карта, `find`, 21 файл):

- `db/backends/base/base.py` (784 строки, **написан руками**) — `BaseAsyncDatabaseWrapper`:
  асинхронный аналог `django.db.backends.base.base.BaseDatabaseWrapper`. Все методы, которые
  в оригинале синхронны и трогают сеть/диск (`connect`, `ensure_connection`, `commit`,
  `rollback`, `close`, `savepoint*`, `set_autocommit`, `cursor`), стали `async def`. Хранит то
  же состояние, что и sync-версия (autocommit, atomic-стек, savepoints, `run_on_commit`), плюс
  новое поле `_task` — asyncio-задача, которой принадлежит соединение (см. раздел 7).
- `db/backends/postgresql/async_base.py` (433 строки, руками) — `AsyncDatabaseWrapper(BaseAsyncDatabaseWrapper)`
  и `AsyncDatabaseOperations`: реальная интеграция с `psycopg` (пул `AsyncConnectionPool`,
  `Database.AsyncConnection.connect`, курсоры `AsyncCursor`/`AsyncServerSideCursor`/
  `AsyncServerBindingCursor`).
- `db/backends/postgresql/base.py` (37 строк, руками) — **точка входа движка** для
  `DATABASES["ENGINE"]`: подкласс синхронного `django.db.backends.postgresql.base.DatabaseWrapper`,
  переопределяет только `get_connection_params()`, чтобы предупредить о пуле+WSGI; именно
  наличие атрибута `AsyncDatabaseWrapper` на этом модуле включает асинхронный путь
  (`db/utils.py:94-101` проверяет `hasattr(backend, "AsyncDatabaseWrapper")`).
- `db/backends/utils.py` (147 строк, руками) — `AsyncCursorWrapper`/`AsyncCursorDebugWrapper`:
  асинхронный аналог `django.db.backends.utils.CursorWrapper`, тонкий проксирующий враппер
  вокруг курсора psycopg (`__getattr__` передаёт всё, кроме `execute`/`executemany`,
  которые нужно явно оборачивать `execute_wrappers`).
- `db/utils.py` (116 строк, руками) — `AsyncConnectionHandler(BaseAsyncConnectionHandler)`:
  аналог `django.db.utils.ConnectionHandler`, но `create_connection()` требует активный
  event loop (`asyncio.current_task()`), иначе `RuntimeError` (`db/utils.py:94-113`).
- `db/new_connection.py` (88 строк, руками) — `async_new_connection()` / `async_atomic`-совместимый
  способ дать таске **отдельное** соединение (см. раздел 7).
- `db/transaction.py` (238 строк, руками) — `AsyncAtomic`/`async_atomic()`, порт
  `django.db.transaction.Atomic` на `async with`/`AsyncContextDecorator`.
- `db/models/manager.py` (7 строк) — `AsyncManager(BaseManager.from_queryset(QuerySet))`.
- `db/models/patch.py` (30 строк, руками) — runtime monkey-patch: копирует атрибуты
  `AsyncModelMixin` прямо в `django.db.models.base.Model`, чтобы auto-created модели (m2m
  «through»-модели) и модели без явного микстина тоже получили `async_save`/`async_delete`
  (см. раздел 3).
- `db/models/base.py` (604 строки, **сгенерирован**) — `AsyncModelMixin`: `async_save`,
  `async_delete`, `_async_save_base`, `_async_save_parents`, `_async_save_table`,
  `_async_do_update`, `_async_do_insert`, `_async_prepare_related_fields_for_save`.
- `db/models/deletion.py` (634 строки, **сгенерирован**) — асинхронный `Collector` (каскадное
  удаление, `on_delete` резолвится в асинхронные `CASCADE`/`PROTECT`/…).
- `db/models/query.py` (2708 строк, **сгенерирован**) — `QuerySet` c `a`-методами
  (`acreate`, `aget`, `acount`, …), `ModelIterable`/`ValuesIterable`/… с `async def __aiter__`.
- `db/models/sql/{compiler,query,subqueries}.py` (2273 + 2700 + 149 строк, **сгенерированы**) —
  `SQLCompiler.execute_sql`/`results_iter` как `async def` (`sql/compiler.py:1601-1710`,
  `1934`, `2124`).
- `utils/await_maybe.py` (17 строк) — `await_maybe(value)`: если значение awaitable — ждать,
  иначе вернуть как есть; используется, чтобы `on_commit`-коллбэки могли быть и sync, и async
  (см. раздел 3).
- `utils/connection.py` (11 строк) — `BaseAsyncConnectionHandler.close_all()` через
  `asyncio.gather`.
- `utils/contenttypes.py` (37 строк) — `aget_for_model()`, асинхронный аналог
  `ContentType.objects.get_for_model()` (contenttypes синхронны, а `GenericForeignKey`
  трогает их неявно).
- `test.py` (188 строк) — `AsyncioTestCase`/`AsyncioTransactionTestCase` на базе
  `unittest.IsolatedAsyncioTestCase`, свой `override_settings`/`modify_settings`.
- `apps.py` (21 строка) — `AppConfig.ready()`: вызывает `_patch_model()` и подключает
  `close_old_async_connections` к `request_started`/`request_finished`.

**Сравнение с обычным sync-бэкендом.** Форма 1:1 повторяет структуру `django.db.backends.*`
(`base/base.py` → `DatabaseWrapper`, `operations`/`features`/`schema` — не тронуты, используются
из sync-родителя через наследование) и `django.db.models.*` (`base.py`, `query.py`,
`deletion.py`, `sql/{compiler,query,subqueries}.py`). Разница — это ровно то, что физически
требует await: соединение, курсор, компилятор SQL и модельные методы, трогающие БД (`save`,
`delete`). `features.py`, `schema.py`, DDL-операции **не переопределяются вообще** — миграции,
`schema editor`, admin остаются полностью синхронными и наследуются от
`django.db.backends.postgresql.base.DatabaseWrapper` (см. `db/backends/postgresql/async_base.py:60-72`,
где `features_class = DatabaseWrapper.features_class`).

### 3. Частичная функциональность

Это осознанно **не полный порт ORM**, а точечный набор async-путей, покрывающих самые
частые операции, с явной таблицей поддержки в `README.md:144-229` / `docs/source/orm.md:154-236`:

- Полностью поддержаны: `aget/acreate/acount/anone/abulk_create/abulk_update/aget_or_create/
  aupdate_or_create/aearliest/alatest/afirst/alast/ain_bulk/adelete/aupdate/aexists/acontains/
  aexplain`, `filter/exclude/complex_filter/union/intersection/difference/select_related/
  select_for_update/annotate/order_by/distinct/extra/reverse/using/values/values_list/dates/
  datetimes/alias`, `__aiter__/__repr__/__and__/__or__/__xor__/__getitem__`.
- Явно **не поддержаны** и не планируются: `araw` (RawQuerySet целиком не поддержан),
  `prefetch_related`, `aiterator`, `Model.arefresh_from_db`, related-менеджеры
  (`instance.<related>.all()` остаётся синхронным ORM).
- `defer`/`only` помечены ⚠️ «not safe for async, will not be implemented — use
  values/values_list» — сознательный отказ, а не недосмотр.
- **Только PostgreSQL** через psycopg 3 (`docs/source/orm.md:239`); никакого MySQL/SQLite.
- Путь миграции без разрыва sync-кода: `docs/source/setup.md:38-45` формулирует это явно —
  замена `ENGINE` на `django_async_backend.db.backends.postgresql` **безопасна для существующих
  проектов**, потому что sync-`DatabaseWrapper` (`db/backends/postgresql/base.py:22-37`)
  подклассирует стандартный `django.db.backends.postgresql.base.DatabaseWrapper` и падает
  обратно на него для всего синхронного (`Model.objects`, миграции, admin, management commands).
  Второй механизм для *старых* моделей — не `AsyncModelMixin`, а runtime monkey-patch
  (`db/models/patch.py`), который добавляет `async_save`/`async_delete` прямо в
  `django.db.models.base.Model`, так что даже auto-created m2m-through-модели получают
  асинхронные методы без ручной правки.
  Третий механизм — Django уже даёт `asave()`/`adelete()`/`aget()` как `sync_to_async`-обёртки;
  этот бэкенд **не переопределяет** их, а добавляет отдельные имена (`async_save`,
  `async_objects`), чтобы существующий код на `asave()` продолжал работать неизменным, и
  явно предупреждает не смешивать два API в одной транзакции (`docs/source/orm.md:44-57,124-148`).
- `TODO.md` — короткий чеклист незакрытых задач (async signals, code coverage, тест
  «падает при неподдерживаемом методе», приватность хелперов, полный прогон тестов Django).
- `UPSTREAMING.md` — явный список проблем, которые нужно решить **до** апстрима в сам Django:
  гонка соединений в `gather()`-детях, защита `pool.getconn()` от отмены вызывающей стороны,
  `GenericForeignKey` в `acreate` не резолвится асинхронно, `Signal.asend()` гоняет sync-ресиверы
  через `sync_to_async` на отдельном соединении вне асинхронной транзакции, проблема
  multi-table inheritance в `Collector.collect()` (см. раздел 7).

### 4. Тест-кейсы: где и как описаны

Тестов-в-виде-докстрок/Gherkin нет — это Python-репозиторий с обычными `unittest`-классами,
без BDD-слоя. Три разных «тестовых» дерева выполняют разные роли:

- **`tests/`** — собственный тест-сьют проекта: юнит- и интеграционные тесты асинхронного
  бэкенда и ORM-слоя, зеркалирующие структуру `django_async_backend/`
  (`tests/db/backends/base/test_base.py`, `tests/db/models/base/test_async_save.py`,
  `tests/db/models/query/test_a*.py` — по одному файлу на каждый `a`-метод, `tests/db/test_transaction.py`,
  `tests/db/test_new_connection.py`, `tests/db/test_asgi_request_signals.py` и т.д.). Запускается
  через `tests/manage.py test` со своим `tests/settings.py` (реальный PostgreSQL, два алиаса
  `default`/`other`) — своё Django-приложение `tests/test_app/` с моделями и миграциями. Тесты
  пишутся на **`unittest`** через собственные базовые классы `AsyncioTestCase`/
  `AsyncioTransactionTestCase` (`django_async_backend/test.py`) — **не pytest-asyncio**, а
  `unittest.IsolatedAsyncioTestCase` с автоматическими `async_atomic()`-обёртками setUp/tearDown
  (см. пример `tests/db/models/query/test_acreate.py:1-48`).
- **`tests_django/`** — не тесты этого проекта, а инфраструктура для запуска **оригинального
  тест-сьюта Django** (клонированного `git clone https://github.com/django/django.git` внутри
  Docker-образа, `tests_django/Dockerfile:1-34`) с настройками `test_postgres.py`, где
  `DATABASES["ENGINE"]` указывает на `django_async_backend.db.backends.postgresql`. Задача —
  прогнать десятки модулей стандартного Django test suite (`admin_*`, `aggregation`, `async`,
  `backends`, `migrations`, `queries`, `transactions`, …, список в `tests_django/entrypoint.sh:16-224`)
  **синхронно**, чтобы подтвердить полную обратную совместимость sync-пути с исходным
  `django.db.backends.postgresql`. Через `lets test_django` (`lets.yaml:97-101`).
- **`test_example/`** — не тест-сьют вообще, а демонстрационное Django-приложение (`books/`
  модель, ASGI/WSGI входные точки, `views.py`) для ручной проверки — запускается через uvicorn
  (`lets.yaml:28-30`, `test_example/README.md:1-3`).

### 5. Общие и специфичные тест-кейсы

- **Общие с Django** (по сути один и тот же тест-сьют, что и у Django, просто переставлен на
  другой backend): всё в `tests_django/` — это оригинальный Django test suite без изменений
  в тестовом коде, кроме кастомного `test_postgres.py` (settings) и списка исключённых модулей
  (`user_commands`, `template_tests`, `admin_scripts`, `file_uploads`, `gis_tests`,
  `test_runner_apps`, `import_error_package` — исключены по комментарию в
  `tests_django/entrypoint.sh:15`). Он подтверждает, что бэкенд не ломает ничего синхронного.
- **Специфичные для этого проекта**: всё в `tests/` — написаны с нуля именно для проверки
  async-функциональности (`test_aX.py` на каждый `a`-метод QuerySet, `test_async_save.py`,
  `test_async_delete.py`, `test_new_connection.py`, `test_transaction.py`,
  `test_close_old_async_connections.py`, `test_asgi_request_signals.py`); в Django таких тестов
  либо не существует (своих async-cursor/pool-тестов), либо они бы работали через
  `sync_to_async`, а не через реальное асинхронное соединение.
- `test_app/models.py` + `test_app/migrations/*` — тестовые модели (`TestModel`, `SaveModel`,
  `GenericFkModel`, `TotalOrderingModel` и др.), общие для внутренних тестов, не пересекаются
  с моделями Django-сьюта.

### 6. Минимальная реализация асинхронного бэкенда

Судя по структуре, минимально необходимый набор для «настоящего» async-бэкенда — это не
полностью параллельный `DatabaseWrapper`, а **набор async-версий узких мест I/O**,
надстроенный на существующем sync-бэкенде через наследование:

1. Async `DatabaseWrapper` (или, как здесь, `BaseAsyncDatabaseWrapper` + вендор-специфичный
   `AsyncDatabaseWrapper`), у которого **все** методы, трогающие сокет/диск/локи —
   `connect`, `ensure_connection`, `cursor`, `commit`, `rollback`, `close`, `savepoint*`,
   `set_autocommit`, `is_usable` — становятся `async def`, но **вся** остальная
   инфраструктура (`features`, `ops`, `data_types`, `operators`) наследуется без изменений
   от sync-родителя (`db/backends/postgresql/async_base.py:60-72`).
2. Async-курсор-обёртка (`AsyncCursorWrapper`), тонкий проксирующий слой, который переопределяет
   только `execute`/`executemany`/`__aiter__`/`__aenter__`/`__aexit__`, а всё остальное отдаёт
   через `__getattr__` нативному async-курсору драйвера (`db/backends/utils.py:15-98`).
3. Async connection handler (`AsyncConnectionHandler`), который создаёт соединение **лениво,
   привязанное к текущей asyncio-задаче**, а не к треду (`db/utils.py:80-113`).
4. Async transaction manager (`async_atomic`) — почти буквальный порт `Atomic` на
   `AsyncContextDecorator`/`async with` (`db/transaction.py:34-238`).
5. Слой ORM (`QuerySet`/`Model`/`Collector`/`SQLCompiler`) — тут не нужно изобретать новую
   архитектуру: достаточно **механически** пройтись по существующим sync-методам и добавить
   `async`/`await` в местах, где происходит I/O (это и делает `codemon`, см. ниже).
6. Точка внедрения — новый `ENGINE`, подкласс существующего sync-бэкенда, который просто
   добавляет атрибут `AsyncDatabaseWrapper` (детектируется по `hasattr`,
   `db/utils.py:98-101`) — то есть async-слой **опционален** и не меняет поведения по
   умолчанию.

Иными словами: async-бэкенд — это не «переписать всё», а «выделить I/O-границу (соединение,
курсор, транзакция) в отдельный набор awaitable-методов, и продублировать модельные методы,
которые эту границу пересекают, с `await` на нужных вызовах». Всё, что I/O не касается
(SQL-генерация, features/quirks, schema/DDL), остаётся общим с sync-кодом через наследование.

### 7. Асинхронность: главное отличие и что закладывать заранее

**Фундаментальное отличие sync/async-бэкенда.** Синхронный бэкенд Django — это
`threading.local`-подобная модель: `DatabaseWrapper` привязан к треду
(`validate_thread_sharing`, `_thread_ident = _thread.get_ident()` — этот код унаследован и
здесь, `db/backends/base/base.py:104-107,629-646`), а асинхронные `a`-методы (`aget`,
`acreate`) в стандартном Django — это `sync_to_async(self.get)()`: корутина, которая уходит в
threadpool executor, там **синхронно** блокирует один из тредов на сокет-операцию с
обычным (sync) соединением, а событийный цикл продолжает работать с другими корутинами.
Это и объясняется прямо в README: «Django's `a`-prefixed ORM methods … are thin
`sync_to_async` wrappers: the query still runs on a threadpool, on a synchronous connection»
(`README.md:11-16`). У этого подхода два следствия: (а) блокировка треда в пуле — реальный
блокирующий вызов «спрятан» под ширму корутины, конкурентность имитируется потоками, а не
событийным циклом; (б) `sync_to_async`-вызов открывает **своё** синхронное соединение,
отдельное от соединения, которое использует остальной async-код (`docs/source/orm.md:124-131`
danger-блок).

`django-async-backend` меняет это по сути: `BaseAsyncDatabaseWrapper` и весь стек над ним
не оборачивает синхронный код, а **сам** является `async def` до самого низа — до вызова
`psycopg.AsyncConnection`/`AsyncCursor`, которые используют настоящий неблокирующий сокет-I/O
через сопрограммы psycopg (`db/backends/postgresql/async_base.py:204-241,307-341`). Никакого
треда не занимается; ожидание идёт на уровне event loop.

Ключевое архитектурное решение, которое проект делает **вместо** «честной многопоточной
конкурентности»: **одна async-задача (asyncio.Task) владеет одним соединением на алиас**,
и это владение проверяется явно (`validate_task_sharing()`,
`db/backends/base/base.py:648-674`, поле `_task`). Причина в самой природе БД-соединения:
транзакция — это последовательный, стейтфул объект на стороне сервера, команды обрабатываются
строго в порядке поступления; если несколько тасков одновременно шлют команды в одно
соединение (как бывает с `asyncio.gather()`, чьи дети — новые таски, наследующие один и тот же
объект соединения через copy-on-write contextvars), транзакция ломается непредсказуемо. Отсюда
жёсткое правило — «Async does not mean parallel» — вынесенное в `AGENTS.md:9-18`, `README.md:131-142`
и отдельную страницу `docs/source/concurrency.md:1-73`: `asyncio.gather()`/`create_task()`/
`TaskGroup` на нескольких ORM-вызовах **вызывают `RuntimeError`**, а не тихо портят данные —
это осознанный guard, а не баг. Параллелизм достигается только явным `async_new_connection()`
(`db/new_connection.py:39-88`), которое даёт вызову **отдельное, настоящее** соединение — то
есть параллелизм = явно оплаченный новый connection, а не бесплатный побочный эффект async/await.

**Что нужно закладывать в новый бэкенд заранее (главный вывод для нашего проекта).**
Хотя наш markdown-бэкенд синхронный и его read-mostly нагрузка не требует async прямо сейчас,
из устройства `django-async-backend` видно, что дало бы возможность добавить асинхронность
*без переписывания*, если она вообще понадобится:

1. **I/O-граница должна быть узкой и явной.** В этом проекте всё I/O (открыть соединение,
   получить курсор, выполнить SQL, закоммитить/откатить) сведено к нескольким методам на
   `DatabaseWrapper`/`CursorWrapper` (`connect`, `cursor`, `commit`, `rollback`, `close`,
   `execute`) — всё остальное (SQL-компиляция, ORM-логика) синхронно и общее. Для нас это
   значит: операции с git (clone/pull/commit/read blob) и с файловой системой должны быть
   спрятаны за узким интерфейсом (что-то как «репозиторий»/«файловый провайдер»), а не
   разбросаны внутри модельного/ORM-кода — тогда потом можно подменить реализацию на async без
   изменения вызывающего кода.
2. **Не смешивать sync- и async-путь к одному и тому же состоянию.** Ключевой danger-блок
   проекта — никогда не оборачивать sync ORM в `sync_to_async` внутри async-транзакции: это
   даёт другое соединение и другую транзакцию, потому сгенерированный код может не увидеть
   незакоммиченные изменения (`docs/source/orm.md:124-131,160-166`). Аналог для нас: если
   когда-нибудь появится async-путь чтения markdown/git, кеш и «текущая транзакция чтения»
   должны быть одной и той же сущностью для sync и async фасадов, а не два параллельных кеша.
3. **Владение ресурсом (соединение/хендл) должно быть привязано к единице конкурентности
   (task/thread), и это нужно проверять явно, а не полагаться на удачу.** `validate_thread_sharing`
   (для sync-модели) и `validate_task_sharing` (для async) — прямые аналоги: оба хранят
   идентификатор владельца и кидают исключение при доступе не из «того» контекста
   (`db/backends/base/base.py:610-674`). Если git/файловый провайдер у нас держит какое-то
   мутируемое состояние (открытый файл, объект репозитория `pygit2`/`GitPython`, blob-кеш),
   стоит сразу продумать, на что оно привязано — thread-local сейчас, но дизайн должен
   допускать переход на contextvar/task-based владение позже без смены публичного API.
4. **Контекстные менеджеры и `with`/`async with` — взаимозаменяемы по форме.** `AsyncAtomic`
   почти буквально копирует форму `Atomic`, только `__enter__`/`__exit__` → `__aenter__`/
   `__aexit__` (`db/transaction.py:34-238`). Если наши транзакционные обёртки (например,
   «атомарная запись файла + git commit») с самого начала оформлены как контекстные менеджеры
   с чёткой единственной точкой входа/выхода, а не как императивные вызовы в разных местах,
   их проще будет продублировать в async-форме позже.
5. **Кодогенерация как стратегия избежать дублирования логики.** Раз бизнес-логика
   ORM-методов (какие проверки, какой порядок операций) идентична в sync и async версиях,
   и меняется только «где вставить `await`», авторы предпочли **генерировать** async-версию
   из sync-источника (`codemon/`, см. раздел 6 и `UPGRADE.md`), а не поддерживать вручную два
   параллельных src-дерева. Для нас прямой урок: если решим добавлять async, не переписывать
   markdown-провайдер вручную в двух версиях — либо держать общую «ядровую» реализацию с
   инъекцией I/O-стратегии (sync/async функция), либо, по примеру этого проекта, автоматизировать
   перегенерацию async-обёртки из sync-кода.
6. **Explicit is better than implicit при работе с общими ресурсами.** Даже там, где технически
   возможно было бы разрешить неявное расшаривание соединения между тасками, проект выбрал
   явный отказ (`RuntimeError`) вместо тихой порчи данных. Для нашего read-mostly бэкенда с
   in-memory кешем это прямая параллель: конкурентный доступ к кешу/индексу markdown-файлов из
   нескольких потоков/тасков должен либо явно поддерживаться (с блокировками), либо явно
   запрещаться исключением — не «работать иногда».

**Конкретные gotchas, зафиксированные в TODO.md/UPSTREAMING.md/AGENTS.md:**

- Гонка при лениво инициализируемом соединении: несколько `gather()`-детей, унаследовавших
  один и тот же `BaseAsyncDatabaseWrapper` через copy-on-write contextvars, могут одновременно
  попасть в `ensure_connection()` и каждый получить своё соединение из пула, «потеряв» гонку
  назначения; решение — `asyncio.Lock()` с double-checked locking (`self._async_connection_lock`,
  `db/backends/base/base.py:109-113,286-301`, ссылка на PR обсуждается в `UPSTREAMING.md:6`).
- `pool.getconn()` нужно защищать от отмены вызывающей стороны (cancellation) — иначе можно
  потерять соединение из пула безвозвратно (`UPSTREAMING.md:7`).
- `acreate` пока не резолвит `GenericForeignKey` асинхронно (`UPSTREAMING.md:8`).
- `Signal.asend()` прогоняет sync-ресиверы `pre_delete`/`post_delete` через `sync_to_async`
  на отдельном (sync) соединении — то есть **вне** окружающей async-транзакции: это ломает
  атомарность каскадного удаления (`UPSTREAMING.md:9`).
- `Collector.collect()` в multi-table inheritance вызывает `only()`, которая «отрезает»
  колонки родителя, из-за чего `getattr(obj, ptr.name)` тянет каждого родителя отдельным
  запросом; авторы расширяют маску `only()`, чтобы уложиться в один запрос
  (`UPSTREAMING.md:10`).
- `override_settings()` в Django принимает только подклассы `SimpleTestCase`, что не
  совместимо с `IsolatedAsyncioTestCase`-наследниками — пришлось сделать свой сабкласс
  (`UPSTREAMING.md:11`, `test.py:145-152`).
- Общее предупреждение из `AGENTS.md:9-18` и `README.md:131-142`: «Async does not mean
  parallel» — самая частая ошибка при использовании библиотеки — ожидание, что `await`
  сам по себе даёт конкурентность на уровне БД-запросов.
- Про WSGI: библиотека **несовместима** с WSGI-режимом (в т.ч. с `runserver`), потому что
  WSGI создаёт новый event loop на каждый реквест, и состояние async-соединения/пула нельзя
  надёжно протащить между циклами (`README.md:40-46`, `docs/source/setup.md:38-45`,
  `docs/source/connections.md:82-89`).

### 8. Кеширование

В проекте нет отдельного «слоя кеширования данных» в духе Django cache framework — речь идёт
о кешировании **соединений** и мета-данных ORM:

- **Кеш соединений на алиас** — `AsyncConnectionHandler` (наследник
  `django.utils.connection.BaseConnectionHandler`) хранит соединения в `self._connections`
  (унаследованное поле, `thread_critical = True`, `db/utils.py:32-40`) — то есть кеш соединений
  **per-thread-critical-context**, что на практике при `contextvars.ContextVar`-реализации
  Django означает: копия при входе в новый asyncio Task (copy-on-write), а не общий на процесс
  словарь. Именно из-за этого copy-on-write и возникает описанная в п.7 гонка при `gather()`:
  дочерние таски получают **тот же объект** соединения, что и родитель, а не новый — поэтому
  и нужна была явная блокировка и `validate_task_sharing`.
- **`async_new_connection()`** явно инвалидирует и подменяет кеш соединений на время блока:
  сохраняет предыдущие объекты, создаёт новые через `async_connections.create_connection()`,
  выполняет код, потом **восстанавливает** старые ссылки и параллельно (`asyncio.gather`)
  закрывает новые (`db/new_connection.py:9-36`). Это осознанный паттерн scoped-override кеша:
  «на время блока — новое значение, снаружи блока — восстановить прежнее», а не просто
  push/pop.
- **Кеш версии БД**: `RAN_DB_VERSION_CHECK` — module-level `set()`, что означает *общий на
  процесс* кеш, не per-task и не per-connection (`db/backends/base/base.py:38,240-242`) — то
  есть здесь кеш осознанно **не** привязан к конкурентной единице, потому что проверка версии
  БД идемпотентна и не зависит от того, какая именно async-задача её выполнила.
- **Кеш соединений психопг-пула**: `_connection_pools = {}` — атрибут класса
  `AsyncDatabaseWrapper`, общий на процесс словарь `alias -> AsyncConnectionPool`
  (`db/backends/postgresql/async_base.py:76,79-123`); используется `setdefault()` вместо
  прямого назначения именно чтобы избежать состояния гонки при параллельной инициализации
  из нескольких тредов/тасков (комментарий `async_base.py:117-121`).
- **Кеш `ContentType`**: `aget_for_model()` явно построен вокруг уже существующего
  synchronous-кеша Django (`types._get_from_cache`/`_add_to_cache`) — читает из него до похода
  в БД, но обновляет тот же процессный кеш, что и sync-путь (`utils/contenttypes.py:20-37`) —
  специально, чтобы не держать два независимых кеша ContentType для sync и async кода.
- **Урок для нашего проекта:** в конкурентной async-среде общий процессный кеш (как
  `RAN_DB_VERSION_CHECK`, `_connection_pools`) допустим только для *действительно
  идемпотентных/иммутабельных* данных; всё, что представляет мутируемое состояние конкретного
  «разговора» с ресурсом (открытое соединение, транзакция, курсор), должно быть привязано к
  единице конкурентности (`_task`) и защищено явной проверкой владения — иначе получим ровно ту
  гонку, из-за которой в этом проекте появился `_async_connection_lock`.

## Выдержки из документации

> «Django's `a`-prefixed ORM methods (`aget`, `acreate`, …) are thin `sync_to_async`
> wrappers: the query still runs on a threadpool, on a synchronous connection.
> **django-async-backend** replaces the database layer itself, so queries are issued on
> a real asyncio connection through psycopg 3, with async transactions, async cursors and
> optional connection pooling — no thread emulation.»
> — [README.md#L10-16](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/README.md#L10-L16)

> «**Run this under ASGI.** … Under WSGI — including the Django development server —
> it behaves inconsistently, because WSGI creates a new event loop for each request and
> the async connection state cannot be managed reliably across them.»
> — [README.md#L40-46](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/README.md#L40-L46)

> «**Async does not mean parallel.** A task gets one connection per database alias, and
> every ORM and cursor call in that task takes turns on it — so awaiting several queries
> in a row does not make them run concurrently. … using it from another task —
> `asyncio.create_task()`, `asyncio.gather()`, `asyncio.TaskGroup` — raises `RuntimeError`.»
> — [README.md#L131-142](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/README.md#L131-L142)

> «**Part of the ORM is generated, not hand-written.** Some ORM modules are produced from
> Django's source by the `codemon` tool and committed to git … Do not hand-edit those
> files — your changes will be lost on the next regeneration.»
> — [AGENTS.md#L20-27](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/AGENTS.md#L20-L27)

> «This is a safe change for existing projects. The backend is fully compatible with
> Django's default `django.db.backends.postgresql`: it subclasses it and falls back to
> that implementation for everything synchronous.»
> — [docs/source/setup.md#L38-45](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/setup.md#L38-L45)

> «**Never mix sync and async ORM calls.** Wrapping `Model.objects` in `sync_to_async`
> lands on a *different* connection and therefore a different transaction — it will not
> see uncommitted rows from a surrounding `async_atomic()` block.»
> — [docs/source/orm.md#L126-131](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/orm.md#L126-L131)

> «The rule is the one SQLAlchemy states for `AsyncSession`: one transaction per task, just
> as `Session` is one per thread. A connection inside a transaction is a stateful, sequential
> object — commands are handled in the exact order they are emitted…»
> — [docs/source/transactions.md#L66-71](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/transactions.md#L66-L71)

> Issues to Resolve Before Upstreaming: «async_atomic tasks restriction», «Lock
> ensure_connection() to prevent gather-child connection race», «Shield pool.getconn() from
> caller cancellation», «Signal.asend() runs sync receivers through sync_to_async, so
> pre_delete/post_delete receivers execute on a separate sync connection outside the async
> transaction».
> — [UPSTREAMING.md#L1-11](https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/UPSTREAMING.md#L1-L11)

## Ссылки на исходный код

### 1. Инфраструктура
- pyproject.toml (Poetry, зависимости, mypy/coverage конфиг) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/pyproject.toml#L1-L154
- .pre-commit-config.yaml — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/.pre-commit-config.yaml#L1-L47
- lets.yaml (task runner: test/lint/generate/docs/coverage) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/lets.yaml#L1-L108
- docker-compose.yml (postgres:15) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docker-compose.yml#L1-L16
- .github/workflows/test.yml (lint/generated/docs/test джобы) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/.github/workflows/test.yml#L1-L169
- .github/workflows/release.yml — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/.github/workflows/release.yml#L1-L27
- .sourcery.yaml — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/.sourcery.yaml#L1-L2

### 2. Структура ORM-бэкенда
- db/backends/base/base.py (`BaseAsyncDatabaseWrapper`, целиком) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/base/base.py#L1-L785
- db/backends/postgresql/async_base.py (`AsyncDatabaseWrapper`, психопг-интеграция) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/postgresql/async_base.py#L1-L433
- db/backends/postgresql/base.py (точка входа ENGINE, sync-подкласс) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/postgresql/base.py#L1-L37
- db/backends/utils.py (`AsyncCursorWrapper`/`AsyncCursorDebugWrapper`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/utils.py#L1-L148
- db/models/manager.py — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/manager.py#L1-L7
- db/models/patch.py (runtime monkey-patch на `Model`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/patch.py#L1-L30
- db/models/base.py (сгенерирован; `AsyncModelMixin`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/base.py#L84-L194
- db/models/query.py (сгенерирован; `QuerySet.__iter__/__len__/__aiter__`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/query.py#L339-L413
- db/models/sql/compiler.py (сгенерирован; `execute_sql`/`results_iter`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/sql/compiler.py#L1601-L1710
- apps.py (`AppConfig.ready()`, патч моделей + сигналы) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/apps.py#L1-L21

### 3. Частичная функциональность
- README.md, таблица поддержки методов — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/README.md#L144-L229
- docs/source/orm.md, та же таблица + Pitfalls + Compatibility — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/orm.md#L124-L239
- docs/source/setup.md, безопасность смены ENGINE — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/setup.md#L38-L45
- TODO.md — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/TODO.md#L1-L13
- UPSTREAMING.md — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/UPSTREAMING.md#L1-L11
- db/models/patch.py — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/models/patch.py#L1-L30

### 4-5. Тест-кейсы
- tests/manage.py, tests/settings.py (свой Django-проект под тесты) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests/settings.py#L1-L26
- tests/db/models/query/test_acreate.py (пример unittest/AsyncioTestCase) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests/db/models/query/test_acreate.py#L1-L48
- tests/db/test_asgi_request_signals.py — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests/db/test_asgi_request_signals.py#L1-L74
- django_async_backend/test.py (`AsyncioTestCase`/`AsyncioTransactionTestCase`/`override_settings`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/test.py#L1-L188
- tests_django/Dockerfile (клонирование и запуск оригинального Django test suite) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests_django/Dockerfile#L1-L34
- tests_django/entrypoint.sh (список запускаемых модулей Django test suite) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests_django/entrypoint.sh#L1-L225
- tests_django/test_postgres.py (settings для прогона Django-сьюта на этом бэкенде) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/tests_django/test_postgres.py#L1-L18
- test_example/README.md (демо-приложение, не тест-сьют) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/test_example/README.md#L1-L3
- docs/source/testing.md — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/testing.md#L1-L79

### 6. Минимальная реализация
- codemon/__main__.py (кодмод: как из sync-исходника Django генерируется async-версия) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/codemon/__main__.py#L1-L1176
- codemon/config/db__models__base.yaml (конфиг трансформации `Model` → `AsyncModelMixin`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/codemon/config/db__models__base.yaml#L1-L493
- docs/source/contribute.md, раздел «Code generation» — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/contribute.md#L217-L279
- codemon/UPGRADE.md — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/codemon/UPGRADE.md#L1-L3

### 7. Асинхронность (главный раздел)
- validate_task_sharing / `_task` (владение соединением одной asyncio-задачей) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/base/base.py#L648-L675
- validate_thread_sharing (sync-аналог, тредовая привязка) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/base/base.py#L610-L646
- ensure_connection() + `_async_connection_lock` (double-checked locking против гонки в gather-детях) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/base/base.py#L104-L113,286-301
- db/new_connection.py (`async_new_connection`, scoped override кеша соединений) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/new_connection.py#L1-L88
- db/transaction.py (`AsyncAtomic`, порт `Atomic` на `async with`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/transaction.py#L1-L238
- docs/source/concurrency.md (async ≠ parallel, `RuntimeError` при fan-out) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/concurrency.md#L1-L73
- docs/source/transactions.md, «Transactions and asyncio tasks» — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/transactions.md#L46-L126
- docs/source/setup.md, ASGI-vs-WSGI ограничение — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/setup.md#L38-L69
- UPSTREAMING.md (все нерешённые проблемы интеграции) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/UPSTREAMING.md#L1-L11
- AGENTS.md, «Async does not mean parallel» — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/AGENTS.md#L7-L18

### 8. Кеширование
- db/utils.py (`AsyncConnectionHandler`, `thread_critical = True`, `create_connection`) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/utils.py#L32-L116
- db/new_connection.py (`_new_connection_scope`, подмена и восстановление кеша соединений) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/new_connection.py#L9-L36
- RAN_DB_VERSION_CHECK (процессный кеш проверки версии БД) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/base/base.py#L38,238-242
- `_connection_pools` (кеш психопг-пулов по алиасу, `setdefault` против гонки) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/db/backends/postgresql/async_base.py#L76-L123
- utils/contenttypes.py (`aget_for_model`, общий кеш ContentType для sync/async) — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/django_async_backend/utils/contenttypes.py#L1-L37
- docs/source/connections.md, «Connection pooling» — https://github.com/Arfey/django-async-backend/blob/f7ce5441451550d041beef2a070b15bcac0c0339/docs/source/connections.md#L74-L93
