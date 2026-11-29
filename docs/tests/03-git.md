# 03. Git-репозиторий

Покрываемые требования: GIT-001 … GIT-010, CONN-006, TX-001, TX-004, TX-005, TX-007.
Тесты работают с временными bare-репозиториями и несколькими клонами — «другими процессами».

```gherkin
Сценарий: Первая запись в пустой удалённый репозиторий
  Покрывает: GIT-001, GIT-004, GIT-005
  Дано пустой bare-репозиторий
  Когда создаётся одна запись в autocommit
  Тогда на удалённой стороне ветка HEAD (master) с одним коммитом "create testapp_tag/a"
  И в клоне есть testapp_tag/a.md и .iwe/config.toml
  Тест: tests/backend/test_git.py::test_first_write_to_empty_remote_creates_the_branch

Сценарий: Второй клон видит отправленные строки
  Покрывает: GIT-001, GIT-005
  Тест: tests/backend/test_git.py::test_another_clone_sees_pushed_rows

Сценарий: Чтение ходит в сеть не чаще FETCH_INTERVAL
  Покрывает: GIT-003, GIT-010
  Дано читатель с FETCH_INTERVAL = 3600
  Когда другой клон отправляет запись
  Тогда читатель её не видит, пока не вызван fetch(); fetch() возвращает True, повторный — False
  И читатель с FETCH_INTERVAL = 0 видит запись сразу
  Тест: tests/backend/test_git.py::test_reads_fetch_at_most_every_interval

Сценарий: Запись всегда начинается с fetch
  Покрывает: GIT-003
  Дано второй клон с FETCH_INTERVAL = None
  Когда первый клон отправил запись, а второй пишет свою
  Тогда второй сначала получает чужую запись, его push — fast-forward
  Тест: tests/backend/test_git.py::test_writes_always_fetch_first

Сценарий: Транзакция — один коммит, откат — ни одного
  Покрывает: TX-001, TX-004, TX-007, GIT-004
  Тест: tests/backend/test_git.py::test_transaction_is_one_commit_and_rollback_none

Сценарий: Откат к точке сохранения восстанавливает файлы
  Покрывает: TX-005, GIT-008
  Тест: tests/backend/test_git.py::test_savepoint_rollback_restores_files

Сценарий: Отклонённый push откатывает транзакцию
  Покрывает: GIT-005, TX-006
  Дано транзакция записала строку, затем другой клон отправил свою
  Когда транзакция фиксируется
  Тогда OperationalError "rejected", рабочее дерево возвращается к состоянию до транзакции
  И после fetch() повтор операции проходит
  Тест: tests/backend/test_git.py::test_rejected_push_rolls_the_transaction_back

Сценарий: fetch() внутри транзакции с изменениями запрещён
  Покрывает: GIT-010
  Тест: tests/backend/test_git.py::test_fetch_inside_a_dirty_transaction_is_refused

Сценарий: PUSH=False оставляет коммиты локальными
  Покрывает: CONN-002, GIT-005
  Тест: tests/backend/test_git.py::test_push_false_keeps_commits_local

Сценарий: Чужой каталог на месте клона не трогается
  Покрывает: GIT-002
  Тогда клон с другим origin и каталог без git — ImproperlyConfigured
  Тест: tests/backend/test_git.py::test_existing_directory_that_is_not_a_clone_is_refused

Сценарий: Push в выгруженную ветку рабочего репозитория запрещён
  Покрывает: CONN-006
  Тест: tests/backend/test_git.py::test_pushing_to_a_checked_out_branch_is_refused

Сценарий: Опция BRANCH
  Покрывает: CONN-002, GIT-001
  Тогда запись идёт в указанную ветку; несуществующая ветка непустого репозитория — ImproperlyConfigured
  Тест: tests/backend/test_git.py::test_existing_branch_option

Сценарий: dulwich ничего не печатает
  Покрывает: GIT-009
  Тест: tests/backend/test_git.py::test_dulwich_does_not_print

Сценарий: Недоступный удалённый репозиторий
  Покрывает: GIT-001
  Тогда OperationalError, полусозданный клон не остаётся
  Тест: tests/backend/test_git.py::test_unreachable_remote_is_an_operational_error
```

