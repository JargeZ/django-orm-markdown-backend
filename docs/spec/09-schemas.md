# 09. Схемы моделей (SCH)

## Назначение

Для каждой модели бэкенд поддерживает схему документа iwe, по которой валидируются файлы
таблицы — и при записи через ORM, и при ручном редактировании.

## Требования

- <a id="sch-001"></a>**SCH-001.** При создании таблицы миграцией бэкенд пишет
  `.iwe/schemas/<имя>.yaml` и привязку `[schemas.<имя>] match = "<db_table>/*"` в
  `.iwe/config.toml`. `<имя>` — `db_table`, в котором `/` заменён на `__`. При изменении полей
  схема перегенерируется, при удалении таблицы — удаляется вместе с привязкой.
- <a id="sch-002"></a>**SCH-002.** Схема фронтматтера — JSON Schema 2020-12:
  `type: object`, `required` — все столбцы фронтматтера ([FMT-004](04-format.md#fmt-004);
  поля секций в схему фронтматтера не входят), `additionalProperties: true`
  (посторонние ключи разрешены, [FMT-008](04-format.md#fmt-008)). Типы столбцов:

  | Поле | JSON Schema |
  |---|---|
  | bool | `{type: boolean}` |
  | целые | `{type: integer}` + `minimum`/`maximum` по диапазону поля |
  | float | `{type: number}` |
  | decimal | `{type: string, pattern: '^-?\d+(\.\d+)?$'}` |
  | строковые | `{type: string}` + `maxLength` из `max_length` |
  | date | `{type: string, format: date}` |
  | datetime | `{type: string, pattern: ...}` (ISO 8601, смещение необязательно: без `USE_TZ` значения наивные, а `format: date-time` требует смещение) |
  | time | `{type: string, pattern: '^\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?$'}` (`format: time` требует смещение) |
  | duration | `{type: string, pattern: ...}` (ISO 8601 с долями секунды; `format: duration` их не допускает) |
  | uuid | `{type: string, format: uuid}` |
  | FK на модель другой базы | тип pk цели |

  `null=True` добавляет `"null"` в `type`. `choices` — `enum` (с `null` при `null=True`).
- <a id="sch-003"></a>**SCH-003.** Тело по умолчанию не ограничено. `MarkdownField` принимает
  `document_schema` — ключи схемы секции iwe (`sections`, `additionalSections`, `blocks`,
  `maxTokens`, `maxDepth`, ...), которые описывают содержимое секции поля: в схему модели
  попадает элемент `sections` с `header: {const: "Field <имя>"}`, `maxContains: 1`,
  `minContains: 0` для `null=True` и `1` иначе. Заголовки значения хранятся на уровень ниже
  ([FMT-007](04-format.md#fmt-007)), поэтому `sections` схемы описывают заголовки первого
  уровня значения. Аргумент попадает в миграции (`deconstruct`), поэтому схема, записанная
  миграцией, совпадает с моделью. Остальные секции полей проверяет кодек бэкенда при чтении
  ([FMT-010](04-format.md#fmt-010)).
- <a id="sch-004"></a>**SCH-004.** Каждый оператор записи проверяется по схемам iwe: после
  записи документов оператора — один вызов `iwe schema validate` по их ключам
  ([WRT-009](07-writes.md#wrt-009)). Нарушение — `DataError`, файлы оператора
  восстанавливаются ([WRT-011](07-writes.md#wrt-011)). Один вызов на оператор, а не `--strict`
  на документ: iwe компилирует все схемы рабочего дерева при каждом вызове (~3 мс на схему),
  поэтому проверка по документам многократно замедляла бы `bulk_create`. Схема проверяет то,
  что видит iwe: типы, форматы, длины, `enum`, обязательные ключи, структуру тела.
- <a id="sch-005"></a>**SCH-005.** Команда `manage.py markdown_validate [--database ALIAS]`
  запускает `iwe schema validate` по всему хранилищу и печатает нарушения
  `<key> › <путь>: <сообщение>`; при нарушениях — код выхода 1. Её удобно запускать в CI
  репозитория контента, где файлы правят люди и агенты.

## Пример

```yaml
# .iwe/schemas/blog_post.yaml (сгенерировано)
$schema: https://document-schema.org/draft/2026-06/schema
description: Django model blog.Post (table blog_post)
frontmatter:
  type: object
  required: [title, author_id, published]
  additionalProperties: true
  properties:
    title: {type: string, maxLength: 200}
    author_id: {type: integer, minimum: -9223372036854775808, maximum: 9223372036854775807}
    published: {type: boolean}
```

## Ссылки

- Референсы: [`git-and-filesystem/iwe-programmatic.md`](../references/git-and-filesystem/iwe-programmatic.md#схемы-документов),
  [`git-and-filesystem/iwe.md`](../references/git-and-filesystem/iwe.md) (§5: схема как страховка).
- Тесты: [`../tests/09-schemas.md`](../tests/09-schemas.md).
