# Референсы

Исследование существующих проектов и инструментов, на которые опирается библиотека.

## Что здесь лежит

Один файл на один проект, библиотеку или тему. Например, устройство бэкендов Django ORM,
работа с git из Python, форматы frontmatter, соглашения Obsidian.

Каждый файл содержит:

- **Суть**: что это и зачем нам.
- **Ключевые принципы**: короткая выжимка того, что берём, а что нет.
- **Выдержки из документации**: только значимые фрагменты, со ссылками на оригинал.
- **Ссылки на исходный код**: permalink на конкретные файлы и строки (с хэшем коммита,
  а не на ветку).

## Правила

- Имя файла: `kebab-case.md`, по названию проекта или темы.
- Референсы описывают внешний мир. Решения о нашей библиотеке записываются в `../spec/`,
  а референс указывается там как обоснование.

## Список

- [`md-libs/`](md-libs/_index.md) — сравнение библиотек для работы с Markdown
  (mistletoe, markdown-it-py, mdformat, marko): зависимости и поддержка,
  парсинг/сборка обратно, перформанс, типизация, поддержка wiki-ссылок.
- [`orm-backends/_index.md`](orm-backends/_index.md) — сравнительное исследование двух
  сторонних ORM-бэкендов Django (инфраструктура, структура бэкенда, частичная поддержка ORM,
  тест-кейсы, минимальная реализация, асинхронность, кеширование), с прямыми ответами на
  вопросы исследования и ссылками на разборы каждого проекта:
  - [`orm-backends/django-mongodb-backend.md`](orm-backends/django-mongodb-backend.md) —
    устройство ORM-бэкенда MongoDB для Django.
  - [`orm-backends/django-async-backend.md`](orm-backends/django-async-backend.md) —
    экспериментальный async-бэкенд PostgreSQL для Django.
  - [`orm-backends/django-compiler-internals.md`](orm-backends/django-compiler-internals.md) —
    точки встраивания не-SQL бэкенда в компилятор Django 6.1 (`pre_sql_setup`, форматы
    `execute_sql`, агрегация, подзапросы, транзакции) и сравнение с django-mock-queries.
  - [`orm-backends/django-multi-db-routing.md`](orm-backends/django-multi-db-routing.md) —
    роутеры баз данных Django (запасной вариант `instance._state.db`, `allow_relation`,
    `allow_migrate` и исторические модели) и пометка моделей абстрактной моделью, как
    `EmbeddedModel`/`MongoRouter`.
- [`git-and-filesystem/_index.md`](git-and-filesystem/_index.md) — доступ к git-репозиторию
  (shallow-чекаут, commit+push, поиск, транспорт `ssh`/`https`/локальный путь) через dulwich и
  GitPython, и отдельно — [iwe](https://github.com/iwe-org/iwe) как кандидат в основной слой
  работы со структурой markdown (граф заголовков, схемы документов, конфликт с конвенцией
  «заголовок = поле записи»):
  - [`git-and-filesystem/dulwich.md`](git-and-filesystem/dulwich.md) — чистая Python-реализация
    git-протокола.
  - [`git-and-filesystem/gitpython.md`](git-and-filesystem/gitpython.md) — обёртка над системным
    бинарём `git`.
  - [`git-and-filesystem/iwe.md`](git-and-filesystem/iwe.md) — граф знаний над markdown,
    frontmatter, wiki-ссылки, headless CLI и границы безопасной интеграции.
  - [`git-and-filesystem/git-server.md`](git-and-filesystem/git-server.md) — минимальный
    git-хост (SSH, HTTP, HTTPS) в docker compose для тестов удалённого репозитория.
  - [`git-and-filesystem/iwe-programmatic.md`](git-and-filesystem/iwe-programmatic.md) —
    проверенный JSON-интерфейс iwe 0.36 (`find/create/update/delete`, `--strict`,
    `schema validate -f json`), семантика фильтров и нормализация тела.
- [`version-matrix.md`](version-matrix.md) — матрица версий Python и Django в Django-библиотеках
  (django-filter, Django REST framework, django-debug-toolbar): tox, факторы, `djangomain`, CI.
