# dulwich

Репозиторий: <https://github.com/jelmer/dulwich>
Исследованная версия: `dulwich-1.2.15`, коммит
[`b84b2ad43a5754054d812fa035b5fdcc68df4c29`](https://github.com/jelmer/dulwich/tree/b84b2ad43a5754054d812fa035b5fdcc68df4c29).
Тот же коммит опубликован на PyPI как `dulwich==1.2.15` (проверено `uv add dulwich`).
Документация: docstring'и в самом коде (сфинкс-сборка на readthedocs генерируется из них же) —
в этом файле все ссылки идут на исходный код, а не на readthedocs, так как код первичен.

## Суть

`dulwich` — **чистая Python-реализация git** (не обёртка над бинарём `git`, хотя может дополнительно
опираться на системный `ssh`): свой формат объектов, свой pack/index, свой сетевой клиент по трём
протоколам (`git://`, `ssh://`/`git+ssh://`, `http(s)://`) и высокоуровневый модуль
`dulwich.porcelain` — набор функций в духе командной строки git (`clone`, `commit`, `push`, `pull`,
`grep`, `log`, ...), похожий по духу на `git-python`, но реализующий git-протокол самостоятельно, а
не форкая `git`. Это единственное принципиальное отличие от GitPython (см.
[`gitpython.md`](gitpython.md)) — и оно определяет большинство выводов ниже: там, где GitPython
может просто передать флаг в системный `git`, dulwich должен реализовать соответствующую часть
git-протокола или формата сам, и иногда эта реализация имеет свои узкие места (см. раздел про
shallow-клонирование по HTTPS ниже).

## Зависимости и поддержка сообществом

- **Обязательные зависимости** — согласно
  [`pyproject.toml`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/pyproject.toml#L26-L29):
  `urllib3>=2.2.2` (HTTP(S)-транспорт) и `typing_extensions>=4.6.0` (только при `python_version < "3.12"`).
  `requires-python = ">=3.10"`.
- **Опциональные зависимости** (`project.optional-dependencies`,
  [`pyproject.toml#L39-L52`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/pyproject.toml#L39-L52)):
  `fastimport` (git fast-import/export), `https` (тот же `urllib3`, отдельным extra по историческим
  причинам), `pgp` (`gpg` — подпись коммитов/тегов), **`paramiko`** (альтернативный SSH-вендор, см.
  ниже), `colordiff` (`rich`), `merge` (`merge3` — трёхстороннее слияние), `hypothesis`
  (property-based тесты), `patiencediff`, `range_diff` (`munkres`), `aiohttp` (асинхронный
  HTTP-транспорт — в этой версии есть каталог
  [`dulwich/aiohttp/`](https://github.com/jelmer/dulwich/tree/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/aiohttp)).
- Лицензия — `Apache-2.0 OR GPL-2.0-or-later` (дуальная, по выбору пользователя;
  [`pyproject.toml#L10`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/pyproject.toml#L10)).
- **GitHub** (снимок на 2026-09-27): 2282 ★, 455 форков, 46 открытых issues, 48 подписчиков (watchers),
  не заархивирован, последний push — 2026-09-23. Активно поддерживается автором (Jelmer Vernooĳ) —
  релиз `1.2.15`, который мы исследуем, вышел 2026-09-14, то есть буквально за пару недель до этого
  исследования; в его changelog фигурируют фиксы безопасности (защита от `DeltaCycle` в разборе
  паков, санитайз путей reftable) — проект активно чинит найденные баги, а не просто добавляет фичи.
- `dulwich/py.typed` присутствует — пакет заявляет себя как полностью типизированный (PEP 561),
  подробнее — раздел «Типизация» ниже.
- Начиная с этой линии релизов porcelain-слой стал **пакетом**, а не одним файлом:
  [`dulwich/porcelain/`](https://github.com/jelmer/dulwich/tree/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain)
  (`__init__.py` — основной модуль ~10 тыс. строк, плюс отдельные файлы `lfs.py`, `notes.py`,
  `submodule.py`, `subtree.py`, `tag.py`, `worktree.py`) — если читаете старые статьи/примеры про
  `dulwich.porcelain`, ожидайте, что в них ссылка ведёт на файл, а не на директорию.

## Клонирование: полная история vs shallow

`porcelain.clone()` принимает `depth: int | None`
([`dulwich/porcelain/__init__.py#L1823-L1841`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L1823-L1841)) —
это реальный, документированный kwarg (не `shallow=True`/что-то ещё, как можно было предположить),
который прокидывается до `GitClient.clone(..., depth=depth, ...)` →
`GitClient.fetch(..., depth=depth, ...)`
([`dulwich/client.py#L1546-L1555`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L1546-L1555)).
Если сервер не поддерживает capability `shallow`, dulwich **явно фейлится с исключением**, а не
тихо скачивает полную историю —
[`dulwich/client.py#L941-L955`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L941-L955)
(`"server does not support shallow capability required for depth"`).

Проверено скриптом [`examples/dulwich_shallow_clone.py`](examples/dulwich_shallow_clone.py) на
двух реальных репозиториях (не мок):

```text
origin (full clone reference): 5 commits
local depth=1 clone: 1 commit(s) reachable via git log
.git/shallow exists: True
.git/shallow content: 81044df5930da94845256990ceca00461793338f

https depth=1 clone: 1 commit(s) reachable via git log
.git/shallow exists: True
```

`.git/shallow` — тот же файл, что использует сам git как маркер поверхностного клона; dulwich
пишет его в совместимом формате, поэтому обычный `git log`/`git fetch --unshallow` в получившемся
рабочем каталоге понимают его правильно (проверено напрямую вызовом системного `git log` на
результате клонирования dulwich, а не API dulwich).

### Важная оговорка: shallow по HTTPS не всегда экономит трафик

При первом прогоне мы взяли для HTTPS-теста `github.com/octocat/Hello-World` (самый форкаемый
публичный репозиторий на GitHub) и получили тревожный результат: `porcelain.clone(..., depth=1)`
по HTTPS скачал **~8067 объектов / ~20 МиБ** (воспроизведено при `protocol_version` `0`, `1` и `2`
одинаково), тогда как обычный `git clone --depth 1` **по тому же самому URL** скачивает **3 объекта**
(сам полный, не поверхностный клон этого репозитория — это всего 13 объектов / 116 КиБ). Мы
осознанно не стали строить на этом обобщённый вывод «shallow-клон dulwich по HTTPS не работает»:
на контрольном репозитории поменьше и без гигантской форк-сети
(`github.com/git-fixtures/basic`, 9 форков, 31 объект в полной истории) `depth=1`-клон dulwich
скачал 25 объектов / 0.08 МиБ — пропорционально размеру репозитория, как и ожидается. Разница
почти наверняка связана с тем, что Hello-World — репозиторий с общим пулом объектов на тысячи
форков на стороне GitHub, и переговоры протокола dulwich (в отличие от системного `git`) в этом
частном случае не ограничивают пакет до нужной глубины. Мы не установили точную причину внутри
самого dulwich за отведённое время, но для нашего бэкенда практический вывод однозначен:
**перед тем как полагаться на экономию трафика от `depth=1` через dulwich, стоит замерить её на
реальном целевом репозитории и хостинге, а не считать её гарантированной** — в отличие от системного
`git`, где `--depth 1` экономит трафик предсказуемо почти всегда. Оба замера воспроизведены в
[`examples/dulwich_shallow_clone.py`](examples/dulwich_shallow_clone.py) (комментарий в коде также
фиксирует числа для Hello-World, хотя сам скрипт использует контрольный маленький репозиторий, чтобы
не расходовать 20 МиБ трафика при каждом запуске).

## Коммит и push в удалённый репозиторий

`porcelain.add()` → `porcelain.commit()` → `porcelain.push()` — три отдельные функции, без единого
объекта "транзакции". `commit()`
([`dulwich/porcelain/__init__.py#L1405-L1443`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L1405-L1443))
принимает `author`/`committer` как **байтовые** строки вида `b"Name <email>"` (не отдельные
поля name/email), и возвращает SHA1 нового коммита как `bytes`. `push()`
([`dulwich/porcelain/__init__.py#L3468-L3511`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L3468-L3511))
резолвит remote (по имени, настроенному в конфиге репозитория, как обычно `"origin"`) через
`get_remote_repo()`, затем — тот же `get_transport_and_path()`, что и при клонировании (см. ниже про
схемы URL), и отправляет пак через `GitClient.send_pack()`.

Проверено на реальном локальном bare-репозитории (не мок) в
[`examples/dulwich_commit_push.py`](examples/dulwich_commit_push.py):

```text
local commit sha: e30bb84c12858488efab0fd0cec2c4cbb701bcbf

`git log` on the bare remote after push:
e30bb84 Add note.md via dulwich porcelain

`git show --stat HEAD` on the bare remote:
commit e30bb84c12858488efab0fd0cec2c4cbb701bcbf
Author: Test Author <test@example.com>
...
 note.md | 5 +++++
 1 file changed, 5 insertions(+)
```

Проверка сделана намеренно **не через dulwich**, а через обычный системный `git log`/`git show`,
запущенный на bare-репозитории — то есть подтверждено, что удалённая сторона реально получила
коммит в формате, понятном стандартному git, а не только "внутренне непротиворечивом" для dulwich.

## Поиск: что нативно, а что нужно писать самим

Ответ разделяется на три отдельных случая с разной зрелостью API:

1. **Полнотекстовый поиск по содержимому файлов на ревизии** (аналог `git grep`) — нативная функция
   `porcelain.grep(repo, pattern, ...)`
   ([`dulwich/porcelain/__init__.py#L4249-L4260`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L4249-L4260)):
   принимает `rev` (по умолчанию `HEAD`), `pathspecs`, `ignore_case`, `line_number`, `max_depth`,
   `respect_ignores`, обходит дерево через `iter_tree_contents` и печатает совпадения в `outstream`.

   **Важная находка, специфичная именно для нашего проекта** (маркдаун-файлы на русском языке):
   функция компилирует паттерн как **байтовый** regex —
   `compiled_pattern = re.compile(pattern.encode("utf-8"), flags)`
   ([`dulwich/porcelain/__init__.py#L4276-L4282`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L4276-L4282)).
   Это исправно работает для плоского литерала на кириллице, но **ломается на классах символов**:
   `[её]`, закодированный в UTF-8, — это класс из **четырёх отдельных байт** (по 2 байта на каждую
   букву), а не «`е` или `ё`» на уровне символов — байтовый regex не умеет группировать многобайтовые
   символы внутри `[...]`. Мы воспроизвели это напрямую:
   ```text
   literal 'свёкла':
   borscht.md:7:свёкла, капуста
   soup.md:7:свёкла, картофель

   character class 'св[её]кла' (broken on Cyrillic): ''
   ```
   (полный вывод — [`examples/dulwich_search.py`](examples/dulwich_search.py)). Практический вывод
   для бэкенда: если поиск по содержимому маркдаун-файлов когда-либо будет строиться на
   `porcelain.grep`, шаблоны с классами символов над кириллицей (и вообще над любыми не-ASCII
   символами) нужно либо избегать, либо разворачивать в явную альтернативу (`свекла|свёкла` вместо
   `св[ёе]кла`) до передачи в `grep`.

2. **Поиск коммитов по сообщению** (аналог `git log --grep`) — тоже нативно, через параметр
   `grep: str | None` у `porcelain.log()`
   ([`dulwich/porcelain/__init__.py#L2703-L2723`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L2703-L2723)).
   Проверено: `porcelain.log(repo, grep="свёкла", oneline=True)` находит ровно тот коммит, в
   сообщении которого встречается подстрока — см. вывод скрипта.

3. **Pickaxe** (`git log -S<строка>` — «в каких коммитах эта точная строка появилась или исчезла
   из содержимого файлов») — **нет никакой porcelain-функции**: полнотекстовый поиск по `porcelain.py`
   на `-S`/`pickaxe` не находит ничего. Реализуется руками через `Repo.get_walker()` (обход
   коммитов) + `dulwich.diff_tree.tree_changes()` (дифф деревьев родителя/потомка) + прямую проверку
   искомой байтовой строки в содержимом блоба до/после изменения — рабочий пример на 15 строк в
   [`examples/dulwich_search.py`](examples/dulwich_search.py), вывод:
   ```text
   === 3. hand-rolled pickaxe -- commits whose diff introduces b'\xd0\xba...' ===
   4d4a78a1f6  Fill in soup ingredients (свёкла)
   ```
   Для нашего бэкенда это означает: если понадобится «искать, когда конкретное значение поля
   появилось в истории», это отдельный написанный нами код поверх `get_walker`/`tree_changes`, а не
   готовая функция библиотеки — держать это в виду при оценке трудоёмкости фичи «поиск по истории».

## Транспорт: как определяется схема URL

Диспетчеризация URL → клиент-транспорт устроена в
[`get_transport_and_path()`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5609-L5643),
которая делегирует разбор схемы `_get_transport_and_path_from_url()`
([`dulwich/client.py#L5513-L5588`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5513-L5588)).
Она вызывается автоматически и из `porcelain.clone()`, и из `porcelain.push()`/`pull()` — прикладной
код почти никогда не обязан выбирать транспорт руками.

### Важная деталь: `ssh+git://` — не то же самое, что `git+ssh://`

Код в задаче на исследование написан как `"ssh+git//"` — если это буквальная схема (`ssh+git://`),
то **dulwich её не понимает**: распознаются только `git+ssh` и `ssh` (в этом порядке слов) —
```python
elif parsed.scheme in ("git+ssh", "ssh"):
    return SSHGitClient.from_parsedurl(...), parsed.path
```
([`dulwich/client.py#L5540-L5552`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5540-L5552)).
На любую нераспознанную схему `_get_transport_and_path_from_url` кидает `ValueError`, и вызывающая
сторона (`get_transport_and_path`) в этом случае просто пробует интерпретировать строку как локальный
путь/`scp`-style адрес (см. следующий подраздел) — то есть опечатка в схеме тихо не отправит запрос
по SSH, а либо провалится с ошибкой файловой системы, либо (что хуже) при совпадении с
`scp`-синтаксисом (`user@host:path`) может неожиданно попытаться пойти по SSH с другим разбором
адреса. **Для нашего конфига источника git-репозитория стоит нормализовать схему до `ssh://` или
`git+ssh://` на входе**, а не пропускать `ssh+git://` как есть.

### `ssh://` / `git+ssh://` — SSH

- Схема разбирается в `SSHGitClient.from_parsedurl(...)`. По умолчанию SSH-транспорт — это
  **`SubprocessSSHVendor`**
  ([`dulwich/client.py#L3731-L3789`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3731-L3789)),
  который буквально шеллится в системный бинарь `ssh` (`subprocess.Popen(["ssh", "-x", ..., host,
  command])`) — то есть использует те же ключи, agent, `~/.ssh/config`, что и обычный `git` в
  терминале. Настраивается через `key_filename`, `ssh_command`/переменные окружения
  `GIT_SSH_COMMAND`/`GIT_SSH` (dulwich явно их читает — комментарий на
  [`dulwich/client.py#L3938`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3938)),
  или порт/имя пользователя из самого URL.
  `get_ssh_vendor: Callable[[], SSHVendor] = SubprocessSSHVendor` — это модульная переменная
  ([`dulwich/client.py#L3881`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3881)),
  которую можно переопределить самим, если нужен другой вендор.
  `paramiko` **не подключается автоматически**, даже если он установлен: он живёт в
  [`contrib/paramiko_vendor.py`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/contrib/paramiko_vendor.py)
  и требует явно `dulwich.client.get_ssh_vendor = ParamikoSSHVendor` (или аналогично) в коде
  приложения — то есть выбор "subprocess-`ssh` vs paramiko" целиком на стороне вызывающего.
- **Проверено на реальном локальном OpenSSH-сервере** (не мок и не paramiko-заглушка): поднят
  `sshd` в user-mode на отдельном порту с ключевой аутентификацией
  (`sshd_config`: `PasswordAuthentication no`, `PubkeyAuthentication yes`, свой `HostKey`,
  `AuthorizedKeysFile`), выполнены настоящие `porcelain.clone(url, ..., ssh_command=...)` и
  `porcelain.push(work, url, "master", ssh_command=...)` против bare-репозитория за этим sshd,
  результат подтверждён обычным `git log`/`git show` на bare-репозитории:
  ```text
  cloned ssh://dev@127.0.0.1:2299/tmp/research/sshtest/remote2.git -> ssh-clone
  pushed back over ssh://
  ---verify---
  9d565fc probe commit via ssh
  0121178 seed commit
  ```
  Параметризованная версия этого скрипта — [`examples/dulwich_ssh_remote.py`](examples/dulwich_ssh_remote.py)
  (принимает URL и путь к identity-файлу как аргументы, чтобы можно было прогнать против любого
  реального SSH-хоста, не только против одноразового тестового `sshd`).

### `https://` — HTTP(S)

- Класс `HttpGitClient` — алиас на `Urllib3HttpGitClient`
  ([`dulwich/client.py`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py),
  экспортируется в `__all__` вместе с базовым `AbstractHttpGitClient`
  на [`#L49`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L49)
  и [`#L71`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L71)),
  построен на `urllib3.PoolManager` (можно передать свой через `pool_manager=`).
  `AbstractHttpGitClient.__init__` принимает `username`/`password` как обычные kwargs
  ([`dulwich/client.py#L4529-L4560`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L4529-L4560)).
- Учётные данные можно **встроить прямо в URL** (`https://<user>:<token>@<host>/repo.git`) — метод
  `from_parsedurl()` явно достаёт `parsedurl.username`/`.password`, снимает URL-кодирование
  (`unquote`) и вырезает их из итогового `base_url`, при этом **явные kwargs `username=`/`password=`
  всегда имеют приоритет над тем, что было в самой строке URL**
  ([`dulwich/client.py#L5197-L5206`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5197-L5206)).
  Для GitHub/GitLab это ровно тот способ, которым передаётся personal access token
  (`https://x-access-token:<TOKEN>@github.com/org/repo.git` или просто `username=<TOKEN>`, в
  зависимости от провайдера) — dulwich не делает здесь ничего специфичного под конкретный хостинг,
  просто честно поддерживает Basic Auth поверх HTTP(S).
- Реально протестировано в [`examples/dulwich_shallow_clone.py`](examples/dulwich_shallow_clone.py) —
  клон публичного HTTPS-репозитория `github.com/git-fixtures/basic` без какой-либо аутентификации
  (публичный репозиторий), плюс отдельно замечена и описана выше особенность shallow-клона по HTTPS
  на репозитории с гигантской форк-сетью.

### Локальный путь

- Если строка не распознаётся ни как URL со схемой, ни как `scp`-style адрес (`user@host:path`),
  `get_transport_and_path` считает её локальным путём и возвращает `default_local_git_client_cls`
  (алиас на `LocalGitClient`,
  [`dulwich/client.py#L3683`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3683)) —
  см. ветвление на
  [`dulwich/client.py#L5681-L5711`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5681-L5711).
  `LocalGitClient` открывает репозиторий напрямую как объект `Repo` в том же процессе — без сети и
  без подпроцесса.
  **Аккуратность**: `parse_rsync_url()` (используемый на этой развилке) означает, что путь вида
  `user@host:path/to/repo.git` (без явной схемы, классический "SSH shorthand" git) **тоже** уйдёт по
  SSH, а не будет ошибочно принят за локальный путь с буквой `@` в имени — то есть просто голый путь
  без `:` и `@` — это единственный случай, который реально становится `LocalGitClient`.
- Прямой пример из `porcelain.clone()`: если `source` — уже открытый объект `Repo` (не строка), клон
  всегда идёт через `LocalGitClient` без похода в `get_transport_and_path` вообще
  ([`dulwich/porcelain/__init__.py#L1907-L1912`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L1907-L1912)) —
  удобно для тестов и для внутренних операций типа "скопировать один локальный репозиторий в другой
  на той же машине" без прохода через диспетчер URL.
- Проверено локальным bare-репозиторием и в скрипте на shallow-клон, и в скрипте на commit+push (оба
  выше) — оба варианта отрабатывают идентично соответствующим сетевым транспортам с точки зрения
  публичного API `porcelain`.

## Типизация

- `dulwich/py.typed` присутствует — пакет заявляет полную типизацию (PEP 561).
- Аннотации в реально прочитанном коде (`porcelain/__init__.py`, `client.py`) — современный стиль
  (`str | bytes | None`, `Sequence[...]`, явные `TypedDict`/`Protocol` в смежных модулях), сигнатуры
  публичных porcelain-функций полностью аннотированы, включая перегруженные варианты входа
  (`str | bytes | Repo` для `source` в `clone()`).
- `dev`-extra включает `mypy==2.3.1` как часть CI/pre-commit процесса самого проекта
  ([`pyproject.toml#L42-L47`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/pyproject.toml#L42-L47)) —
  типизация гейтящая для самого dulwich, не только декларативная.

## Ссылки на исходный код

- `porcelain.clone` (сигнатура, `depth`, ветвление `Repo`/строка): [`dulwich/porcelain/__init__.py#L1823-L1958`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L1823-L1958)
- `porcelain.commit`: [`dulwich/porcelain/__init__.py#L1405-L1443`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L1405-L1443)
- `porcelain.push`: [`dulwich/porcelain/__init__.py#L3468-L3511`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L3468-L3511)
- `porcelain.log` (параметр `grep`): [`dulwich/porcelain/__init__.py#L2703-L2723`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L2703-L2723)
- `porcelain.grep` (и байтовый `re.compile`, источник Cyrillic-гочи): [`dulwich/porcelain/__init__.py#L4249-L4284`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/porcelain/__init__.py#L4249-L4284)
- `get_transport_and_path` / диспетчер схем: [`dulwich/client.py#L5513-L5643`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5513-L5643)
- Ветвление на локальный путь / `scp`-style SSH: [`dulwich/client.py#L5665-L5712`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5665-L5712)
- `SSHVendor`/`SubprocessSSHVendor`: [`dulwich/client.py#L3686-L3789`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3686-L3789)
- `get_ssh_vendor` default: [`dulwich/client.py#L3881`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3881)
- `paramiko`-вендор (opt-in, contrib): [`contrib/paramiko_vendor.py`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/contrib/paramiko_vendor.py)
- `AbstractHttpGitClient.__init__` (username/password): [`dulwich/client.py#L4529-L4560`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L4529-L4560)
- HTTP `from_parsedurl` (извлечение credentials из URL): [`dulwich/client.py#L5167-L5222`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L5167-L5222)
- `default_local_git_client_cls = LocalGitClient`: [`dulwich/client.py#L3683`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L3683)
- Depth → shallow-capability проверка на стороне сервера: [`dulwich/client.py#L941-L955`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/dulwich/client.py#L941-L955)
- `pyproject.toml` (зависимости/extras/лицензия): [`pyproject.toml`](https://github.com/jelmer/dulwich/blob/b84b2ad43a5754054d812fa035b5fdcc68df4c29/pyproject.toml)
- Наши скрипты: [`examples/dulwich_shallow_clone.py`](examples/dulwich_shallow_clone.py), [`examples/dulwich_commit_push.py`](examples/dulwich_commit_push.py), [`examples/dulwich_search.py`](examples/dulwich_search.py), [`examples/dulwich_ssh_remote.py`](examples/dulwich_ssh_remote.py)
