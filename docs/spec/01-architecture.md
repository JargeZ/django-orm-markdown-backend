# 01. Архитектура (ARCH)

## Назначение

Общее устройство бэкенда: из каких слоёв он состоит, где проходит граница ввода-вывода и
какие решения приняты на уровне всего проекта.

## Требования

- <a id="arch-001"></a>**ARCH-001.** Бэкенд — пакет `django_markdown_backend`, подключается как
  `ENGINE = "django_markdown_backend"` в `DATABASES`. Он вспомогательный: обычно это отдельный
  алиас рядом с основной БД, модели направляются в него роутером Django. Готовые пометка
  моделей и роутер описаны в [ROUTE](12-routing.md).
- <a id="arch-002"></a>**ARCH-002.** Слои (сверху вниз):
  1. ORM Django (`QuerySet`, `Query`, миграции) — без изменений;
  2. компиляторы (`compiler.py`) — мост между `Query` и движком;
  3. движок запросов (`engine/`) — вычисляет разрешённое дерево `Query` в Python;
  4. хранилище (`storage/`) — клиент iwe, кодек документов, git-репозиторий (dulwich).
  Ввод-вывод (подпроцессы iwe, файлы, git) есть **только** в слое хранилища.
- <a id="arch-003"></a>**ARCH-003.** Файлы записей читаются и пишутся только через `iwe`
  (`find`/`create`/`update`/`delete`/`schema validate`) в режиме JSON. Служебные файлы
  (`.iwe/config.toml`, `.iwe/schemas/*.yaml`) пишет сам бэкенд.
- <a id="arch-004"></a>**ARCH-004.** Семантику запросов ORM (трёхзначная логика, join'ы,
  агрегаты, подзапросы) реализует движок над разрешённым деревом `Query`. Фильтр iwe
  используется как предварительный отбор ([QRY-010](06-queries.md#qry-010)): он может вернуть
  лишние документы, но никогда не теряет подходящие; движок всегда перепроверяет условие.
- <a id="arch-005"></a>**ARCH-005.** Сырой SQL не поддерживается: `cursor.execute()`,
  `QuerySet.raw()`, `RawSQL`, `extra()`, `RunSQL` бросают `NotSupportedError`.
- <a id="arch-006"></a>**ARCH-006.** Доступ к одному рабочему клону репозитория сериализован
  блокировкой ([GIT-006](03-git.md#git-006)). Интерфейс хранилища узкий и явный, чтобы позже
  заменить блокировку на более тонкую или добавить async без изменения вызывающего кода.
- <a id="arch-007"></a>**ARCH-007.** Явная ошибка лучше тихой порчи данных: неразбираемые
  значения, неподдерживаемые выражения, конфликты push — исключения Django
  (`DataError`, `NotSupportedError`, `OperationalError`, `IntegrityError`).
- <a id="arch-008"></a>**ARCH-008.** Бэкенд синхронный. Async-методы `QuerySet` работают через
  стандартную обёртку Django `sync_to_async`.
- <a id="arch-009"></a>**ARCH-009.** Оптимизация производительности на текущем этапе не цель, но
  чтение не должно ходить в iwe без нужды: декодированные строки таблиц кешируются в памяти
  процесса (по модели и фильтру [QRY-010](06-queries.md#qry-010)). Кеш сбрасывается
  записью в таблицу (по ключам документов, которые затронул iwe, включая вычистку ссылок),
  откатом по журналу, fetch с изменениями и коммитом другого процесса в тот же клон
  (проверка HEAD клона перед каждым оператором под блокировкой). Запись стоит дороже:
  каждый оператор — несколько вызовов iwe и одна проверка схем.
- <a id="arch-010"></a>**ARCH-010.** Поддерживаемые версии — все поддерживаемые версии Django и
  версии Python, которые поддерживает каждая из них
  ([референс](../references/version-matrix.md)):

  | Django | Python |
  |---|---|
  | 5.2 LTS | 3.11, 3.12, 3.13, 3.14 |
  | 6.0 | 3.12, 3.13, 3.14 |
  | 6.1 | 3.12, 3.13, 3.14, 3.15 |

  Зависимость пакета — `django>=5.2,<6.2`, `requires-python = ">=3.11"`; Python 3.10 не
  поддерживается (срок его поддержки закончился). Различия версий собраны в
  `django_markdown_backend/compat.py`: выражения, которых нет в старой версии Django
  (`JSONNull`, `BitAnd`/`BitOr`/`BitXor`, `UUID4`/`UUID7` — 6.1; `StringAgg`, `AnyValue` —
  6.0), ищутся по имени, и вычислитель регистрируется, только если класс есть. Поведение,
  которое зависит от версии Django, повторяет SQL-бэкенды этой версии: например, `exact=None`
  на `JSONField` означает JSON `null` и предупреждение о депрекации выдаётся только в 6.1,
  где появился `JSONNull()`; фильтр агрегата в 5.2 — сам `Q`, в 6.0+ — обёртка
  `AggregateFilter`. Совместимость проверяет матрица [TST-009](11-testing.md#tst-009).

## Интерфейсы

```python
DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "db.sqlite3"},
    "content": {
        "ENGINE": "django_markdown_backend",
        "NAME": "git@github.com:org/content.git",
        "OPTIONS": {"BRANCH": "main"},
    },
}
DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]
```

## Ссылки

- Референсы: [`orm-backends/_index.md`](../references/orm-backends/_index.md),
  [`version-matrix.md`](../references/version-matrix.md),
  [`orm-backends/django-compiler-internals.md`](../references/orm-backends/django-compiler-internals.md),
  [`git-and-filesystem/iwe-programmatic.md`](../references/git-and-filesystem/iwe-programmatic.md).
- Тесты: общие требования проверяются сценариями других областей; ARCH-010 —
  [`../tests/11-testing.md`](../tests/11-testing.md) (матрица версий) и
  [`../tests/06-queries.md`](../tests/06-queries.md) (выражения, которые есть не во всех
  версиях Django).
