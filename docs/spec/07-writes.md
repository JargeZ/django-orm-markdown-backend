# 07. Запись (WRT)

## Назначение

Семантика вставки, обновления и удаления и проверки ограничений, которые в SQL-бэкендах
выполняет СУБД.

## Требования

- <a id="wrt-001"></a>**WRT-001.** Вставка (`save()`, `create()`, `bulk_create()`) создаёт по
  документу на строку через `iwe create`. Значение `AutoField`/`BigAutoField`/`SmallAutoField`,
  не заданное явно, — `max(существующие pk) + 1` (как `rowid` в SQLite без `AUTOINCREMENT`).
  Значения pk возвращаются в Django (`can_return_rows_from_bulk_insert`).
- <a id="wrt-002"></a>**WRT-002.** Вставка с уже существующим pk — `IntegrityError`
  `UNIQUE constraint failed: <table>.<pk column>`; документ не перезаписывается.
- <a id="wrt-003"></a>**WRT-003.** `None` в поле без `null=True` (кроме генерируемого pk) —
  `IntegrityError` `NOT NULL constraint failed: <table>.<column>`.
- <a id="wrt-004"></a>**WRT-004.** Уникальность проверяется при вставке и обновлении: `unique=True`,
  `unique_together`, `UniqueConstraint` с полями, с `condition` и с `nulls_distinct`. `NULL`
  по умолчанию не равен `NULL`. Проверка учитывает другие строки того же оператора (например,
  `bulk_create`). Нарушение — `IntegrityError` `UNIQUE constraint failed: <table>.<col>, ...`.
- <a id="wrt-005"></a>**WRT-005.** `CheckConstraint` проверяется при вставке и обновлении
  вычислением условия над новой строкой; «ложно» — `IntegrityError`
  `CHECK constraint failed: <name>`, «неизвестно» — проходит (как в SQL).
- <a id="wrt-006"></a>**WRT-006.** Обновление (`QuerySet.update()`, `save()` существующей
  записи) — движок находит строки по условию, вычисляет новые значения по каждой строке
  (`F`-выражения, функции), документы перезаписываются через `iwe update -c` с сохранением
  посторонних ключей ([FMT-008](04-format.md#fmt-008)). Возвращается число найденных строк.
  Документ, содержимое которого не изменилось, не перезаписывается.
- <a id="wrt-007"></a>**WRT-007.** Удаление — `iwe delete` по списку ключей. iwe вычищает ссылки на
  удалённые документы в телах других документов (inline-ссылка становится текстом,
  ссылка-включение — например, секция связи [FMT-016](04-format.md#fmt-016) — удаляется);
  такие документы попадают в тот же коммит. Каскады `on_delete` выполняет `Collector` Django
  до удаления цели, поэтому вычистка затрагивает только `DO_NOTHING` (связь становится
  `NULL`) и ссылки в текстах.
- <a id="wrt-008"></a>**WRT-008.** Внешние ключи не проверяются (`supports_foreign_keys = False`):
  ссылка на несуществующую строку сохраняется, как в SQLite без `PRAGMA foreign_keys`.
- <a id="wrt-009"></a>**WRT-009.** Каждая запись проверяется по схеме таблицы до записи на диск
  (`--strict`, [SCH-004](09-schemas.md#sch-004)); нарушение — `DataError`, файл не меняется.
  После записи документ перечитывается: фронтматтер и секции, кроме `MarkdownField`, должны
  декодироваться в записанные значения ([IWE-007](05-iwe.md#iwe-007),
  [FMT-013](04-format.md#fmt-013)).
- <a id="wrt-010"></a>**WRT-010.** Выражения в значениях вставки без ссылок на столбцы
  вычисляются движком (`Value`, функции, `Now()`); `db_default` поля вычисляется так же.
- <a id="wrt-011"></a>**WRT-011.** Ошибка в середине оператора (например, на третьей строке
  `bulk_create`) откатывает весь оператор: в autocommit ничего не коммитится, в транзакции
  рабочее дерево возвращается к состоянию до оператора.

## Ссылки

- Референсы: [`orm-backends/django-compiler-internals.md`](../references/orm-backends/django-compiler-internals.md),
  [`orm-backends/django-mongodb-backend.md`](../references/orm-backends/django-mongodb-backend.md).
- Тесты: [`../tests/07-writes.md`](../tests/07-writes.md).
