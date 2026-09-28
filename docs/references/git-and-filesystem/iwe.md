# iwe

Репозиторий: <https://github.com/iwe-org/iwe> · документация: <https://iwe.md/docs/>.
Исследованная версия: релиз `iwe-v0.24.2` (весь монорепозиторий тегируется одним номером —
`iwe-v0.24.2`/`iwes-v0.24.2`/`iwec-v0.24.2`/`diwe-v0.24.2`/`liwe-v0.24.2` указывают на один и тот
же коммит), коммит
[`58616fbc943f7802021f949701c3ebeaff57e1ff`](https://github.com/iwe-org/iwe/tree/58616fbc943f7802021f949701c3ebeaff57e1ff).
Ниже все permalink'и зафиксированы на этот коммит, не на ветку.

## Суть

iwe — это не библиотека для Python и не парсер Markdown в привычном для этого проекта смысле
(см. [`../md-libs/`](../md-libs/_index.md)), а отдельный **бинарник на Rust** (плюс LSP-сервер
`iwes` и MCP-сервер `iwec`), который превращает директорию `.md`-файлов в git в **граф знаний**:
каждый заголовок документа — узел графа со ссылками на родителя/детей, обычные markdown-ссылки на
отдельной строке — рёбра иерархии ("inclusion links"), инлайновые ссылки в тексте — рёбра
"references" (обратные ссылки/backlinks). Поверх этого графа iwe даёт: полнотекстовый+нечёткий
поиск (`find`), выборку документа с контекстом родителей/детей (`retrieve`), рефакторинги
(`extract`/`inline`/`rename`/`squash`), нормализацию форматирования (`normalize`), визуализацию
(`export` в `dot`/`graphviz`) и — что важнее всего для нашей задачи — **язык запросов и
guarded-мутаций** (`find --filter`, `update` с предикатами `$header`/`$section`/`$within` и
guard'ом `expect`) и **схемы документов** (`iwe schema validate`) с проверкой как frontmatter
(JSON Schema 2020-12), так и структуры тела (обязательные секции, порядок, глубина, лимиты
токенов).

Проект на момент исследования (снимок 2026-09-27, GitHub API): 1728 ★, 89 форков, 0 открытых
issues, лицензия Apache-2.0 (единственная, файл `LICENSE-APACHE` в корне; создан 2024-09-20,
последний push 2026-09-26 — активно разрабатывается). Установка — `brew`, `npm install -g
@iwe-org/iwe`, `cargo install iwe iwes iwec`, `conda-forge`
([README.md, раздел "Quick Start"](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/README.md#quick-start)).
Написан на Rust (edition 2021, `rust-version = "1.82"`), монорепозиторий из пяти крейтов —
`liwe` (ядро/граф), `diwe` (движок — конфигурация, операции, движок запросов), `iwe` (CLI),
`iwes` (LSP), `iwec` (MCP-сервер) —
([`Cargo.toml`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/Cargo.toml)).
Ключевые зависимости ядра: `pulldown-cmark`/`pulldown-cmark-to-cmark` (парсинг/рендер Markdown),
`serde_yaml` (frontmatter), `jsonschema` (валидация схем), `bm25` (полнотекстовый поиск),
`tiktoken-rs` (подсчёт токенов для бюджетов), `notify` (файловый watcher для MCP-сервера).

### Установка в этом исследовании

Готовый бинарник из npm (`@iwe-org/iwe@0.24.2`, платформенный пакет `@iwe-org/cli-linux-arm64`)
не запустился в среде исследования: `GLIBC_2.39' not found` (система — Debian 12, `glibc 2.36`).
Поэтому CLI собран из исходников (`cargo build --release -p iwe`, тулчейн поставлен через
`rustup`, ~50 секунд на пустом кеше) — все команды и вывод ниже получены запуском реально
собранного бинарника `iwe 0.24.2`, а не гипотетически.

## 1. Модель документа/графа: файл или заголовок — единица графа?

Заголовок, а не файл. iwe явно документирует это как «гибрид дерева и графа»:

> Unlike traditional parsers that work with document trees, IWE represents text as a **directed
> graph** where every **header**, **paragraph**, **list**, **list item**, **code block**,
> **table**, and **reference** becomes a **node** \[...\] Structure and text content are stored
> separately: nodes capture the document hierarchy and relationships, while the text itself
> lives in a separate content store.
> ([docs/data-model.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/data-model.md))

В коде это `enum GraphNode` с вариантами `Document`, `Section`, `Quote`, `BulletList`, `Leaf`,
`Reference` и т. д.
([`crates/liwe/src/graph/graph_node.rs#L5-L16`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/graph/graph_node.rs#L5-L16)):
сам файл — это узел `Document { id, child, key }` с указателем на первый дочерний узел
([`#L19-L25`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/graph/graph_node.rs#L19-L25)),
а каждый заголовок внутри файла — отдельный узел `Section`, у которого точно так же есть
следующий брат (`next`) и первый ребёнок (`child`) — то есть **один markdown-файл почти всегда
содержит несколько логических узлов графа**, один на файл-документ плюс один на каждый заголовок.

## 2. YAML frontmatter: сквозной проход или интерпретация ключей?

И то, и то, в зависимости от ключа. Парсинг устроен нарочито механически — функция
`split_raw_frontmatter` в
[`crates/liwe/src/model/frontmatter.rs`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/model/frontmatter.rs#L6-L11)
просто отрезает блок `---...---`/`---...` (через событие `Event::Start(Tag::MetadataBlock(_))` из
`pulldown-cmark`) от остального текста, без интерпретации содержимого — сохранённый набор
собственных тестов
([`#L88-L150`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/model/frontmatter.rs#L88-L150))
подтверждает, что произвольные ключи (включая `_internal`, `$x`) проходят насквозь без изменений.
При этом **два конкретных ключа iwe читает предметно**:

- `library.frontmatter_document_title` (по умолчанию не задан, тогда заголовком документа
  считается первый `#`) — если задан, например `title`, именно это поле фронтматтера становится
  заголовком для ссылок, автодополнения и результатов поиска
  ([docs/configuration.md, раздел "Frontmatter Document Title"](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/configuration.md#frontmatter-document-title)).
- Любое поле фронтматтера доступно как есть в фильтрах (`iwe find --filter '{type: article}'`) и
  в валидации схемой (`frontmatter:` — обычный JSON Schema 2020-12,
  [docs/document-schema.md §3](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/document-schema.md)).

Мы проверили это на собственном демо-хранилище (см. [`examples/iwe-demo/`](examples/iwe-demo/)):
`iwe schema` (команда инференса схемы) правильно вывела типы `boolean`/`number`/`string` по
нашим полям `published`/`rating`/`slug`/`type` без какой-либо настройки — вывод см. в
[`examples/iwe-demo/README.md`, раздел "Вывод `iwe schema`"](examples/iwe-demo/README.md).

## 3. Wiki-ссылки, встроенные ссылки, разрешение и переименование

Синтаксис — оба варианта, конфигурируемо. `[[wikilink]]` и обычные `[text](key)` ссылки
равноправны; какой из них генерируется автодополнением/рефакторингом, решает
`completion.link_format` (`"markdown"`/`"wiki"`) и, для конкретного действия, его собственный
`link_type`
([docs/configuration.md, разделы "Completion Settings" и "Markdown Settings"](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/configuration.md)).
Разрешение цели — не по произвольному тексту, а по «ключу» документа (относительный путь без
расширения, `keys.md` описывает подробные правила устранения неоднозначности), поэтому `rename`
атомарно переписывает **все** ссылки на переименованный документ по всему хранилищу — это отдельная
команда (`iwe rename OLD NEW`), не побочный эффект `update`.

Принципиальное разграничение — **inclusion-ссылка vs inline-ссылка** внутри текста:

> When you place a markdown link on its own line, IWE treats it as a structural relationship —
> the current document becomes the "parent" of the linked document \[...\] Links inside text
> create conceptual connections \[...\] Do not affect structure.
> ([docs/inclusion-links.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/inclusion-links.md))

То есть `[[records/article-2]]` **внутри абзаца** (наш случай — см. пример ниже) — это просто
референс-ребро для backlinks/`--expand-references`, а точно такая же ссылка **на отдельной
строке** превратила бы `article-2` в узел иерархии текущего документа — разница определяется
исключительно положением ссылки в тексте, не синтаксисом. Для нашей конвенции (ссылка на другую
запись — часть текста TextField, а не отдельный "включаемый" подраздел) это ровно то поведение,
которое нужно, и получается автоматически без специальной настройки.

## 4. Headless CLI vs LSP: реальные подкоманды

Это не LSP-only инструмент — headless CLI полноценен и не требует редактора. Реальный вывод
`iwe --help` собранного бинарника:

```
Commands:
  init         Initialize the current directory as an IWE project
  create       Create a document
  new          Create a new document from a title
  retrieve     Retrieve document content with expansion and context
  find         Search and discover documents
  count        Count documents matching a filter
  normalize    Normalize markdown files into the project's canonical form
  tree         Display document hierarchy as a tree
  squash       Consolidate linked documents into a single file
  export       Export the graph structure in various formats
  schema       Infer and display frontmatter schema
  stats        Display graph statistics
  rename       Rename a document and update all references to it
  delete       Delete a document and clean up all references to it
  extract      Extract a section to a new document with an inclusion link
  inline       Replace an inclusion link with the referenced document content
  update       Update document content or frontmatter
  attach       Attach a document as a block reference via configured attach actions
  completions  Generate shell completion script
  docs         Print built-in reference documentation
```

Помимо этого `iwec` — отдельный бинарник, MCP-сервер (stdio) для агентов (Claude Desktop, Cursor,
...), который "watches your files for changes" — то есть подходит именно для сценария "агент и
человек редактируют одни и те же файлы параллельно"
([README.md, раздел "Integration Server (MCP)"](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/README.md#integration-server-mcp);
[docs/mcp.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/mcp.md)).
Важная деталь именно для программного, а не агентского использования (наш Django-бэкенд — не
LLM-агент): MCP-инструмент `iwe_query` **всегда** в строгом (`strict`) режиме — каждая
мутирующая операция обязана нести guard `expect`, иначе отклоняется с явным перечислением
недостающих guard'ов
([docs/mcp.md#L99](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/mcp.md#L99)) —
через CLI `--strict` тот же режим включается по желанию, а не всегда навязан.

## 5. Центральный вопрос: конфликт заголовка-поля и извлекаемого узла графа

**Конфликт реален, подтверждён экспериментально, и он включён по умолчанию, а не опционален.**

Мы собрали демо-хранилище (`docs/references/git-and-filesystem/examples/iwe-demo/`, воспроизводимо
через `README.md` там) из двух записей `article-1.md`/`article-2.md`, где по нашей конвенции
простые поля лежат в YAML-фронтматтере, а `TextField`/`JSONField` — под заголовками `## title`,
`## description`, `## extra_data` внутри одного файла записи. Запустили `iwe init`:

```toml
[actions.extract]
key_template = "{{id}}"
link_type = "wiki"
title = "Extract"
type = "extract"

[actions.inline_section]
inline_type = "section"
keep_target = false
title = "Inline section"
type = "inline"
```

Это **не** решение мастера инициализации по ситуации — это зашито в код как часть стартового
шаблона конфигурации, который `iwe init` всегда берёт за основу
(`Configuration::template()`, а не пустой `Configuration::default()` — оба метода существуют
рядом, и `template()` явно наполняет `actions` четырьмя рефакторингами
(`inline_section`/`inline_quote`/`extract`/`extract_all`) плюс `link`/`sort`/`today`/`rewrite`/
`expand`,
[`crates/diwe/src/config.rs#L245-L419`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L245-L419),
конкретно extract/inline —
[`#L386-L418`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L386-L418);
для контраста пустой вариант — [`Configuration::default()`, `#L215-L228`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L215-L228),
с полем `actions: HashMap<String, ActionDefinition>` в определении структуры на
[`#L94-L95`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L94-L95)).
Значит: **любое** хранилище, инициализированное штатной командой `iwe init`, получает
действие "Extract" в меню code actions редактора уже включённым, и оно не различает заголовки по
имени/уровню — `iwe extract article-1 --list` реально перечисляет все четыре заголовка файла как
равноправные кандидаты на извлечение:

```
1: Article One
2: title
3: description
4: extra_data
```

Мы выполнили извлечение `## description` не в `--dry-run`, а по-настоящему:

```
$ iwe extract article-1 --section description
Extracting section 'description' to '3nvtoyup'
Done
```

Результат — `article-1.md` лишился секции `## description`, на её месте осталась строка
`[[3nvtoyup]]`, а содержимое уехало в новый файл `3nvtoyup.md`. Ни один код iwe не спросил, что
`description` — это не "подтема", а обязательное поле записи; синтаксически для графа это точно
такой же заголовок, как и любой другой.

**Прямого механизма исключить конкретные заголовки из графа/из области действия extract мы не
нашли** — ни в схеме конфигурации действий (`type`/`title`/`key_template`/`link_type`/
`inline_type`/`keep_target` — см. [docs/feature-extract.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/feature-extract.md#configuration-options),
[docs/feature-inline.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/feature-inline.md#configuration-keys)),
ни в перечне `enum ActionDefinition`
([`crates/diwe/src/config.rs#L112-L127`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L112-L127)) —
никакого поля вида `exclude_headers`/`min_heading_level`/HTML-комментария-маркера не существует.
Самый близкий обходной путь — вообще не объявлять `[actions.extract]`/`[actions.extract_all]`/
`[actions.inline_*]` в `.iwe/config.toml` своего хранилища (стерев их из шаблона, который положил
`iwe init`) — тогда ни LSP-код-экшен, ни `iwe extract`/`iwe inline` без `--action` не находят
конфигурации действия. Мы это не проверили экспериментально до конца (не нашли в `cli-extract.md`
явного утверждения, что команда откажет при полном отсутствии any extract-действия — документация
говорит лишь «uses the first `extract` action found in config, or defaults to
`key_template = "{{slug}}"`»,
[docs/cli-extract.md#configuration](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/cli-extract.md#configuration) —
формулировка "or defaults to" читается так, что CLI-команда `extract` работает и без единой
настроенной `[actions.extract]`, беря дефолты жёстко в коде; то есть **удаление действия из
конфига убирает подсказку в редакторе, но не блокирует сам CLI-вызов** `iwe extract`).

**Но нашёлся работающий страховочный механизм — схемы документов.** Мы описали схему,
требующую ровно секции `title`/`description`/`extra_data` (`additionalSections: false`,
`maxContains: 1` на каждую, см. [`examples/iwe-demo/`](examples/iwe-demo/)) и привязали её в
`.iwe/config.toml`. До извлечения — `iwe schema validate` чист (exit 0). После реального
извлечения `## description`:

```
3nvtoyup › frontmatter: "type" is a required property
3nvtoyup › frontmatter: "slug" is a required property
3nvtoyup › description: required section "title" is missing
3nvtoyup › description: required section "description" is missing
3nvtoyup › description: required section "extra_data" is missing
article-1 › Article One: required section "description" is missing
exit=1
```

То есть: **iwe не мешает** случайно извлечь секцию поля, но **`iwe schema validate` мгновенно и
точно** называет и файл, и поле, и правило — если прогонять его в CI/pre-commit/pre-push хуке
git-репозитория (см. [`../../spec/`](../../spec/_index.md) — валидацию схемы естественно
привязать к git-хукам или к `task check`, по аналогии с уже существующим `uv lock --check`),
случайное извлечение будет пойманным немедленно, а не тихо испортит запись. Итоговая оценка риска:
**это реальная и не устранённая архитектурно ловушка для человека, работающего в редакторе с
запущенным `iwes`**, но не для нашего Django-бэкенда напрямую — бэкенд сам никогда не обязан
вызывать `iwe extract`/`iwe inline` (мутирующие рефакторинги), и единственный практический план —
не включать `[actions.extract*]`/`[actions.inline_*]` в конфиг хранилища (или явно
задокументировать в README хранилища для людей, что делать extract на заголовках полей нельзя) и
обязательно держать per-типовые `document-schema` как автоматическую проверку целостности.

## 6. Форма интеграции: что конкретно даёт iwe сверх собственного парсинга

Сравниваем два варианта.

**(a) iwe как LSP только для людей/агентов-редакторов**, параллельно нашему собственному парсингу
(`markdown-it-py` + `mdformat` + плагин `[[wikilink]]`, см. [`../md-libs/wiki-links.md`](../md-libs/wiki-links.md#рекомендация-для-этого-проекта)),
без какого-либо программного взаимодействия — оба слепо читают/пишут одни и те же файлы в git.
Плюс — нулевая связанность, ничего не нужно собирать/устанавливать на сервере бэкенда, для
человека в Obsidian-подобном редакторе это даёт навигацию/автодополнение/бэклинки бесплатно.
Минус — двойная модель данных: если наша конвенция "заголовок = поле" эволюционирует (переименуем
поле → переименуем заголовок), `iwes` продолжит считать этот заголовок узлом графа со своими
обратными ссылками, и ничто не гарантирует, что два независимых парсера (наш и iwe) останутся
согласованными в понимании структуры файла при расхождении версий/настроек нормализации
(`markdown.formatting`, `wiki_link_path` и т. п.).

**(b) Бэкенд вызывает `iwe` CLI для конкретных операций** вместо реализации своего индекса
графа/бэклинков. Мы проверили это как реальный, а не гипотетический путь:

- **Разрешение и переименование wiki-ссылок**: `iwe rename OLD NEW` атомарно переписывает все
  ссылки по хранилищу — прямая замена собственного индекса "логическое имя → путь файла",
  который [`../md-libs/wiki-links.md`](../md-libs/wiki-links.md#рекомендация-для-этого-проекта)
  предлагало писать самим.
- **Поиск бэклинков**: `iwe retrieve -k <key>` уже возвращает `referencedBy` с точным путём до
  секции (`sectionPath: [description]` — см. наш реальный вывод в
  [`examples/iwe-demo/README.md`](examples/iwe-demo/README.md)), не требуя от бэкенда собственного
  обратного индекса ссылок.
- **Безопасное обновление одного поля-секции без переписывания всего файла**: мы подтвердили
  рабочий рецепт `iwe update -k <key> --replace '{ $header: description, content: "## description\n\n...", expect: 1 }'`
  — атомарная, guard'ированная (`expect: 1` гарантирует ровно один затронутый блок, иначе операция
  падает **до** записи) правка секции по имени заголовка, без парсинга/пересборки остального
  файла на нашей стороне. Важный нюанс, который мы поймали вживую: `$header`-таргет **не** стирает
  старое содержимое секции — это операция "retitle" (документация:
  [docs/query-language.md#L436](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/query-language.md#L436)
  — «A heading payload **retitles** — the former contents re-nest beneath it»), поэтому наш
  многострочный `content` лёг новым первым абзацем секции, а старые абзацы остались ниже; при
  попытке заменить секцию целиком через `$section: description` CLI отказал с
  `error: $replace expects 1 block, selected 4` (guard `expect` посчитал заголовок и три
  дочерних абзаца как четыре независимые цели, а не один узел дерева — расхождение с описанием в
  `query-language.md#L420` о том, что targets — это "forest roots", которое мы не успели
  разобрать до конца; фиксируем как открытый вопрос для того, кто будет реализовывать этот путь
  в бэкенде, а не как решённый факт). Рабочий путь для "перезаписать секцию целиком, ничего не
  оставляя" в рамках этого исследования — body-overwrite всего документа
  (`iwe update -k KEY -c -`, читает целый файл из stdin, сохраняет фронтматтер, если новый
  контент не начинается со своего собственного — [docs/cli-update.md](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/cli-update.md#body-overwrite-mode)),
  а не точечный `$section`-`$replace`.
- **Валидация формы записи** — `iwe schema validate` по `.iwe/schemas/<type>.yaml`, привязанной
  по glob'у типа модели в `.iwe/config.toml` (`[schemas.article] match = "records/**"`) — это
  прямая, готовая, из коробки реализация «убедиться, что во всех markdown-файлах записи данного
  типа модели присутствуют все обязательные поля-секции в правильном порядке» — то, что иначе
  пришлось бы писать самим по образцу `document-schema.md`.
- **Изменение скалярных полей фронтматтера** — `iwe update -k KEY --set field=value` уже разбирает
  YAML 1.2-скаляр (типы `int`/`bool`/`date`/`string`/список выводятся автоматически) и
  переписывает только фронтматтер, оставляя тело файла нетронутым — мы подтвердили это на
  `records/article-2.md` (`--set rating=5 --set published=true`).

**Рекомендация.** Не выбирать между (a) и (b) как взаимоисключающими — они решают разные слои:

1. **Не полагаться на iwe как единственный слой чтения/записи внутри самого бэкенда** — Django
   ORM-бэкенду нужен предсказуемый, версионируемый в одном месте (внутри этого репозитория, не
   во внешнем Rust-бинарнике) контракт полей↔markdown, и он уже спроектирован в
   [`../md-libs/`](../md-libs/_index.md) (`markdown-it-py`+`mdformat`+свой `[[wikilink]]`-плагин).
   Жёсткая зависимость исполнения ORM-запросов от наличия установленного Rust-бинарника
   определённой версии на каждой машине, где крутится Django, — риск, не пропорциональный выгоде
   на текущей стадии проекта (`AGENTS.md`: "вспомогательный", "read-mostly").
2. **Использовать `.iwe/` как опциональный, необязательный для работы бэкенда слой для людей** —
   тот самый вариант (a): указать пользователям/агентам, работающим с репозиторием заметок в
   Obsidian/VS Code/Neovim, что `iwe init` даёт им навигацию и поиск бесплатно, но **сразу же
   заранее подготовить и закоммитить `.iwe/config.toml` без `[actions.extract]`/
   `[actions.extract_all]`/`[actions.inline_*]`** (см. §5) — то есть не пускать людей на дефолтный
   шаблон конфигурации `iwe init`, а поставлять свой урезанный конфиг вместе с `.iwe/schemas/`,
   описывающими форму каждого типа модели.
3. **Точечно рассмотреть `iwe schema validate` как CI/pre-commit гейт** (независимо от того,
   пишет ли сам бэкенд файлы через свой парсер или через `iwe update`) — это готовый, не требующий
   поддержки инструмент именно для инварианта "каждая запись содержит все свои поля-секции",
   который иначе придётся реализовывать вручную тестами на структуру файла. Это не блокирует
   архитектуру и может быть принято независимо от решения по пункту 1.
4. **Не спешить встраивать вызовы `iwe update`/`iwe rename` внутрь горячего пути ORM** (вариант
   (b) как основной механизм записи) на этой стадии — продемонстрированные нюансы `$header` vs
   `$section` (см. §6, `expect`-конфликт) показывают, что язык запросов iwe мощный, но с
   собственной, отдельной от Markdown-парсера семантикой, которую пришлось бы изучать и покрывать
   тестами отдельно от уже выбранного стека `markdown-it-py`/`mdformat`. Держать это в поле
   зрения как кандидата для будущей, отдельной задачи (например, "переименование записи ⇒
   безопасно поправить все `[[wikilink]]` по репозиторию" — где `iwe rename` может оказаться
   дешевле, чем самостоятельная реализация), а не тащить сейчас в базовый спецификационный слой.

## Ссылки на исходный код

- Граф-модель узла/документа:
  [`crates/liwe/src/graph/graph_node.rs#L5-L25`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/graph/graph_node.rs#L5-L25)
- Разбор/склейка frontmatter (сквозной проход, без интерпретации): [`crates/liwe/src/model/frontmatter.rs`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/liwe/src/model/frontmatter.rs)
- Конфигурация: поле `actions`, `enum ActionDefinition`, пустой `Default`, стартовый `template()`
  с extract/inline по умолчанию:
  [`crates/diwe/src/config.rs#L94-L127`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L94-L127),
  [`#L215-L228`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L215-L228),
  [`#L245-L419`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/crates/diwe/src/config.rs#L245-L419)
- Документация данных/графа: [`docs/data-model.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/data-model.md)
- Inclusion vs inline ссылки: [`docs/inclusion-links.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/inclusion-links.md)
- Extract/Inline действия и их конфигурация: [`docs/feature-extract.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/feature-extract.md), [`docs/feature-inline.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/feature-inline.md), [`docs/cli-extract.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/cli-extract.md)
- Схемы документов: [`docs/document-schema.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/document-schema.md), [`docs/configuration.md`, раздел "Schemas"](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/configuration.md#schemas)
- Язык запросов/обновлений (`$header`/`$section`/`$within`, `expect`-guard'ы): [`docs/query-language.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/query-language.md), [`docs/cli-update.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/cli-update.md)
- MCP-сервер и обязательный `strict`-режим: [`docs/mcp.md#L99`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/mcp.md#L99)
- OKF (Open Knowledge Format) как совместимый профиль frontmatter+схем: [`docs/okf.md`](https://github.com/iwe-org/iwe/blob/58616fbc943f7802021f949701c3ebeaff57e1ff/docs/okf.md)
- Наше демо-хранилище и полный протокол команд: [`examples/iwe-demo/`](examples/iwe-demo/)
