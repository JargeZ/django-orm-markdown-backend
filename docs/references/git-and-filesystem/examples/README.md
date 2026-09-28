# Примеры: git-клиенты и iwe

Рабочие, реально запущенные примеры для [`../dulwich.md`](../dulwich.md),
[`../gitpython.md`](../gitpython.md) и [`../iwe.md`](../iwe.md). В отличие от
[`../../md-libs/examples/`](../../md-libs/examples/) (один общий файл на все библиотеки), здесь
у каждой библиотеки свой набор тестовых git-репозиториев, потому что сравниваются не round-trip
текста, а сетевые операции (клонирование, push, поиск) — общий фикстур-файл не имеет смысла.

## Скрипты (Python, PEP 723 — `uv run <файл>`)

| Файл | Библиотека | Что показывает |
|---|---|---|
| [`dulwich_shallow_clone.py`](dulwich_shallow_clone.py) | dulwich | shallow-клон (`depth=1`) локального и HTTPS-репозитория, проверка `.git/shallow` |
| [`dulwich_commit_push.py`](dulwich_commit_push.py) | dulwich | `porcelain.add/commit/push` в локальный bare-репозиторий, проверка через системный `git log` |
| [`dulwich_search.py`](dulwich_search.py) | dulwich | `porcelain.grep`/`log(grep=...)` (нативно) vs pickaxe (hand-rolled через `get_walker`), включая баг с классами символов над кириллицей |
| [`dulwich_ssh_remote.py`](dulwich_ssh_remote.py) | dulwich | параметризованный shallow-клон + push через `ssh://` (принимает URL и identity-файл как аргументы) |
| [`gitpython_shallow_clone.py`](gitpython_shallow_clone.py) | GitPython | shallow-клон через голый путь (git тихо игнорирует `--depth`), `file://` и `https://` |
| [`gitpython_commit_push_search.py`](gitpython_commit_push_search.py) | GitPython | `IndexFile.add/commit` + `Remote.push()`, и поиск через `repo.git.log`/`repo.git.grep`, включая ловушку с exit-code 1 |

Каждый скрипт создаёт свои тестовые git-репозитории под `/tmp`, не внутри этого проекта, и не
требует запущенных сторонних сервисов — тесты `ssh://` в `dulwich_ssh_remote.py` поднимают
одноразовый непривилегированный `sshd` сами (см. код).

## `iwe-demo/`

Не Python — воспроизводимый протокол shell-команд для реального бинарника `iwe` (собран из
исходников, см. [`iwe-demo/README.md`](iwe-demo/README.md)). Демонстрирует наше демо-хранилище
записей с конвенцией «скаляры — в YAML-фронтматтере, `TextField`/`JSONField` — под заголовком»,
и реальный прогон, который извлекает `## description` в отдельный файл через `iwe extract`,
после чего `iwe schema validate` ловит нарушение. Подробный разбор — в
[`../iwe.md`](../iwe.md), раздел 5.

## Запуск

```sh
uv run docs/references/git-and-filesystem/examples/dulwich_shallow_clone.py
uv run docs/references/git-and-filesystem/examples/dulwich_commit_push.py
uv run docs/references/git-and-filesystem/examples/dulwich_search.py
uv run docs/references/git-and-filesystem/examples/gitpython_shallow_clone.py
uv run docs/references/git-and-filesystem/examples/gitpython_commit_push_search.py
```

`dulwich_ssh_remote.py` и `iwe-demo/` требуют дополнительной локальной подготовки (тестовый
`sshd`/собранный бинарник `iwe`) — команды для воспроизведения приведены в комментариях к
скрипту и в `iwe-demo/README.md` соответственно.

Эти файлы не входят в пакет проекта и не участвуют в `task check`: `pyproject.toml` исключает
`docs/references/git-and-filesystem/` из mypy той же строкой, что и `docs/references/md-libs/`.
