# GitPython

Репозиторий: <https://github.com/gitpython-developers/GitPython>
Исследованная версия: `3.1.62`, коммит
[`db47516dac750c5968b8f6d388b18712c355df50`](https://github.com/gitpython-developers/GitPython/tree/db47516dac750c5968b8f6d388b18712c355df50)
(аннотированный тег `3.1.62` резолвится в этот коммит).
Документация: <https://gitpython.readthedocs.io/> (исходники — `doc/` в самом репозитории).

## Суть

GitPython — питоновская обёртка **вокруг системного бинаря `git`**, а не самостоятельная
реализация git-протокола. Ключевой класс `Git`
([`git/cmd.py#L616`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L616))
— это динамический прокси: любой доступ к атрибуту превращается в вызов `git <атрибут-с-подчёркиваниями-на-дефисы>`
через `subprocess`
([`Git.__getattr__`, `git/cmd.py#L1107-L1116`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1107-L1116)):

```python
def __getattr__(self, name: str) -> Any:
    if name.startswith("_"):
        return super().__getattribute__(name)
    return lambda *args, **kwargs: self._call_process(name, *args, **kwargs)
```

Это принципиально отличает GitPython от **dulwich** (см.
[`dulwich.md`](dulwich.md)): dulwich реализует git-протокол на чистом Python (плюс опциональные
C-расширения) и не требует установленного `git`, GitPython требует. Взамен GitPython бесплатно
получает **100% совместимость поведения** с реальным git (в т.ч. все его сообщения об ошибках,
хуки, `.gitconfig`, credential helpers, `known_hosts`) — то, что dulwich должен реализовывать
и поддерживать сам.

Высокоуровневый слой (`Repo`, `IndexFile`, `Remote`, `Commit`, `Tree`, `Blob`) читает объекты git
напрямую через `gitdb`/`smmap` (без вызова `git` под капотом для операций чтения), а
операции, которые меняют состояние репозитория (`clone`, `push`, `pull`, `fetch`, `checkout`) —
всегда идут через реальный бинарь `git` посредством класса `Git`. Таким образом GitPython —
гибрид: «читаем сами, изменяем через настоящий git».

## Зависимости и поддержка сообществом

- Обязательные рантайм-зависимости — [`gitdb`](https://github.com/gitpython-developers/gitdb)
  (чтение git-объектов) и, транзитивно через него,
  [`smmap`](https://github.com/gitpython-developers/smmap) (sliding memory-mapped buffer). В
  исследованном окружении установились `gitdb==4.0.12`, `smmap==5.0.3`.
- `python_requires = ">=3.7"`
  ([`setup.py#L77`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/setup.py#L77))
  — заметно ниже, чем `requires-python = ">=3.12"` этого проекта, конфликта нет.
- **Жёсткая внешняя зависимость — установленный бинарь `git`** (в исследованном окружении —
  `git version 2.39.5`). Это не `pip`-зависимость и не отражена в метаданных пакета, но без неё
  GitPython не работает вообще — любой вызов `Repo.clone_from`/`push`/`pull`, а на деле и
  большинство операций записи, завершится `GitCommandNotFound`.
- Лицензия — BSD-3-Clause.
- GitHub: 5187 ★, 1000 форков, 7 открытых issues, 99 watchers, создан в 2010 году, последний push
  — 2026-09-27 (снимок статистики — 2026-09-27, то есть репозиторий активен прямо сейчас).
  Возраст и число форков заметно больше, чем у dulwich (детали — в `dulwich.md`) — GitPython
  дольше и шире используется как «стандартный» способ дёргать git из Python-кода в проде.
- `pyproject.toml` включает секцию `[tool.mypy]` со строгими флагами
  (`disallow_untyped_defs`, `warn_unreachable`, ...) и отдельно `[tool.basedpyright]`
  ([`pyproject.toml#L20-L45`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/pyproject.toml#L20-L45)) —
  типизация проверяется в CI, а не декларативна для вида.

## Отслеживание удалённого репозитория в рантайме

Because `Git` просто передаёт URL строкой в `git clone`/`git push`/`git fetch`, **GitPython сам
не реализует никакой протокольной логики по схемам** — вся обработка `ssh://`, `https://`,
локального пути делегируется установленному `git`, и то, что умеет система, то и работает.
GitPython добавляет вокруг этого лишь: (а) удобный Python-API (`Repo.clone_from`, `remote.push()`),
(б) явный контроль переменных окружения процесса `git`, (в) защиту от «небезопасных» URL-схем
git remote helpers.

### `path/to/local/repo`

Тривиальный случай — прямой путь к директории на диске (или к bare-репозиторию). Работает без
какой-либо дополнительной настройки: `Repo.clone_from("/path/to/local/repo", dest)`.

**Важная граничная деталь, подтверждённая живым запуском** (не гипотеза): при клонировании из
**обычного файлового пути** (не URL) сам git **игнорирует `--depth`** и уходит в свой
быстрый локальный режим клонирования (хардлинки объектов), печатая предупреждение
`warning: --depth is ignored in local clones; use file:// instead.` — воспроизведено буквально:

```
$ git clone --depth 1 origin shallow_plaingit
Cloning into 'shallow_plaingit'...
warning: --depth is ignored in local clones; use file:// instead.
done.
$ git -C shallow_plaingit rev-list --count HEAD
5
```

Тот же вызов через `Repo.clone_from(origin_path, dest, depth=1)` дал идентичный результат —
**5 коммитов, не 1** — потому что GitPython ничего не меняет в этом поведении, он просто зовёт
`git clone`. Чтобы реально получить частичную историю, нужно явно использовать `file://`-URL
(см. ниже) — **это не баг GitPython, это поведение самого git**, и об этом нужно явно помнить в
спецификации бэкенда: если ссылка на git из конфигурации ORM — просто путь без схемы, а
бэкенду нужен честный shallow-чекаут, путь придётся either оборачивать в `file://`, either
принять полный клон для локальных путей как компромисс (что для локального пути почти бесплатно
за счёт хардлинков).

### `file://` / `https://` — реальный shallow-чекаут только текущего состояния

С реальным transport-URL (`file://`, `https://`, `ssh://`) `--depth` работает как ожидается.
Живой прогон (полный код — [`examples/gitpython_shallow_clone.py`](examples/gitpython_shallow_clone.py)):

```
origin history length: 5
clone_from(plain/local/path, depth=1) -> commit count: 5 (git silently ignores --depth for local paths; use file:// to force real transport)
clone_from(file://..., depth=1) -> commit count: 1
.git/shallow exists: True
.git/shallow content: f18d2bc63f7b6b37c69463b7cd7ed0d203f57626
plain `git rev-list --count HEAD` confirms: 1
HTTPS shallow clone -> commit count: 1 shallow marker present: True
```

Последняя строка — реальный `Repo.clone_from("https://github.com/octocat/Hello-World.git", path, depth=1)`
против настоящего публичного репозитория на GitHub (заняло ≈3.2 сек в исследовательской
песочнице), подтверждающий, что HTTPS shallow-клон работает end-to-end без какой-либо
дополнительной настройки — сертификаты и т. п. берутся системными средствами `git`/`curl`,
GitPython тут не вмешивается.

Сигнатура `Repo._clone`/`clone_from`
([`git/repo/base.py#L1498-L1586`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/repo/base.py#L1498-L1586),
[`clone_from`, `#L1647-L1705`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/repo/base.py#L1647-L1705))
показывает, что `**kwargs` передаются в `git.clone(...)` буквально как флаги командной строки
(`transform_kwargs`/`transform_kwarg`, тот же механизм, что и для произвольных вызовов через
`Git.__getattr__`) — то есть `depth=1` превращается в `--depth 1`, `single_branch=True` — в
`--single-branch`, и любой другой флаг `git-clone(1)` доступен так же по имени без явного
объявления в Python-коде GitPython. Единственная защита — `Git.check_unsafe_protocols`
([`git/cmd.py#L945-L960`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L945-L960)),
которая по умолчанию **отклоняет** protocol-схемы вида `ext::` (remote helpers, которые могут
запускать произвольную команду — см. `git-remote-ext(1)`); чтобы разрешить их, нужно явно
передать `allow_unsafe_protocols=True`. Обычные `ssh://`/`https://`/`git://`/локальные пути этой
проверкой не блокируются.

### `ssh://` — реальный проверенный прогон

**Важное замечание по терминологии из задания:** git не знает схемы `ssh+git://` — эта форма
(`<vcs>+<transport>://`) — конвенция инструментов вроде `pip` (`git+ssh://...`) или SQLAlchemy
(`dialect+driver://...`), не самого git. У git есть только `ssh://[user@]host[:port]/path` (или
scp-подобная форма `user@host:path` без схемы вообще) — см.
[`git-clone(1)#URLS`](https://git-scm.com/docs/git-clone#URLS). Если наш ORM-бэкенд принимает
строку конфигурации в форме `ssh+git://...` как самостоятельный DSN, её нужно **разбирать и
приводить к нормальному `ssh://`-URL самостоятельно** перед передачей в GitPython/dulwich — ни
одна из двух библиотек не понимает `+`-суффиксы схем сама по себе.

Поднят настоящий непривилегированный `sshd` в песочнице (порт 2222, свой хостовый ключ,
`authorized_keys` с ключом клиента, без `sudo`) и через него сделаны настоящий shallow-клон и
push GitPython-ом — не гипотеза, реальный прогон:

```
$ python3 - <<'EOF'
from git import Repo
env = {"GIT_SSH_COMMAND": "ssh -i clientkey -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null",
       "GIT_TERMINAL_PROMPT": "0"}
r = Repo.clone_from("ssh://dev@127.0.0.1:2222/.../remote.git", "ssh_clone", depth=1, env=env)
print(len(list(r.iter_commits())))                              # -> 1
print((Path("ssh_clone") / ".git" / "shallow").exists())        # -> True
... commit a file, then:
push_info = r.remote(name="origin").push()
EOF

$ git --git-dir=remote.git log --oneline -3
0ace1b1 Pushed via ssh:// transport (GitPython + GIT_SSH_COMMAND)
b7e1440 Initial commit via GitPython
```

Ключевые практические рычаги для headless-бэкенда (без интерактивного терминала):

- **`env=` в `Repo.clone_from(..., env=...)`**
  ([`clone_from`, `#L1647-L1694`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/repo/base.py#L1647-L1694))
  или `Git.update_environment(**kwargs)`/контекстный менеджер `Git.custom_environment(**kwargs)`
  ([`git/cmd.py#L1593-L1622`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1593)) —
  единственный API-уровневый способ повлиять на переменные окружения подпроцесса `git`.
- **`GIT_SSH_COMMAND`** — переопределяет, каким образом git запускает `ssh` (путь к приватному
  ключу, `-o StrictHostKeyChecking=...`, нестандартный порт) — именно так, а не через отдельный
  Python-параметр, потому что вся ssh-логика — снаружи GitPython, внутри системного `ssh`.
- **`GIT_TERMINAL_PROMPT=0`** — обязательный флаг для headless-сервиса: без него `git`,
  наткнувшись на неверный ключ/недоверенный хост/запрос пароля, **зависнет**, ожидая ввод с
  терминала, которого нет, а не сразу вернёт ошибку. Дополнительно (не проверялось живым
  запуском, задокументировано по `git-config(1)`) для `https://` тот же эффект даёт
  `GIT_ASKPASS=/bin/false` или `core.askPass`, если нужно гарантированно не ждать пароль на
  HTTPS-стороне.
- Для `https://` с токеном — обычная git-практика: токен либо в URL
  (`https://x-access-token:<token>@host/path`, тогда GitPython его не увидит, а вот сам git —
  да), либо через `credential.helper`; сам GitPython никакого специального API для credentials
  не предоставляет ровно потому, что делегирует это системному git.

## Коммит и push

Двухшаговый API, отдельный от слоя `Git`-прокси: `IndexFile.add()`
([`git/index/base.py#L796`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/index/base.py#L796))
регистрирует пути в staging area (записывает реальный git index-файл через тот же `git
update-index`/низкоуровневые операции), `IndexFile.commit()`
([`#L1171`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/index/base.py#L1171))
создаёт объект коммита, `Remote.push()`
([`git/remote.py#L1144`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/remote.py#L1144))
зовёt `git push`. Полный рабочий прогон с проверкой на стороне bare-репозитория —
[`examples/gitpython_commit_push_search.py`](examples/gitpython_commit_push_search.py), вывод:

```
committed: b7e1440e57 Initial commit via GitPython
push summary: [new branch]
bare remote log (proves the push landed): b7e1440 Initial commit via GitPython
```

## Поиск (опционально)

Поскольку `repo.git.<команда>(...)` — произвольный вызов настоящего `git`
(`Git.__getattr__`/`_call_process`, см. «Суть» выше), «поиск» в GitPython — это не отдельная
фича, а просто вызов реальных git-подкоманд поиска через тот же прокси:

- **Поиск по сообщениям коммитов**: `repo.git.log("--oneline", "--grep=config")`.
- **Поиск по содержимому истории (pickaxe)**: `repo.git.log("--oneline", "-S", "<term>")` —
  находит коммиты, где число вхождений строки `<term>` изменилось (добавили/убрали).
- **Поиск по текущему рабочему дереву**: `repo.git.grep("<term>")`.

Живой прогон ([`examples/gitpython_commit_push_search.py`](examples/gitpython_commit_push_search.py)):

```
=== search: commit message (`git log --grep`) ===
37c4e41 Fix typo in config
a9f3aa3 Add config section

=== search: content history / pickaxe (`git log -p -S`) ===
c818f47 Unrelated commit
37c4e41 Fix typo in config

=== search: working tree content (`git grep`) ===
config.yaml:unrelated change
```

**Практическая ловушка, пойманная тем же прогоном**: `git grep`/`git log --grep` возвращают код
выхода **1** (не 0), когда совпадений нет — это нормальный, документированный git-контракт
(«нашли 0» — не ошибка), но GitPython по умолчанию (`with_exceptions=True`) превращает **любой**
ненулевой код выхода в `GitCommandError`:

```
=== gotcha: `git grep` with no match raises GitCommandError (exit 1) ===
raised GitCommandError, status=1
with with_exceptions=False instead: status = 1 stdout = ''
```

То есть любой код, который использует `repo.git.grep(...)`/`repo.git.log("--grep=...")` как
"поиск, который иногда ничего не находит", обязан либо оборачивать вызов в `try/except
GitCommandError`, либо передавать `with_exceptions=False, with_extended_output=True` и проверять
код выхода вручную — иначе "ничего не найдено" будет неотличимо от настоящей ошибки git.

Это самое заметное практическое отличие от **dulwich**: у dulwich нет обёртки над `git grep`
вообще (`porcelain` не предоставляет ни pickaxe, ни full-text поиск по рабочему дереву — только
то, что можно построить самому на объектной модели), поэтому если библиотека выбирается именно
за счёт «поиск как опция» из коробки, GitPython предоставляет его почти бесплатно (просто
называя реальные git-подкоманды), а на dulwich его придётся писать самостоятельно (детали — в
[`dulwich.md`](dulwich.md), раздел «Поиск»).

## Ссылки на исходный код

- Динамический прокси команд: [`git/cmd.py#L1107-L1116`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1107-L1116),
  [`_call_process`, `#L1713-L1789`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1713)
- Трансформация kwargs в CLI-флаги: [`git/cmd.py#L1656-L1666`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1656-L1666)
- Управление окружением подпроцесса (`GIT_SSH_COMMAND` и т. п.): [`git/cmd.py#L1593-L1622`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L1593)
- Защита от небезопасных протоколов/опций: [`git/cmd.py#L945-L960`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/cmd.py#L945-L960)
- `Repo._clone`/`clone`/`clone_from`: [`git/repo/base.py#L1498-L1705`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/repo/base.py#L1498-L1705)
- `IndexFile.add`/`commit`: [`git/index/base.py#L796`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/index/base.py#L796),
  [`#L1171`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/index/base.py#L1171)
- `Remote.push`: [`git/remote.py#L1144`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/git/remote.py#L1144)
- `python_requires`: [`setup.py#L77`](https://github.com/gitpython-developers/GitPython/blob/db47516dac750c5968b8f6d388b18712c355df50/setup.py#L77)
- Наши примеры: [`examples/gitpython_shallow_clone.py`](examples/gitpython_shallow_clone.py),
  [`examples/gitpython_commit_push_search.py`](examples/gitpython_commit_push_search.py)