## Удалённый git-хост (SSH, HTTP, HTTPS)

Покрываемые требования: CONN-001, CONN-002, CONN-005, GIT-001, GIT-003, GIT-005, TST-008.
Тесты работают с git-хостом из `compose.yaml` ([TST-008](../spec/11-testing.md#tst-008)):
каждый тест создаёт новый репозиторий командой `create-repo`. Транспорты: `https` (пароль),
`https` (токен `x-access-token`), `http`, `ssh://`, `git+ssh://`, scp-форма через псевдоним
хоста из `ssh_config`.

```gherkin
Сценарий: Клонирование пустого репозитория, push и fetch по каждому транспорту
  Покрывает: CONN-001, CONN-005, GIT-001, GIT-003, GIT-005
  Дано пустой репозиторий на хосте с HEAD на main
  Когда первый клон пишет строку "a", а второй клон (созданный после) — строку "b"
  Тогда второй клон видит "a", первый после fetch() видит "a" и "b"
  И рабочая ветка обоих — main
  Тест: tests/backend/test_remote.py::test_clone_push_and_fetch

Сценарий: HEAD удалённого репозитория указывает на несуществующую ветку
  Покрывает: CONN-002, GIT-001
  Дано пустой репозиторий с HEAD на trunk
  Когда клон пишет строку
  Тогда создаётся ветка main (для нелокального пустого репозитория)
  И следующий клон выбирает main — единственную ветку, хотя HEAD указывает на trunk
  И BRANCH, которого нет в непустом репозитории, — ImproperlyConfigured со списком веток
  Тест: tests/backend/test_remote.py::test_remote_head_on_a_missing_branch

Сценарий: Опция BRANCH по сети
  Покрывает: CONN-002, GIT-001, GIT-005
  Дано пустой репозиторий
  Когда клон с BRANCH="content" пишет строку
  Тогда на хосте появляется ветка content с одним коммитом, другой клон с тем же BRANCH её видит
  Тест: tests/backend/test_remote.py::test_branch_option_over_the_network

Сценарий: Отклонённый push по сети
  Покрывает: GIT-005
  Дано транзакция записала строку, затем другой клон отправил свою
  Когда транзакция фиксируется
  Тогда OperationalError "rejected"; после fetch() повтор проходит
  Тест: tests/backend/test_remote.py::test_rejected_push_over_the_network

Сценарий: Поверхностный клон (DEPTH=1) по сети
  Покрывает: CONN-002, GIT-001
  Дано в репозитории два коммита
  Когда подключается клон с DEPTH=1
  Тогда в клоне один коммит и файл .git/shallow, а запись из него доходит до хоста
  Тест: tests/backend/test_remote.py::test_shallow_clone_over_the_network

Сценарий: Ошибки транспорта
  Покрывает: CONN-005, GIT-001
  Когда неверный пароль, нет учётных данных, нет репозитория (https и ssh), неизвестный ключ
    хоста, чужой клиентский ключ или сертификат без доверенного CA
  Тогда OperationalError; в сообщении нет пароля; каталог клона не остаётся
  Тест: tests/backend/test_remote.py::test_transport_errors_are_operational_errors

Сценарий: Django-подключение к удалённому репозиторию
  Покрывает: CONN-001, CONN-005, GIT-004, GIT-005, GIT-010
  Дано алиас DATABASES с NAME — URL репозитория на хосте (https и ssh)
  Когда применяются миграции testapp и выполняются create, update, delete и atomic
  Тогда второй алиас с другим CACHE_DIR видит те же строки после fetch()
  И atomic с несколькими записями — один коммит на хосте
  Тест: tests/backend/test_remote.py::test_django_database_over_the_network
```

Ссылки на примеры: `docs/references/git-and-filesystem/examples/dulwich_commit_push.py`.
