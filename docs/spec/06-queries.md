# 06. Запросы (QRY)

## Назначение

Семантика чтения: какие возможности `QuerySet` поддерживаются и как вычисляются условия,
сортировка, join'ы, агрегаты и подзапросы.

## Требования

- <a id="qry-001"></a>**QRY-001.** Поддерживаемый API: `all`, `filter`, `exclude`, `get`,
  `first`/`last`, `exists`, `count`, `in_bulk`, `iterator`, срезы, `order_by`, `reverse`,
  `distinct()` (без полей), `values`/`values_list` (`flat`, `named`), `only`/`defer`,
  `select_related`, `prefetch_related`, `annotate`, `alias`, `aggregate`, `dates`/`datetimes`,
  `union`/`intersection`/`difference`, `Q`-объекты (`&`, `|`, `~`, `^`), `F`-выражения, async-варианты.
- <a id="qry-002"></a>**QRY-002.** Условия вычисляются в трёхзначной логике SQL: сравнение с
  `NULL` — «неизвестно», `NOT неизвестно` — «неизвестно», в результат попадают только строки с
  «истинно». Поэтому `exclude(x=1)` по nullable-полю ведёт себя как в SQL-бэкендах Django.
- <a id="qry-003"></a>**QRY-003.** Lookup'ы: `exact`, `iexact`, `contains`, `icontains`, `in`,
  `gt`, `gte`, `lt`, `lte`, `startswith`, `istartswith`, `endswith`, `iendswith`, `range`,
  `isnull`, `regex`, `iregex`, преобразования дат (`date`, `year`, `iso_year`, `month`, `day`,
  `week`, `week_day`, `iso_week_day`, `quarter`, `time`, `hour`, `minute`, `second`), JSON
  (`key`, `key__...`, `contains`, `contained_by`, `has_key`, `has_keys`, `has_any_keys`), lookup'ы
  по связям. `contains`/`startswith`/`endswith` чувствительны к регистру; `i*`-варианты
  сравнивают `casefold()`; `regex` — модуль `re` Python (`re.search`). Нестроковые значения в
  текстовых lookup'ах приводятся к строке.
- <a id="qry-004"></a>**QRY-004.** Сортировка: `NULL` меньше любого значения (первый при
  возрастании, последний при убывании), `nulls_first`/`nulls_last` поддерживаются, `?` —
  случайный порядок. Без явной сортировки строки возвращаются по возрастанию первичного ключа.
  Строки сравниваются по кодовым точкам Unicode.
- <a id="qry-005"></a>**QRY-005.** Join'ы: `INNER` и `LEFT OUTER` по `ForeignKey`,
  `OneToOneField`, `ManyToManyField` (через промежуточную таблицу), обратные связи,
  наследование моделей, `FilteredRelation`. Многозначные связи размножают строки как в SQL.
- <a id="qry-006"></a>**QRY-006.** Агрегаты `Count` (включая `Count("*")`), `Sum`, `Avg`, `Min`,
  `Max`, `StdDev`, `Variance`, `StringAgg` и `AnyValue` (Django 6.0+), `BitAnd`, `BitOr`,
  `BitXor` (Django 6.1+) с `distinct=True`, `filter=Q(...)`, `default=`. Группировка —
  как в SQL-бэкендах (`values(...).annotate(...)`), `HAVING` — фильтр по агрегатам. Агрегат без
  группировки по пустому набору даёт одну строку (`Count` = 0, остальные `NULL`).
- <a id="qry-007"></a>**QRY-007.** Выражения: `F`, `Value`, арифметика (`+ - * / % **`, для дат —
  с `timedelta`, вычитание дат), `ExpressionWrapper`, `Case`/`When`, `Q` в аннотациях, `Subquery`,
  `Exists`, `OuterRef` (коррелированные подзапросы), `Cast`, `Coalesce`, `Greatest`, `Least`,
  `NullIf`, текстовые (`Concat`, `Lower`, `Upper`, `Length`, `Substr`, `Left`, `Right`, `Trim`,
  `LTrim`, `RTrim`, `Replace`, `Reverse`, `Repeat`, `LPad`, `RPad`, `StrIndex`, `Chr`, `Ord`,
  `MD5`, `SHA*`), математические (`Abs`, `Ceil`, `Floor`, `Round`, `Mod`, `Power`, `Sqrt`, `Exp`,
  `Ln`, `Log`, `Sign`, тригонометрия, `Pi`, `Random`), даты (`Extract*`, `Trunc*`, `Now`), JSON
  (`KT`, `JSONObject`), `UUID4` и `UUID7` (Django 6.1+; `UUID7` — на Python 3.14+, где есть
  `uuid.uuid7()`, иначе `NotSupportedError`, как в SQLite-бэкенде Django; аргумент `shift` —
  `NotSupportedError`). Целочисленное деление отбрасывает дробную часть к нулю, деление на
  ноль — `DataError`.
