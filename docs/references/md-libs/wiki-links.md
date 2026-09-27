# Wiki-ссылки: поддержка кросс-файловых ссылок между заметками репозитория

## Суть

Вопрос: умеет ли какая-то из четырёх библиотек нативно разбирать ссылки в стиле вики
(`[[Заготовки/Бульон]]`, `[[Target|Alias]]`, эмбеды `![[файл.png]]`) — то есть ссылки на другой
файл того же git-репозитория по логическому имени, а не по URL — и если нет, то где в нашем
бэкенде удобнее всего реализовать такую поддержку через расширение.

Короткий ответ, подтверждённый чтением исходников всех четырёх библиотек (см. `mistletoe.md`,
`markdown-it-py.md`, `mdformat.md`, `marko.md`) и практическим запуском `examples/*.py`:
**ни одна из четырёх библиотек не поддерживает `[[wiki-ссылки]]` "из коробки"** — это не часть
CommonMark и не часть GFM, поэтому во всех четырёх `[[Заготовки/Бульон]]` разбирается как обычный
текст внутри параграфа (см. вывод `examples/mistletoe_roundtrip.py`,
`examples/markdown_it_py_roundtrip.py`). Вопрос не "какая библиотека поддерживает вики-ссылки", а
**"в какой из них дешевле всего добавить свою поддержку и сохранить её при записи обратно"**.

## Сводная таблица: путь к своему `[[wikilink]]`-токену

