# 08. Транзакции

Покрываемые требования: TX-001 … TX-009 (коммиты в git — в [03-git.md](03-git.md)).

```gherkin
Сценарий: Откат atomic при исключении
  Покрывает: TX-003, TX-004
  Тест: tests/orm/test_transactions.py::test_atomic_rollback_on_error

Сценарий: Вложенные atomic — точки сохранения
  Покрывает: TX-005
  Тест: tests/orm/test_transactions.py::test_nested_atomic_savepoints
  Тест: tests/orm/test_transactions.py::test_manual_savepoints
  Тест: tests/orm/test_transactions.py::test_failed_statement_inside_atomic_needs_savepoint

Сценарий: on_commit
  Покрывает: TX-008
  Тест: tests/orm/test_transactions.py::test_on_commit_runs_after_commit

Сценарий: TestCase Django работает
  Покрывает: TX-009
  Тест: весь tests/orm (каждый тест — в откатываемой транзакции)
```