- <a id="qry-008"></a>**QRY-008.** Комбинированные запросы: `union` (с `all=True` и без),
  `intersection`, `difference`, с сортировкой и срезом результата.
- <a id="qry-009"></a>**QRY-009.** Не поддерживаются (явная `NotSupportedError`): `extra()`,
  `raw()`, `RawSQL`, оконные функции, `distinct(*fields)`, `Collate`, выражения, для которых
  нет вычислителя (в сообщении — имя класса выражения). `select_for_update()` принимается и
  ничего не делает: доступ к клону и так сериализован на всю транзакцию
  ([GIT-006](03-git.md#git-006)). `QuerySet.explain()` описывает план движка (источники,
  join'ы, наличие условий и группировки). Пользовательские `Func`/`Transform`, заданные
  только SQL-шаблоном, вычисляются, если их `function` — стандартная функция SQL (`ABS`,
  `LOWER`, `COALESCE`, ...) с шаблоном по умолчанию; иначе — `NotSupportedError`.
- <a id="qry-010"></a>**QRY-010.** Предварительный отбор в iwe. Перед чтением базовой таблицы
  запроса (в том числе в `UPDATE`/`DELETE` и подзапросах) условия `WHERE` над её столбцами с
  литералами транслируются в фильтр `iwe find`, чтобы не читать и не декодировать всю
  таблицу. Транслируются узлы `AND` верхнего уровня и узлы `OR`, все дети которых
  транслируемы; отрицания и остальные узлы пропускаются. Трансляция:

  | Условие | Фильтр iwe |
  |---|---|
  | pk: `exact`, `in` | `$key: K`, `$key: {$in: [...]}` (канонические имена файлов, [FMT-003](04-format.md#fmt-003)) |
  | столбец фронтматтера bool/целое: `exact`, `in`; целое: `gt/gte/lt/lte` | `col: v`, `col: {$in: [...]}`, `col: {$gt: v}` |
  | столбец фронтматтера строка, дата: `exact`, `in` | то же, если значение нельзя записать как другой скаляр YAML (`5`, `true` не транслируются: человек мог написать `title: 5`) |
  | столбец фронтматтера: `isnull` | `$or: [{col: null}, {col: {$exists: false}}]` / `col: {$exists: true, $ne: null}` |
  | связь-секция ([FMT-016](04-format.md#fmt-016)): `exact`, `in` | `$content: {$ref: {$references: K}, $within: "Field <имя>"}` (для `in` — `$or`) |

  Отбор даёт надмножество строк, для которых условие истинно; движок вычисляет всё условие
  заново по отобранным строкам, поэтому результат совпадает с полным чтением. Текстовые
  секции не транслируются: «собственный текст» блоков iwe не совпадает с текстом поля
  (маркеры списков, строка ограждения), и `$text` давал бы пропуски.
- <a id="qry-011"></a>**QRY-011.** Значения в «пространстве БД»: даты — `date`, время —
  `time`, `Decimal` — точно, `datetime` при `USE_TZ` — наивный UTC (как в SQLite-бэкенде
  Django), без `USE_TZ` — наивный локальный. `Extract*`/`Trunc*` учитывают текущую временную
  зону. Конвертеры результатов приводят значения к типам полей.
- <a id="qry-012"></a>**QRY-012.** Подзапросы в `filter(x__in=qs)`, `Subquery`, `Exists`
  вычисляются тем же движком; некоррелированный подзапрос вычисляется один раз на запрос.

## Ссылки

- Референсы: [`orm-backends/django-compiler-internals.md`](../references/orm-backends/django-compiler-internals.md),
  [`orm-backends/django-mongodb-backend.md`](../references/orm-backends/django-mongodb-backend.md#3-частичная-функциональность).
- Тесты: [`../tests/06-queries.md`](../tests/06-queries.md).
