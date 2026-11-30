# 11. Тестирование и демо-проект (TST, DEMO)

## Назначение

Как устроен тестовый набор бэкенда и демо-проект.

## Требования

- <a id="tst-001"></a>**TST-001.** `task test` запускает весь гейт: `ruff format --check`,
  `ruff check`, `mypy` в строгом режиме (`strict = true`, плагин django-stubs) по пакету, тестам и
  демо-проекту, затем `pytest -n auto` (pytest-xdist: у каждого процесса своя тестовая БД,
  [TST-003](#tst-003)). `task test -- -k expr` передаёт аргументы в pytest. Перед pytest
  поднимается git-хост [TST-008](#tst-008), и тесты удалённого репозитория в гейте
  обязательны: без docker `task test` падает. `uv run pytest` без хоста пропускает только их.
- <a id="tst-002"></a>**TST-002.** Тесты работают с настоящими git-репозиториями (временные
  bare-репозитории) и настоящим бинарником iwe; git и iwe не подменяются моками.
- <a id="tst-003"></a>**TST-003.** Тестовая БД: `DatabaseCreation` создаёт для алиаса временный
  bare-репозиторий и отдельный каталог клонов, `migrate` применяется к нему; после прогона оба
  удаляются. `TEST["NAME"]` — абсолютный путь или URL — используется как расположение
  репозитория; иное имя (например, `test_<NAME>_gw0` от pytest-xdist) игнорируется, и для
  каждого процесса создаётся свой временный репозиторий.
- <a id="tst-004"></a>**TST-004.** iwe ставится `task iwe:install` в `.tools/` (закреплённая
  версия и sha256, [IWE-005](05-iwe.md#iwe-005)); `task test` и `task run:demo` вызывают
  установку сами.
- <a id="tst-005"></a>**TST-005.** Тесты разделены по смыслу (урок референсов,
  [`orm-backends/_index.md`](../references/orm-backends/_index.md#общие-и-специфичные-тест-кейсы)):
  `tests/orm/` — поведение, общее с другими бэкендами Django (CRUD, lookup'ы, связи, агрегаты,
  транзакции); `tests/backend/` — специфика бэкенда (формат файлов, git, iwe, схемы, миграции);
  `tests/demo/` — демо-проект.
- <a id="tst-006"></a>**TST-006.** Каждый сценарий из `docs/tests/` имеет ссылку на реализующий
  тест (`Тест: путь::имя`).

- <a id="tst-007"></a>**TST-007.** Тест-сьют самого Django прогоняется против бэкенда, как это
  делает django-mongodb-backend ([референс](../references/orm-backends/django-mongodb-backend.md)):
  `task test:django` (`python -m django_suite.run [app ...]`) берёт каталог `tests/` релиза
  Django той же версии, что установлена (скачивается в `.tools/django-tests-<версия>/`), и
  запускает `runtests.py` по одному тестовому приложению с настройками
  `django_suite/settings.py`: алиасы `default` и `other` — markdown-бэкенд, тестовые БД —
  временные bare-репозитории, `--parallel` работает через клонирование репозитория.
  Список приложений — в `django_suite/run.py` (ORM и то, что на нём построено; приложения
  только для других СУБД, GIS, сырого SQL и HTTP не входят). Тесты, которые бэкенд пройти не
  может, перечислены с причиной в `django_markdown_backend/django_tests.py` и подключаются
  через `DatabaseFeatures.django_test_skips` / `django_test_expected_failures`; любое другое
  падение — ошибка бэкенда. Прогон локальный, в GitHub CI его нет; `task check:ci` (полный
  локальный гейт) включает его. Чтобы `assertNumQueries` и
  `CaptureQueriesContext` работали, каждый оператор записывается в `connection.queries_log`
  с SQL-текстом, построенным Django (сам текст не выполняется).

  Сьют прогоняется для каждой поддерживаемой версии Django ([ARCH-010](01-architecture.md#arch-010),
  среды `*-suite` в [TST-009](#tst-009)). `SKIPS` и `EXPECTED_FAILURES` называют тесты новейшей
  версии; те же причины для тестов, которые в старых версиях называются иначе, — в
  `SKIPS_BY_VERSION[(major, minor)]`. Запись, теста которой нет в установленной версии
  Django, отбрасывается (Django не смог бы её импортировать); опечатка в имени при этом не
  прячется: непропущенный тест падает. Журналы — `.tools/django-suite-logs-<версия>/`.
- <a id="tst-008"></a>**TST-008.** Удалённый git-хост для тестов
  ([референс](../references/git-and-filesystem/git-server.md)): сервис `git-server` в
  `compose.yaml`, образ из `docker/git-server/` (Alpine: `sshd` с пользователем `git`, чей
  login shell — `git-shell`; lighttpd с `git http-backend` за Basic auth на HTTP и HTTPS).
  - Секреты генерирует контейнер при первом старте: ключ хоста SSH, клиентский ключ (единственный
    в `authorized_keys`), CA и сертификат сервера (`localhost`, `git-server`, `127.0.0.1`),
    случайные пароль пользователя `markdown` и токен пользователя `x-access-token`. Все
    соединения тестов приходят с одного адреса (шлюз сети контейнера), поэтому в `sshd`
    сняты ограничения `MaxStartups` и `PerSourcePenalties`: иначе параллельные тесты и тесты
    неудачного входа обрывают чужие соединения.
  - Порты 22, 80 и 443 публикуются на случайные порты `127.0.0.1`.
  - `task git-server:up` (`python -m tests.git_server up`, только стандартная библиотека)
    выполняет `docker compose up -d --build`, ждёт готовности (файл с паролями и открытые
    порты; healthcheck не используется — rootless Podman его не выполняет) и выгружает
    клиентскую часть в `.tools/git-server/` (`$MARKDOWN_GIT_SERVER_DIR`): `server.json`
    (хост, порты, пароль, токен), `client_key`, `known_hosts`, `ssh_config` (псевдоним
    `markdown-git-server`, `StrictHostKeyChecking yes`, `BatchMode yes`), `ca.pem`, `gitconfig`
    (`http.sslCAInfo`). Повторный `up` переиспользует запущенный хост, если его образ собран
    из тех же файлов `docker/git-server/` (тег образа — хэш их содержимого): под Podman
    `docker compose up` перезапускает работающий контейнер, а перезапуск меняет порты.
    `task git-server:down` останавливает и удаляет хост.
  - Репозиторий создаётся командой `ssh git@HOST create-repo NAME [BRANCH]` (git-shell) —
    `/srv/git/NAME.git` с `HEAD` на `BRANCH` (по умолчанию `main`). Адреса:
    `ssh://git@127.0.0.1:PORT/srv/git/NAME.git`, `git+ssh://...`, scp-форма
    `markdown-git-server:NAME.git`, `http(s)://USER:PASSWORD@127.0.0.1:PORT/git/NAME.git`.
  - Тесты — `tests/backend/test_remote.py`, каждый со своим новым репозиторием; на время теста
    `GIT_SSH_COMMAND="ssh -F <ssh_config>"` и `GIT_CONFIG_GLOBAL=<gitconfig>`. Если хост не
    поднят, тесты пропускаются с подсказкой `task git-server:up`; при
    `MARKDOWN_GIT_SERVER=required` (так их запускают `task test` и tox) — ошибка.
- <a id="tst-009"></a>**TST-009.** Матрица версий — tox с плагином tox-uv (`tox.ini`,
  [референс](../references/version-matrix.md)); tox и tox-uv закреплены в `uv.lock`.
  - Среды pytest повторяют таблицу [ARCH-010](01-architecture.md#arch-010): `py311-django52`,
    `py{312,313,314}-django{52,60,61}`, `py315-django61`. Версия Django — фактор (`deps`),
    остальное — группа зависимостей `test`; пакет ставится в среду сборкой wheel. Команда —
    `pytest -n auto` (аргументы после `--` заменяют `-n auto`).
  - `py314-djangomain` — Django из ветки `main` с `ignore_outcome = true`: ранний сигнал, гейт не
    ломает. Пакет в эту среду не ставится (его зависимость `django<6.2` не пускает `main`),
    тесты импортируют его из корня проекта.
  - `lint` — ruff и mypy на версиях из `uv.lock`.
  - Среды `py313-django{52,60,61}-suite` (метка `suite`, не входят в список по умолчанию) —
    тест-сьют Django этой версии ([TST-007](#tst-007)).
  - `task test:matrix` поднимает git-хост и запускает `tox run-parallel` по списку по
    умолчанию; `task test:matrix -- -e py313-django52` — выбранные среды. `task test:django:matrix`
    — `tox run -m suite`.
  - CI (`.github/workflows/tests.yml`) — задача на каждую версию Python, `tox run -f py3XX`
    после `python -m tests.git_server up`, плюс задача `lint`. Тест-сьют Django
    ([TST-007](#tst-007)) в CI не запускается — только локально (`task test:django`,
    `task test:django:matrix`, `task check:ci`): полный прогон занимает около получаса на
    версию.
- <a id="tst-010"></a>**TST-010.** Хуки коммита — pre-commit (`.pre-commit-config.yaml`,
  `task hooks:install` ставит хуки `pre-commit` и `commit-msg`, `task hooks:run` прогоняет их
  по всем файлам):
  - поиск секретов: gitleaks и TruffleHog (`--results=verified,unknown --fail`; TruffleHog —
    системный бинарник в `PATH`), `detect-private-key`, `check-added-large-files`;
  - `ruff check` и `ruff format` той же версии, что закреплена в группе `lint` (`ruff==0.16.10`);
  - сообщение коммита — Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, ...).

  Примеры учётных данных в документации и тестах пишутся так, чтобы детекторы не принимали
  их за секрет с неизвестным статусом: `https://<user>:<password>@<host>/...` или
  `{token}` в f-строке. Адрес с паролем без угловых скобок детектор URI TruffleHog пытается
  проверить; если хост не отвечает (как вымышленный `host`), находка получает статус
  `unknown`, и хук не пропускает коммит.
- <a id="demo-001"></a>**DEMO-001.** `demo/` — Django-проект с несколькими приложениями и
  моделями разных видов: связи FK/M2M/O2O и на себя, наследование, pk-slug и UUID, JSON,
  Decimal, даты, `choices`, `MarkdownField` со схемой тела. Пользователи и админка — в SQLite
  (`default`), контент — в markdown-бэкенде (алиас `content`): модели помечены
  `MarkdownModelMixin` без алиаса, их направляет `MarkdownRouter`
  ([ROUTE-001](12-routing.md#route-001), [ROUTE-005](12-routing.md#route-005)).
- <a id="demo-002"></a>**DEMO-002.** `task run:demo` создаёт (если нет) локальный bare-репозиторий
  контента в `.demo/`, применяет миграции к обеим БД, наполняет демо-данными (идемпотентно),
  создаёт суперпользователя `admin`/`admin` и запускает `runserver`; админка редактирует
  markdown-модели.
- <a id="demo-003"></a>**DEMO-003.** Демо-модели входят в тестовый набор: наполнение данными и
  все страницы админки (список, поиск, фильтры, добавление, изменение, удаление) проверяются
  тестами `tests/demo/`.

## Ссылки

- Тесты: [`../tests/11-testing.md`](../tests/11-testing.md).
