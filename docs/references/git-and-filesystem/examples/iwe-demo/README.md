# Демо: iwe против конвенции «поле = заголовок»

Воспроизводимый протокол команд для [`../../iwe.md`](../../iwe.md) — два файла-записи
(`records/article-1.md`, `records/article-2.md`), имитирующие нашу конвенцию хранения модели:
скалярные поля (`type`, `slug`, `published`, `rating`) — в YAML-фронтматтере, `TextField`/
`JSONField` (`title`, `description`, `extra_data`) — под заголовками внутри тела того же файла.
Плюс схема документа [`schemas/article.yaml`](schemas/article.yaml), требующая ровно эти три
секции.

Весь вывод ниже — реальный, с запущенного бинарника `iwe 0.24.2`, собранного из исходников
(`cargo build --release -p iwe` на коммите
[`58616fbc943f7802021f949701c3ebeaff57e1ff`](https://github.com/iwe-org/iwe/tree/58616fbc943f7802021f949701c3ebeaff57e1ff)),
не гипотетический.

## Почему собирать из исходников, а не `npm install -g @iwe-org/iwe`

Готовый бинарник из npm (`@iwe-org/cli-linux-arm64`) требует `GLIBC_2.39`; на Debian 12
(`glibc 2.36`) он не запускается (`version 'GLIBC_2.39' not found`). Сборка из исходников через
`rustup`/`cargo build --release -p iwe` занимает ~50 секунд на пустом кеше и не требует всего
workspace (`iwes`/`iwec` можно не собирать).

## Воспроизведение

```sh
# 1. рабочая директория для эксперимента (не в этом репозитории)
mkdir -p /tmp/iwe-vault && cd /tmp/iwe-vault
cp -r <этот_каталог>/records .

# 2. iwe init — создаёт .iwe/config.toml со стартовым шаблоном действий
iwe init

# 3. добавить схему документа и привязать её по glob'у
mkdir -p .iwe/schemas
cp <этот_каталог>/schemas/article.yaml .iwe/schemas/article.yaml
cat >> .iwe/config.toml <<'EOF'

[schemas.article]
match = "*"
EOF
```

## Шаг 1 — `iwe init` уже включает `extract`/`inline` по умолчанию

```
$ iwe init
2 files in records/ · 2 wiki links
note: frontmatter fields: published 100%, rating 100%, slug 100%, type 100%
initialized .iwe/config.toml
iwe normalize would rewrite 2/2 files
try: iwe normalize --dry-run · iwe find --fuzzy <query>
```

В сгенерированном `.iwe/config.toml` (без единой ручной правки) уже присутствуют:

```toml
[actions.extract]
key_template = "{{id}}"
link_type = "wiki"
title = "Extract"
type = "extract"

[actions.extract_all]
key_template = "{{id}}"
link_type = "wiki"
title = "Extract all subsections"
type = "extract_all"

[actions.inline_quote]
inline_type = "quote"
keep_target = false
title = "Inline quote"
type = "inline"

[actions.inline_section]
inline_type = "section"
keep_target = false
title = "Inline section"
type = "inline"
```

Это не решение мастера инициализации по анализу файлов — это встроенный стартовый шаблон
конфигурации в коде (`Configuration::template()`, `crates/diwe/src/config.rs#L245-L419` на
пинованном коммите), который `iwe init` берёт за основу всегда.

## Вывод `iwe schema` (инференс схемы по фронтматтеру, без какой-либо настройки)

```
$ iwe schema
| Field     | Types          | Coverage | Distinct | Values |
| --------- | -------------- | -------- | -------- | --- |
| published | boolean (100%) | 2 (100%) | 2        | false (1), true (1) |
| rating    | number (100%)  | 2 (100%) | 2        | 2 (1), 4 (1) |
| slug      | string (100%)  | 2 (100%) | 2        | article-1 (1), article-2 (1) |
| type      | string (100%)  | 2 (100%) | 1        | article (2) |
```

## Шаг 2 — риск: `extract` не различает «подтему» и «поле записи»

```
$ iwe extract article-1 --list
1: Article One
2: title
3: description
4: extra_data

$ iwe extract article-1 --section "description" --dry-run
Would extract section 'description' to '1f2sciin'
Would update 'article-1'
```

Реальное (не dry-run) извлечение:

```
$ iwe extract article-1 --section description
Extracting section 'description' to '3nvtoyup'
Done
```

`records/article-1.md` после этого:

```markdown
---
type: article
slug: article-1
published: true
rating: 4
---

# Article One

[[3nvtoyup]]

## title

Заголовок статьи один

## extra_data

``` json
{"views": 120, "featured": false}
```
```

Секция `## description` ушла целиком в новый файл `3nvtoyup.md`, на её месте — wiki-ссылка.
iwe не спросил и не предупредил, что `description` — обязательное поле, а не произвольная
подтема.

## Шаг 3 — страховка: `iwe schema validate` ловит это немедленно

```
$ iwe schema validate
exit=0          # до извлечения — чисто

$ iwe extract article-1 --section description   # см. выше
$ iwe schema validate
3nvtoyup › frontmatter: "type" is a required property
3nvtoyup › frontmatter: "slug" is a required property
3nvtoyup › description: required section "title" is missing
3nvtoyup › description: required section "description" is missing
3nvtoyup › description: required section "extra_data" is missing
article-1 › Article One: required section "description" is missing
exit=1
```

Точно назван и файл (`article-1`, `3nvtoyup`), и природа нарушения. Вывод: iwe не предотвращает
случайное извлечение поля-заголовка, но `iwe schema validate` — рабочий и точный CI/pre-commit
гейт против последствий.

## Шаг 4 — безопасное точечное обновление поля-секции через `update`

После восстановления `article-1.md` в исходное состояние:

```
$ iwe update -k article-1 --replace '{ $header: description, content: "## description\n\nОбновлённый текст поля через iwe update.", expect: 1 }'
Updated 1 document(s)
```

Результат — новый абзац **добавился первым** внутри секции `description`, старое содержимое
осталось ниже (таргет `$header` — это операция «retitle»: меняется заголовок/добавляется контент
на его месте, содержимое секции не удаляется, см. `docs/query-language.md#L436` на пинованном
коммите). `iwe schema validate` после этой правки — снова чист (`exit=0`).

Попытка заменить секцию **целиком** через `$section` вместо `$header`:

```
$ iwe update -k article-1 --replace '{ $section: description, content: "## description\n\nЦеликом новый текст.", expect: 1 }'
error: $replace expects 1 block, selected 4
  article-1 › "description"
  article-1 › description › "Обновлённый текст поля через iwe update."
  article-1 › description › "Первый абзац описания. Смотри также [[article-2]] для контраста."
  article-1 › description › "Второй абзац описания, тоже TextField-содержимое."
hint: narrow with $within or $matches, or raise expect
```

`expect: 1` посчитал заголовок и три дочерних абзаца как четыре отдельные цели, а не единый узел
дерева — открытый вопрос (см. `../../iwe.md` §6), который стоит разобрать перед тем, как строить
на этом рецепт полной перезаписи секции; рабочий путь для «заменить секцию целиком» в рамках этого
исследования — не точечный `$section`-`$replace`, а `iwe update -k KEY -c -`
(body-overwrite всего файла, фронтматтер сохраняется автоматически, если новый контент не несёт
собственного).

## Шаг 5 — безопасное обновление скалярного поля фронтматтера

```
$ iwe update -k article-2 --set rating=5 --set published=true
Updated 1 document(s)
```

`records/article-2.md`, первые строки после:

```yaml
---
type: article
slug: article-2
published: true
rating: 5
---
```

Тело файла (секции `title`/`description`/`extra_data`) не тронуто.

## Шаг 6 — backlinks по секциям бесплатно, без своего индекса

```
$ iwe retrieve --key article-1
````markdown #article-1
---
title: Article One
referencedBy:
- key: article-2
  title: Article Two
  sectionPath:
  - description
---
...
````
```

`referencedBy` с точным `sectionPath` — это то, что иначе пришлось бы реализовывать самим над
`markdown-it-py`/`mdformat` как отдельный обратный индекс `[[wikilink]]`.
