# 02. Подключение и конфигурация

Покрываемые требования: CONN-001, CONN-002, CONN-003, CONN-004, CONN-005, ARCH-005, GIT-010.

```gherkin
Сценарий: Формы NAME нормализуются
  Покрывает: CONN-001
  Дано NAME вида "/srv/a.git", "file://...", "ssh+git://...", "git+ssh://...", "git@host:org/repo.git", "https://..."
  Когда бэкенд нормализует NAME
  Тогда ssh+git:// и git+ssh:// становятся ssh://, остальные формы сохраняются
  Тест: tests/backend/test_connection.py::test_url_forms

Сценарий: Пароль из URL не утекает
  Покрывает: CONN-005
  Дано NAME "https://user:s3cret@github.com/org/repo.git"
  Тогда repr подключения, redact_url и имя каталога клона не содержат "s3cret"
  Тест: tests/backend/test_connection.py::test_credentials_are_redacted

Сценарий: Значения OPTIONS по умолчанию и неизвестные ключи
  Покрывает: CONN-002
  Когда OPTIONS пусты
  Тогда FETCH_INTERVAL = 600, PUSH = True, CACHE_DIR — каталог во временной папке, TIMEOUT = 60
  Но неизвестный ключ (SYNC_INTERVAL) и пустой NAME — ImproperlyConfigured
  Тест: tests/backend/test_connection.py::test_defaults_and_unknown_options

Сценарий: Каталог клона зависит только от URL и ветки
  Покрывает: CONN-003
  Тест: tests/backend/test_connection.py::test_clone_path_is_stable_per_url_and_branch

Сценарий: Нет бинарника iwe или он старый
  Покрывает: CONN-004
  Когда IWE_BINARY указывает на несуществующий файл или на iwe 0.24.2
  Тогда первое подключение — ImproperlyConfigured с подсказкой "task iwe:install" или "too old"
  Тест: tests/backend/test_connection.py::test_missing_or_old_iwe_binary

Сценарий: Сырой SQL не поддерживается
  Покрывает: ARCH-005, QRY-009
  Когда вызываются cursor().execute(), raw() или extra(where=...)
  Тогда NotSupportedError
  Тест: tests/backend/test_connection.py::test_raw_sql_and_cursors_are_not_supported

Сценарий: Программный fetch
  Покрывает: GIT-010
  Когда вызывается django_markdown_backend.fetch("markdown") без изменений на удалённой стороне
  Тогда возвращается False
  Но для алиаса другого бэкенда — ValueError
  Тест: tests/backend/test_connection.py::test_fetch_api

Сценарий: Вендор и версия
  Покрывает: CONN-007
  Тест: tests/backend/test_connection.py::test_vendor_and_version
```

Ссылки на примеры: `tests/backends/` в Django (настройки и ошибки подключения).
