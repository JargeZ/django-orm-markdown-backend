# Матрица версий Python и Django в Django-библиотеках

## Суть

Библиотеки для Django проверяют себя на всех поддерживаемых версиях Django и на всех версиях
Python, которые поддерживает каждая из них. Стандартный инструмент — tox: одна среда на
комбинацию «Python × Django», в CI — по задаче на версию Python. Здесь собрано, как это
устроено в известных проектах и какие версии поддерживаются на 2026-11-29.

## Поддерживаемые версии (на 2026-11-29)

Данные — классификаторы и `requires_python` релизов на PyPI (`/pypi/Django/<версия>/json`).

| Django | Статус | Python |
|---|---|---|
| 5.2 (5.2.19) | LTS, до апреля 2028 | 3.10–3.14 |
| 6.0 (6.0.10) | до апреля 2027 | 3.12–3.14 |
| 6.1 (6.1.3) | текущий релиз | 3.12–3.15 |
| main (6.2.dev) | в разработке | — |

Python 3.10 завершил поддержку в октябре 2026 года. Django 4.2 LTS — в апреле 2026 года.

## Ключевые принципы

- **Матрица повторяет официальную таблицу поддержки Django**, а не полное декартово
  произведение: Django 5.2 не проверяется на Python 3.15, Django 6.x — на 3.11.
- **Фактор `djangomain`/`latest`** ставит Django из ветки `main` и помечается
  `ignore_outcome = true`: падение видно, но гейт не ломает (ранний сигнал о несовместимости).
- **Версия Django — фактор среды** (`django52: Django>=5.2,<6.0`), общие тестовые зависимости —
  группа зависимостей или файл требований.
- **Линтеры и типы — отдельная среда** на одной версии: результат mypy зависит от стабов, а не
  от матрицы.
- **CI запускает `tox run -f py313`** — все среды одной версии Python — в задаче матрицы
  GitHub Actions по версиям Python. Внешние сервисы (PostgreSQL и т. п.) поднимаются как
  `services:` задачи.

## Выдержки

### django-filter — матрица по таблице поддержки

[`tox.ini#L1-L31`](https://github.com/carltongibson/django-filter/blob/daddf7b65535a4f7c670793ff4a2df2f17e2e4ae/tox.ini#L1-L31):

```ini
[tox]
envlist =
       {py311, py312, py313, py314}-django52,
       {py312, py313, py314}-django60,
       {py312, py313, py314, py315}-django61,
       {py312, py313, py314, py315}-latest,
       isort,lint,docs,warnings,

[latest]
deps =
    https://github.com/django/django/archive/main.tar.gz

[testenv]
deps =
    django52: Django>=5.2,<6.0
    django60: Django>=6.0a1,<6.1
    django61: Django>=6.1a1,<6.2
```

### Django REST framework — группы зависимостей и `ignore_outcome`

[`tox.ini#L1-L61`](https://github.com/encode/django-rest-framework/blob/27f065027364f8ad751af7c67c21aa4686bdc272/tox.ini#L1-L61):
та же матрица (плюс `py310-django52`), версии Django — группы зависимостей `django52` …
`djangomain` в
[`pyproject.toml#L62-L65`](https://github.com/encode/django-rest-framework/blob/27f065027364f8ad751af7c67c21aa4686bdc272/pyproject.toml#L62-L65),
для сред `py3XX-djangomain` — `ignore_outcome = true`.

CI —
[`.github/workflows/main.yml#L39-L68`](https://github.com/encode/django-rest-framework/blob/27f065027364f8ad751af7c67c21aa4686bdc272/.github/workflows/main.yml#L39-L68):
матрица `python-version` от 3.10 до 3.15, PostgreSQL в `services:`, шаг
`tox run -f py$(echo ${{ matrix.python-version }} | tr -d . | cut -f 1 -d '-')`.

### django-debug-toolbar — несколько СУБД как фактор

[`tox.ini#L1-L60`](https://github.com/django-commons/django-debug-toolbar/blob/9212a69ef84f546c90a721a9b4db614c6ba8b1f5/tox.ini#L1-L60):
третий фактор — СУБД (`sqlite`, `postgresql`, `mysql`, ...), параметры подключения приходят из
окружения через `passenv`; `PYTHONWARNINGS=error::DeprecationWarning,...` делает
предупреждения о депрекации ошибками.

## Что берём

- Матрица как у django-filter: `py311-django52`, `py{312,313,314}-django{52,60,61}`,
  `py315-django61`, плюс `py314-djangomain` с `ignore_outcome`.
- tox с плагином [tox-uv](https://github.com/tox-dev/tox-uv): среды создаёт uv, недостающие
  версии Python он скачивает сам; tox и tox-uv закреплены в `uv.lock` (группа `dev`).
- Тестовые зависимости — группа `test` в `pyproject.toml`; версия Django — фактор среды
  (`deps`), а не группа: группы с несовместимыми версиями Django не разрешаются в одном
  `uv.lock`.
- Отдельная среда `lint` (ruff, mypy) на зафиксированных `uv.lock` версиях.
- CI — `tox run -f py3XX` по версиям Python, git-хост для тестов удалённого репозитория
  поднимается `docker compose` шагом задачи (а не `services:`: образ собирается из репозитория).
  Тест-сьют самого Django в CI не запускается: полный прогон — около получаса на версию.

## Ссылки на исходный код

- django-filter: <https://github.com/carltongibson/django-filter/tree/daddf7b65535a4f7c670793ff4a2df2f17e2e4ae>
- Django REST framework: <https://github.com/encode/django-rest-framework/tree/27f065027364f8ad751af7c67c21aa4686bdc272>
- django-debug-toolbar: <https://github.com/django-commons/django-debug-toolbar/tree/9212a69ef84f546c90a721a9b4db614c6ba8b1f5>
