# Минимальный git-хост для тестов (SSH, HTTP, HTTPS)

## Суть

Бэкенд работает с удалённым репозиторием через dulwich по `ssh://`, scp-форме, `http://` и
`https://` ([CONN-001](../../spec/02-connection.md#conn-001)). Локальные bare-репозитории
проверяют только `LocalGitClient`; сетевые клиенты dulwich (`SSHGitClient`,
`Urllib3HttpGitClient`) ведут себя иначе: другие версии протокола, аутентификация, TLS. Чтобы
проверять их в тест-сьюте, нужен git-хост, который поднимается одной командой, работает без
внешней сети и позволяет создать чистый репозиторий на каждый тест.

Проверено 2026-11-29: Alpine 3.24, git 2.54.1, OpenSSH 10.x, lighttpd 1.4.85, dulwich 1.2.22,
docker compose v5.8.1 поверх rootless Podman 4.9.3.

## Ключевые принципы

- **Берём стандартные серверные части git, а не готовый хостинг.** Smart HTTP —
  `git http-backend` за веб-сервером, SSH — `sshd` с пользователем, у которого login shell —
  `git-shell`. Создание репозитория — команда `git-shell`. Весь хост — один небольшой образ
  Alpine без конфигурации через API.
- **Не берём Gitea/Forgejo/Soft Serve/gitolite.** Они дают SSH и HTTPS, но требуют
  первоначальной настройки (администратор, токены, ключи через API или конфиг-репозиторий) и
  тяжелее; их возможности (веб-интерфейс, права, вебхуки) тестам не нужны. На практике не
  запускались — отказ сделан по объёму настройки.
- **Секреты генерирует контейнер при старте**: ключ хоста SSH, клиентский ключ, CA и
  сертификат сервера, пароль и токен. Клиентская часть выгружается `docker compose cp` — без
  bind-mount, поэтому работает и с rootless Podman, и с удалённым docker-демоном (файлы
  создаются от имени пользователя CLI).
- **Порты публикуются на случайные порты `127.0.0.1`** (`"127.0.0.1::22"`) и читаются
  `docker compose port`: нет конфликтов с занятыми портами, параллельные проекты не мешают.

## Выдержки из документации

### git-http-backend: push только для аутентифицированных

[`Documentation/git-http-backend.adoc#L52-L57`](https://github.com/git/git/blob/9291f4cfbfb53956ddd8a041acab08be2b2d62f4/Documentation/git-http-backend.adoc#L52-L57)
(git v2.54.1):

> http.receivepack: This serves 'git send-pack' clients, allowing push. It is disabled by
> default for anonymous users, and enabled by default for users authenticated by the web
> server.

То есть достаточно, чтобы веб-сервер выставил `REMOTE_USER` (Basic auth): `http.receivepack`
в репозиториях настраивать не нужно. Репозитории без файла `git-daemon-export-ok` отдаются,
если задан `GIT_HTTP_EXPORT_ALL`.

Пример для lighttpd —
[`#L211-L224`](https://github.com/git/git/blob/9291f4cfbfb53956ddd8a041acab08be2b2d62f4/Documentation/git-http-backend.adoc#L211-L224):

```
alias.url += ( "/git" => "/usr/lib/git-core/git-http-backend" )
$HTTP["url"] =~ "^/git" {
	cgi.assign = ("" => "")
	setenv.add-environment = (
		"GIT_PROJECT_ROOT" => "/var/www/git",
		"GIT_HTTP_EXPORT_ALL" => ""
	)
}
```

lighttpd выбран вместо nginx: CGI встроен (`mod_cgi`), FastCGI-обёртка (`fcgiwrap`) не нужна,
процесс один. В Alpine `git-http-backend` лежит в пакете `git-daemon`
(`/usr/libexec/git-core/git-http-backend`), `mod_auth` — в `lighttpd-mod_auth`; `mod_alias` и
`mod_setenv` встроены в lighttpd 1.4.85.

### git-shell: свои команды

[`Documentation/git-shell.adoc#L38-L41`](https://github.com/git/git/blob/9291f4cfbfb53956ddd8a041acab08be2b2d62f4/Documentation/git-shell.adoc#L38-L41):

> If a `~/git-shell-commands` directory is present, 'git shell' will also handle other,
> custom commands by running "`git-shell-commands/<command> <arguments>`" from the user's
> home directory.

Так тест создаёт репозиторий: `ssh git@host create-repo NAME [BRANCH]`. Других команд,
кроме `git-upload-pack`/`git-receive-pack`, у SSH-пользователя нет.

### OpenSSH: заблокированная учётная запись

`adduser -D` в Alpine ставит пароль `!`, а sshd без PAM отказывает таким пользователям —
[`auth.c#L108-L112`](https://github.com/openssh/openssh-portable/blob/d449e662b6b8b8cb20e852d8084c269af1c5e8f1/auth.c#L108-L112):

```c
if (!options.use_pam && platform_locked_account(pw)) {
	logit("User %.100s not allowed because account is locked",
```

Пароль `*` запрещает вход по паролю, но не блокирует вход по ключу.

### Протокол v2 по SSH требует переменной окружения

[`Documentation/gitprotocol-v2.adoc#L68-L74`](https://github.com/git/git/blob/9291f4cfbfb53956ddd8a041acab08be2b2d62f4/Documentation/gitprotocol-v2.adoc#L68-L74):

> When using either the ssh:// or file:// transport, the GIT_PROTOCOL environment variable
> must be set explicitly to include "version=2". The server may need to be configured to
> allow this environment variable to pass.

По умолчанию sshd не принимает `GIT_PROTOCOL` (`AcceptEnv`), поэтому по SSH разговор идёт на
протоколе v0. В v0 пустой репозиторий (и репозиторий, чей `HEAD` указывает на несуществующую
ветку) не сообщает, куда указывает `HEAD`; по HTTP dulwich говорит на v2 и получает
`unborn HEAD`.

## Что проверено на dulwich 1.2.22

- **Клонирование пустого репозитория по SSH падает.** `porcelain.clone()` без `branch` не
  может выбрать ветку и бросает `ValueError("neither origin_head nor branch are provided")` —
  [`dulwich/refs.py#L1796-L1827`](https://github.com/jelmer/dulwich/blob/d2d103680a7463ed7334c51f9a2a7de82283cdf1/dulwich/refs.py#L1796-L1827).
  По HTTPS тот же пустой репозиторий клонируется. Обход — пустой `Repo.init()`, `remote.origin`
  в конфиге и `porcelain.fetch()`: fetch ветку не выбирает, выбор остаётся вызывающему.
- **Свой CA для HTTPS** — git-конфиг `http.sslCAInfo` (и `http.sslVerify`), dulwich читает его
  для каждого URL —
  [`dulwich/client.py#L4440-L4460`](https://github.com/jelmer/dulwich/blob/d2d103680a7463ed7334c51f9a2a7de82283cdf1/dulwich/client.py#L4440-L4460).
  Конфиг берётся из стека git (`StackedConfig.default()` для clone, `repo.get_config_stack()`
  для fetch/push), в том числе из файла `GIT_CONFIG_GLOBAL` —
  [`dulwich/config.py#L1585-L1600`](https://github.com/jelmer/dulwich/blob/d2d103680a7463ed7334c51f9a2a7de82283cdf1/dulwich/config.py#L1585-L1600).
  Без CA клон падает с `SSLCertVerificationError` (проверка сертификата включена по умолчанию).
- **SSH-команда** — `GIT_SSH_COMMAND` (затем `GIT_SSH`, затем `core.sshCommand`), читается в
  porcelain —
  [`dulwich/porcelain/__init__.py#L729-L745`](https://github.com/jelmer/dulwich/blob/d2d103680a7463ed7334c51f9a2a7de82283cdf1/dulwich/porcelain/__init__.py#L729-L745).
  `GIT_SSH_COMMAND="ssh -F <config>"` задаёт ключ, `known_hosts`, порт и псевдоним хоста для
  scp-формы, не трогая `~/.ssh`.
- **Неверный пароль** — `HTTPUnauthorized("No valid credentials provided")`, URL в текст
  исключения не попадает —
  [`dulwich/client.py#L297-L309`](https://github.com/jelmer/dulwich/blob/d2d103680a7463ed7334c51f9a2a7de82283cdf1/dulwich/client.py#L297-L309).
  Ошибки SSH (`Permission denied`, `Host key verification failed`, «does not appear to be a git
  repository») приходят как `HangupException` с stderr ssh.

## sshd под параллельными тестами

Тесты pytest-xdist открывают десятки SSH-соединений одновременно, и все они приходят с одного
адреса — шлюза сети контейнера. С настройками по умолчанию sshd рвёт их случайным образом
(в журнале — `drop connection #11 ... Maxstartups`):

- `MaxStartups` по умолчанию `10:30:100`: после 10 неаутентифицированных соединений sshd
  отбрасывает 30% новых —
  [`sshd_config.5#L1425-L1437`](https://github.com/openssh/openssh-portable/blob/d449e662b6b8b8cb20e852d8084c269af1c5e8f1/sshd_config.5#L1425-L1437);
- `PerSourcePenalties` (OpenSSH 9.8+) временно блокирует адрес, с которого были неудачные входы,
  а тесты ошибок транспорта делают их намеренно —
  [`sshd_config.5#L1647-L1660`](https://github.com/openssh/openssh-portable/blob/d449e662b6b8b8cb20e852d8084c269af1c5e8f1/sshd_config.5#L1647-L1660).

В тестовом хосте `MaxStartups 500` и `PerSourcePenalties no`; после этого 23 теста хоста
стабильно проходят при `-n 14`.

## Окружение: healthcheck и Podman

`docker compose up --wait` ждёт статуса `healthy`. Rootless Podman без systemd не запускает
таймеры healthcheck: статус навсегда остаётся `starting` (проверено: `docker inspect` →
`"Status": "starting"`). Поэтому готовность хоста проверяет сам скрипт запуска (файл
`credentials.json` и открытые порты), а `HEALTHCHECK` в образе остаётся для Docker.

Ещё одна особенность Podman: `docker compose up -d` для уже работающего контейнера
перезапускает его (меняется `State.StartedAt`), а при перезапуске случайные порты
публикуются заново. Скрипт запуска не вызывает `up`, если работает контейнер из образа с тем
же тегом — хэшем файлов `docker/git-server/`.

## Ссылки на исходный код

- git: <https://github.com/git/git/tree/9291f4cfbfb53956ddd8a041acab08be2b2d62f4> (v2.54.1).
- dulwich: <https://github.com/jelmer/dulwich/tree/d2d103680a7463ed7334c51f9a2a7de82283cdf1>
  (dulwich-1.2.22).
- OpenSSH portable:
  <https://github.com/openssh/openssh-portable/tree/d449e662b6b8b8cb20e852d8084c269af1c5e8f1>
  (V_10_6_P2).
- Реализация в проекте: [`docker/git-server/`](../../../docker/git-server/),
  [`compose.yaml`](../../../compose.yaml), [`tests/git_server.py`](../../../tests/git_server.py).
