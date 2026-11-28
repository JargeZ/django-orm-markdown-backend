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

Ссылки на примеры: `docs/references/git-and-filesystem/examples/dulwich_commit_push.py`.
