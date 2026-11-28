# Внутренности SQL-компилятора Django 6.1: точки встраивания не-SQL бэкенда

Разбор того, на что опирается не-SQL бэкенд, переиспользующий верхний слой ORM Django.
Исходники: Django `6.1.1`, коммит
[`249b13d`](https://github.com/django/django/tree/249b13d6e93ee3164dee8ed1775395622a50c337);
для сравнения — django-mongodb-backend, коммит
[`17f907f`](https://github.com/mongodb/django-mongodb-backend/tree/17f907fe09020286f10926591820e5522c0cf14a),
и django-mock-queries, коммит
[`85eeba5`](https://github.com/stphivos/django-mock-queries/tree/85eeba5b61fcc324821502e01b547a6fc9aa56dc).

## Суть

`QuerySet` строит дерево `Query` (алиасы таблиц и join'ы, `WhereNode` из `Lookup`,
аннотации, сортировка, группировка), а `SQLCompiler` превращает его в SQL. Не-SQL бэкенд
подменяет классы компиляторов через `DatabaseOperations.compiler_module` и переопределяет
`execute_sql()`, но может использовать подготовительные шаги компилятора как есть.

## Ключевые принципы

- **`pre_sql_setup()` можно вызывать без изменений.** Он заполняет `self.select`
  (`[(expr, (sql, params), alias)]`), `self.klass_info` (нужен `ModelIterable` и
  `select_related`), `self.annotation_col_map`, возвращает `order_by` как
  `[(OrderBy, (sql, params, is_ref))]` и делит `where` на `where/having/qualify`
  ([`compiler.py#L82-L96`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L82-L96)).
- **Попутно Django компилирует выражения в SQL-текст** — в `get_select()` (`self.compile(col)`)
  и в `get_order_by()`, где строка проверяется регэкспом `ordering_parts` (`... ASC|DESC`) для
  дедупликации
  ([`#L546-L556`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L546-L556)).
  mongodb-бэкенд не переопределяет `compile()`: SQL-текст генерируется штатными `as_sql()` и
  просто не исполняется. Следствие: `DatabaseOperations` бэкенда должен уметь отдавать
  «фиктивный» SQL (`quote_name`, `date_extract_sql`, `datetime_trunc_sql`, ...), а
  `DatabaseWrapper.operators` — шаблоны операторов, иначе `as_sql()` упадёт.
- **`get_group_by()` возвращает SQL-строки**, а не выражения. Бэкенду, исполняющему группировку
  сам, нужен собственный сбор выражений по тем же правилам (mongodb:
  `_get_group_id_expressions`).
- **Форматы `execute_sql(result_type)`**: `MULTI` — итерируемое из чанков (списков строк),
  `SINGLE` — одна строка, обрезанная до `col_count`, `ROW_COUNT` — число строк,
  `NO_RESULTS` — `None`
  ([`#L1613-L1685`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L1613-L1685)).
  Конвертеры значений (`ops.get_db_converters` + `field.from_db_value`) применяет
  `results_iter()`, бэкенд отдаёт «сырые» значения.
- **Вставка**: `SQLInsertCompiler.execute_sql(returning_fields)` должен вернуть список строк со
  значениями `returning_fields` (обычно pk) при `can_return_columns_from_insert` /
  `can_return_rows_from_bulk_insert`
  ([`#L1943-L1988`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L1943-L1988)).
  Значения полей готовятся через `pre_save()` + `get_db_prep_save()`.
- **Обновление**: `SQLUpdateCompiler.pre_sql_setup()` при join'ах или связанных обновлениях
  (наследование моделей) сам переписывает `where` в `pk__in (подзапрос)` и может выполнить
  предварительный `SELECT` через тот же бэкенд
  ([`#L2185-L2248`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L2185-L2248)).
  Связанные обновления (`get_related_updates()`) исполняются в цикле в `execute_sql()`.
- **Удаление**: при нескольких алиасах `SQLDeleteCompiler.as_sql()` строит внешний запрос с
  `pk__in` от внутреннего ([`#L2026-L2048`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L2026-L2048)).
- **Агрегация**: `Query.get_aggregation()` либо агрегирует прямо в запросе (аннотации
  заменяются агрегатами, `select = ()`), либо строит `AggregateQuery` с `inner_query`, а
  внешние агрегаты ссылаются на столбцы подзапроса через `Ref("__colN", col)` — при срезах,
  `distinct`, существующих агрегатах, комбинаторах
  ([`query.py#L457`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/query.py#L457)).
  `count()` — это `get_aggregation(..., {"__count": Count("*")})`.
- **Подзапросы**: при разрешении подзапроса внутри внешнего Django сдвигает префикс алиасов
  внутреннего запроса (`bump_prefix`), а `OuterRef` превращается в `Col` с алиасом внешнего
  запроса. Значит, коррелированный подзапрос вычислим, если окружение строк внутреннего
  запроса «видит» строки внешнего по алиасу.
- **Транзакции**: `Atomic` вызывает `set_autocommit(False)` на входе во внешний блок,
  `commit()`/`rollback()` и `set_autocommit(True)` на выходе, точки сохранения — через
  `_savepoint*()`. `BaseDatabaseFeatures.supports_transactions` по умолчанию **проверяет**
  поддержку, выполняя `CREATE TABLE` через курсор, — не-SQL бэкенду нужно задать атрибут явно.

## Чем отличается подход django-mock-queries

django-mock-queries реализует фильтрацию в Python на уровне строковых lookup'ов `QuerySet`
(`filter(name__icontains=...)` → функции сравнения из
[`utils.py#L150-L180`](https://github.com/stphivos/django-mock-queries/blob/85eeba5b61fcc324821502e01b547a6fc9aa56dc/django_mock_queries/utils.py#L150-L180)),
без трёхзначной логики NULL, join'ов и агрегатов по группам. Для бэкенда этот уровень не
подходит: семантику ORM определяет уже разрешённое дерево `Query` (например, `exclude()` на
nullable-поле разворачивается Django в `NOT (col = v AND col IS NOT NULL)`), поэтому
вычислитель должен работать с выражениями `Query`, а не со строками lookup'ов.

## Ссылки на исходный код

- `SQLCompiler.pre_sql_setup/get_select/get_order_by`:
  [`compiler.py#L74-L557`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L74-L557)
- `get_group_by`:
  [`compiler.py#L98-L199`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L98-L199)
- `results_iter/get_converters/execute_sql`:
  [`compiler.py#L1532-L1685`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L1532-L1685)
- Компиляторы вставки/удаления/обновления/агрегации:
  [`compiler.py#L1701-L2273`](https://github.com/django/django/blob/249b13d6e93ee3164dee8ed1775395622a50c337/django/db/models/sql/compiler.py#L1701-L2273)
- mongodb `execute_sql` и сборка запроса без SQL:
  [`compiler.py#L421-L564`](https://github.com/mongodb/django-mongodb-backend/blob/17f907fe09020286f10926591820e5522c0cf14a/django_mongodb_backend/compiler.py#L421-L564),
  компиляторы записи — [`#L1220-L1394`](https://github.com/mongodb/django-mongodb-backend/blob/17f907fe09020286f10926591820e5522c0cf14a/django_mongodb_backend/compiler.py#L1220-L1394)