| Библиотека | Точка расширения | Не забыть про рендер обратно в Markdown | Готовый образец в природе |
|---|---|---|---|
| **mistletoe** | Класс-наследник `SpanToken` с `pattern`-regex + `render_<name>` метод в подклассе рендерера ([mistletoe.md#Расширяемость](mistletoe.md)) | Да, но отдельно для каждого рендерера (`HtmlRenderer`, `MarkdownRenderer`) — токен не привязан к выводу автоматически | `mistletoe.contrib.github_wiki.GithubWiki` — готовый `[[target\|text]]`-токен **в самом пакете** ([contrib/github_wiki.py](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/contrib/github_wiki.py)) |
| **markdown-it-py** | Функция-правило, зарегистрированная через `md.inline.ruler.before("link", "wikilink", fn)` ([markdown-it-py.md#Расширяемость](markdown-it-py.md)) | Нет своего markdown-рендерера вообще — правило только порождает HTML-токен; чтобы получить Markdown обратно, нужен слой mdformat поверх | `mdit_py_plugins.container` как структурная модель (не wikilink, но тот же трёхшаговый рецепт: быстрая проверка → `state.push` → регистрация рендера) |
| **mdformat** | `mdformat.parser_extension` — `update_mdit()` подключает markdown-it-py-правило + словарь `RENDERERS` для рендера узла обратно в Markdown ([mdformat.md#Плагинная-архитектура](mdformat.md)) | Да, причём это единственная из четырёх библиотек, где "написать правило" и "написать рендер обратно" — части одного формального контракта (`ParserExtensionInterface`) | **`mdformat-wikilink`**, **`mdformat-obsidian`**, **`mdformat-wiki`** — реальные опубликованные плагины, разобраны ниже |
| **marko** | `class MyExt: elements=[...]; renderer_mixins=[...]`, элемент — `InlineElement` с `pattern`, миксин — методы `render_<name>` с `@helpers.render_dispatch(...)` на конкретный класс рендерера ([marko.md#Расширяемость](marko.md)) | Да, причём **один и тот же миксин может дать разные реализации для HTML- и Markdown-рендерера** через `.dispatch(MarkdownRenderer)` — см. `marko.ext.footnote` | `marko.ext.footnote` — не wikilink, но образцовый пример элемента с раздельным рендером в HTML и в Markdown ([ext/footnote.py](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py)) |

## Разбор реальных плагинов wikilink/wiki-callout поверх mdformat

Это не гипотеза — под именно эту задачу (git-репозиторий заметок, вики-ссылки, YAML frontmatter,
callout-блоки) уже существуют независимые опубликованные плагины `mdformat.parser_extension`.
Это самое сильное доказательство того, что связка **markdown-it-py (парсинг) + mdformat
(round-trip) + свой `parser_extension`-плагин** — проторенный путь, а не изобретение велосипеда.

### `mdformat-wikilink` — минимальный пример

[`tmr232/mdformat-wikilink`](https://github.com/tmr232/mdformat-wikilink), коммит
[`cc5b210`](https://github.com/tmr232/mdformat-wikilink/commit/cc5b2100979569ae90a6d3b6d331bc8d8d432103).
Инлайн-правило — 16 строк:

```python
# mdit_wikilink_plugin.py
LINK_PATTERN = re.compile(r"\[\[([^[|\]\n])+(\|[^]\n]+)?]]")


def _wikilink_inline(state: StateInline, silent: bool) -> bool:
    match = LINK_PATTERN.match(state.src[state.pos :])
    if not match:
        return False
    token = state.push("wikilink", "", 0)
    token.content = match.group()
    state.pos += match.end()
    return True


def wikilink_plugin(md: MarkdownIt) -> None:
    md.inline.ruler.push("wikilink", _wikilink_inline)
```

Рендер обратно — ещё короче, потому что весь захваченный текст (включая `[[`/`]]`) уже лежит в
`token.content`, поэтому рендер — тождественная функция:

```python
def _render_wikilink(node: RenderTreeNode, context: RenderContext) -> str:
    return node.content


RENDERERS: Mapping[str, Render] = {"wikilink": _render_wikilink}
```

Итого — рабочий, публично установленный plugin на ~30 строк кода. Это верхняя граница простоты:
если нашему бэкенду достаточно **сохранить** `[[...]]` при round-trip, не резолвя цель в момент
парсинга, этого шаблона хватает почти буквально.

### `mdformat-obsidian` — callout-блоки (`> [!warning] ...`)

[`kyleking/mdformat-obsidian`](https://github.com/kyleking/mdformat-obsidian), коммит
[`40a1ba7`](https://github.com/kyleking/mdformat-obsidian/commit/40a1ba7bb107c17fcab16ed6779f8663dd3c997b).
Показывает, как правильно закрыть именно наш случай — Obsidian-каллаут `> [!warning] Осторожно`,
который **не** совпадает со встроенным GFM alert markdown-it-py (см. `markdown-it-py.md`, раздел
про `_detect_alert` — тот требует, чтобы после `[!TYPE]` не было заголовка). Плагин пишет
собственное блочное правило (`_obsidian_callouts.py`) с regex
`r"^\\?\[!(?P<title>[^\]]+)\\?\](?P<fold>[\-\+]?)"`, который допускает произвольный заголовок
после типа, и рендерит контент через `state.md.block.tokenize(...)` — то есть содержимое каллаута
разбирается обычным блочным конвейером (значит, внутри каллаута работают списки, код и т.д., как
и должно быть).

### `mdformat-wiki` — самый близкий к нашему сценарию

[`plasma-ai/mdformat-wiki`](https://github.com/plasma-ai/mdformat-wiki), коммит
[`219a270`](https://github.com/plasma-ai/mdformat-wiki/commit/219a2707b069b1000512ad06f6e84b5f2aa69eea).
Написан для [`plasma-wiki`](https://github.com/plasma-ai/wiki) — git-репозитория заметок с
frontmatter и wiki-ссылками, то есть **по сути тот же профиль задачи, что и у нашего бэкенда**.
Даёт три показательных урока:

1. **Frontmatter рендерится байт-в-байт из исходных строк**, а не пересобирается из распарсенного
   YAML — `_render_front_matter` берёт диапазон строк исходника по `node.map` и склеивает их как
   есть. Это снимает целый класс проблем "YAML-дампер отформатировал не так, как было" — сравните
   с `mdformat-frontmatter` (пример в `mdformat.md`), который **пересобирает** YAML через
   `ruamel.yaml` и поэтому может незначительно поменять форматирование (отступы, кавычки).
   Для нашего бэкенда, где frontmatter — это, по сути, поля модели Django, стоит явно решить: нам
   нужна нормализация YAML (сортировка ключей, единый стиль кавычек) или байт-точное сохранение —
   это разные компромиссы, и mdformat поддерживает оба паттерна, что видно на двух реальных
   примерах.
2. **`[[wikilink]]` регистрируется как атомарный self-closing токен** (`mdit.inline.ruler.before
   ("link", "wikilink", ...)`) **до** правила `link`, чтобы `[[target]]` не пытался парситься как
   вложенная/битая ссылка обычным CommonMark-правилом — то же самое место в конвейере, что описано
   как рекомендация в `markdown-it-py.md`.
3. **Экранирование текста должно знать о новом токене.** Функция `_render_text` в этом плагине
   переопределяет стандартный `text`-рендерер mdformat, потому что дефолтный экранирующий код
   (описанный в `mdformat.md`, раздел про `text()`) экранирует одинокие `[` как `\[`, и после
   round-trip'а не-wiki-текст с квадратными скобками становится неотличим от "испорченной"
   wiki-ссылки. Это конкретный, воспроизводимый класс бага, который нужно проектировать заранее,
   а не находить постфактum: **любой новый инлайн-токен, использующий символы, которые дефолтный
   рендерер уже экранирует (`[`, `]`, `*`, `` ` ``), обязан либо переопределить `text`-рендерер
   соседних узлов, либо гарантировать, что его токен "поглощает" эти символы целиком** (как делает
   `mdformat-wikilink` выше, кладя весь `[[...]]` в `token.content` одним куском).

## Рекомендация для этого проекта

1. **Слой чтения**: парсить через `markdown-it-py` (наиболее предсказуемый, наиболее
   типизированный конвейер правил из четырёх — см. сводную таблицу в [`_index.md`](_index.md)) с
   собственным inline-правилом `[[wikilink]]`, зарегистрированным `md.inline.ruler.before("link",
   "wikilink", ...)` — по образцу `mdformat-wikilink`/`mdformat-wiki` выше. Правило кладёт в
   `token.meta` не только сырой текст, но и уже распарсенные `target`/`alias`, чтобы модельному
   слою Django не нужно было повторно парсить регэксп.
2. **Слой записи**: не изобретать собственный сериализатор дерева в Markdown, а оформить то же
   правило как `mdformat.parser_extension` — тогда "сохранить файл" происходит через
   `mdformat.text()`/`mdformat.file()` целиком, с готовыми гарантиями идемпотентности и
   AST-safety-check (`is_md_equal`, см. `mdformat.md`) бесплатно, без необходимости
   самостоятельно доказывать, что наш рендерер не портит остальной документ.
3. **Разрешение цели `[[Заготовки/Бульон]]` в файл репозитория** — это **не** задача
   markdown-it-py/mdformat-плагина; она сознательно остаётся вне парсера. Правильное место —
   отдельный слой в бэкенде (индекс "логическое имя → путь файла в git-репозитории", вероятно
   на основе относительных путей или slug'ов заголовков, кешируемый по духу `AGENTS.md`
   про кеши), который парсер-плагин вызывает **только на этапе рендера в HTML/предпросмотр**
   (когда нужен реальный `href`), но не на этапе round-trip записи файла — записывать нужно
   исходный `[[Заготовки/Бульон]]`, а не резолвленный путь, иначе wiki-ссылка перестанет быть
   портируемой при переименовании файлов в Obsidian.
4. **Callout `> [!warning]`** можно вообще не трогать отдельным парсер-плагином на первом этапе:
   это валидный CommonMark blockquote, mdformat уже умеет его round-trip'ить без потерь (см.
   `mdformat.md`); собственный обработчик нужен только когда потребуется структурированно достать
   тип каллаута (`warning`/`note`/...) для, например, специального рендера в Django-шаблоне — на
   этот случай в природе уже есть рабочий образец, `mdformat-obsidian`, который можно взять за
   основу вместо разработки с нуля.
5. Если бы вместо markdown-it-py/mdformat выбор пал на **mistletoe** или **marko** — путь ничуть
   не хуже технически: у обеих есть официальный `MarkdownRenderer`, и у обеих кастомный
   `[[wikilink]]`-токен реализуется и работает — это не гипотеза, а факт, проверенный в этом же
   исследовании: `examples/mistletoe_roundtrip.py` и `examples/marko_roundtrip.py` оба регистрируют
   рабочий `WikiLink`-токен и подтверждают его на практике (у marko — с раздельным рендером для
   HTML-предпросмотра и для Markdown-записи через `render_dispatch`, см. `marko.md`). Разница не в
   осуществимости, а в объёме кода на поддержку: выбрав mistletoe/marko, пришлось бы писать и
   сопровождать собственный набор плагинов с нуля, тогда как markdown-it-py/mdformat позволяют
   переиспользовать существующую PyPI-экосистему (`mdformat-*`) — заметная разница для команды из
   одного read-mostly бэкенда.

## Ссылки на исходный код

- [`mistletoe/contrib/github_wiki.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/contrib/github_wiki.py) — готовый `[[target|text]]`-токен для mistletoe.
- [`markdown_it/rules_block/blockquote.py#L276-L366`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_block/blockquote.py#L276-L366) — встроенный, но слишком строгий GFM-alert.
- [`mdit_py_plugins/container/index.py`](https://github.com/executablebooks/mdit-py-plugins/blob/v0.6.1/mdit_py_plugins/container/index.py) — структурная модель блочного плагина.
- [`marko/ext/footnote.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py) — образец элемента с раздельным HTML-/Markdown-рендером через `render_dispatch`.
- [`mdformat/plugins.py`](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/plugins.py) — `ParserExtensionInterface`, регистрация через entry points.
- [`tmr232/mdformat-wikilink`](https://github.com/tmr232/mdformat-wikilink/blob/cc5b2100979569ae90a6d3b6d331bc8d8d432103/src/mdformat_wikilink/mdit_wikilink_plugin.py) — минимальный рабочий `[[wikilink]]`-плагин для mdformat.
- [`kyleking/mdformat-obsidian`](https://github.com/kyleking/mdformat-obsidian/blob/40a1ba7bb107c17fcab16ed6779f8663dd3c997b/mdformat_obsidian/mdit_plugins/_obsidian_callouts.py) — Obsidian-каллауты поверх mdformat.
- [`plasma-ai/mdformat-wiki`](https://github.com/plasma-ai/mdformat-wiki/blob/219a2707b069b1000512ad06f6e84b5f2aa69eea/mdformat_wiki/plugin.py) — wiki-ссылки + байт-точный frontmatter + защита экранирования текста, для вики на git, максимально близко к профилю этого проекта.
