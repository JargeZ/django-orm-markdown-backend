# 02. Подключение и конфигурация (CONN)

## Назначение

Как бэкенд получает репозиторий из `DATABASES` и какие параметры настраиваются.

## Требования

- <a id="conn-001"></a>**CONN-001.** `NAME` — расположение git-репозитория:
  локальный путь (bare или обычный репозиторий), `file://`, `ssh://`, `git+ssh://`,
  scp-форма `user@host:path`, `http://`, `https://`. Схемы `ssh+git://` и `git+ssh://`
  нормализуются в `ssh://` (см. [референс](../references/git-and-filesystem/_index.md)). Пустой `NAME` —
  `ImproperlyConfigured`.
- <a id="conn-002"></a>**CONN-002.** Параметры `OPTIONS` (все необязательные):

  | Ключ | По умолчанию | Смысл |
  |---|---|---|
  | `BRANCH` | ветка `HEAD` удалённого репозитория (если `HEAD` никуда не указывает — единственная ветка, `main` или `master`); для пустого — ветка, на которую указывает его `HEAD` (локальный репозиторий), иначе `main` | рабочая ветка |
  | `CACHE_DIR` | `<tempfile.gettempdir()>/django-markdown-backend` | каталог рабочих клонов |
  | `IWE_BINARY` | `$DJANGO_MARKDOWN_IWE` или `iwe` из `PATH` | путь к бинарнику iwe |
  | `PUSH` | `True` | отправлять коммиты в удалённый репозиторий |
  | `FETCH_INTERVAL` | `600` | секунды, не чаще которых чтение запускает fetch ([GIT-003](03-git.md#git-003)); `0` — перед каждым чтением, `None` — чтение не запускает fetch |
  | `AUTHOR` | `Django <django@localhost>` | автор и коммиттер коммитов |
  | `DEPTH` | `None` | глубина клонирования (`1` — shallow) |
  | `TIMEOUT` | `60` | таймаут одного вызова iwe, секунды |

  Неизвестный ключ — `ImproperlyConfigured` с перечислением допустимых.
- <a id="conn-003"></a>**CONN-003.** Рабочий клон лежит в
  `<CACHE_DIR>/<slug>-<hash>`, где `hash` — sha1 от нормализованного URL и ветки. Клон
  переиспользуется всеми подключениями и процессами с той же конфигурацией.
- <a id="conn-004"></a>**CONN-004.** При первом подключении проверяется бинарник iwe:
  он должен существовать и иметь версию не ниже `0.36.0`. Иначе — `ImproperlyConfigured`
  с текстом, как установить (`task iwe:install`).
- <a id="conn-005"></a>**CONN-005.** Учётные данные передаются средствами транспорта: для
  `https` — в URL (`https://user:token@host/repo.git`), для `ssh` — системный `ssh`
  (`GIT_SSH_COMMAND`, `~/.ssh/config`). Пароль из URL не попадает в сообщения об ошибках,
  `repr` подключения и имя каталога клона.
- <a id="conn-006"></a>**CONN-006.** Если `PUSH` включён, а `NAME` — локальный не-bare
  репозиторий, у которого выгружена (checked out) рабочая ветка, — `ImproperlyConfigured`:
  push в выгруженную ветку рассинхронизирует рабочее дерево владельца.
- <a id="conn-007"></a>**CONN-007.** `DatabaseWrapper.connection` — объект сессии
  (`storage.session.Session`), держащий ссылку на общий для процесса объект репозитория.
  `close()` не удаляет клон.

## Интерфейсы

```python
"content": {
    "ENGINE": "django_markdown_backend",
    "NAME": "https://x-access-token:TOKEN@github.com/org/content.git",
    "OPTIONS": {
        "BRANCH": "main",
        "CACHE_DIR": "/var/cache/content",
        "FETCH_INTERVAL": 60,
        "AUTHOR": "Site Bot <bot@example.com>",
    },
}
```

## Ссылки

- Референсы: [`git-and-filesystem/dulwich.md`](../references/git-and-filesystem/dulwich.md)
  (транспорт и схемы URL).
- Тесты: [`../tests/02-connection.md`](../tests/02-connection.md).
