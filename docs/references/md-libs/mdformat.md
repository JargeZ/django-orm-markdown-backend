# mdformat

- Репозиторий: <https://github.com/hukkin/mdformat>
- Зафиксированная версия для этого исследования: `1.0.0` (тег `1.0.0`, коммит
  `82912cdaea4fb830f751504486a7879c70526547`)
- Лицензия: MIT
- PyPI: <https://pypi.org/project/mdformat/>

## Суть

mdformat — это **форматтер Markdown**, а не библиотека общего назначения для парсинга/сборки
документов. Это принципиально отличает его от markdown-it-py, mistletoe и marko: mdformat
построен НА markdown-it-py (использует его как парсер) и добавляет свой собственный
Markdown-рендерер, роль которого — превратить дерево токенов обратно в аккуратный, единообразный
Markdown-текст. Аналогия из мира других языков — `black`/`prettier`, но для CommonMark.

Сам README формулирует это так (мини-описание, которое подключается и в Sphinx-документацию):

> Mdformat is an opinionated Markdown formatter that can be used to enforce a consistent style in
> Markdown files. Mdformat is a Unix-style command-line tool as well as a Python library.

([README.md#L14-L20](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/README.md#L14-L20))

Ключевая гарантия — **идемпотентность и сохранение семантики**, а не "рефакторинг" содержимого:

> Mdformat makes sure to only change style, not content. Once converted to HTML and rendered on
> screen, formatted Markdown should yield a result that is visually identical to the unformatted
> document. Mdformat CLI includes a safety check that will error and refuse to apply changes to a
> file if Markdown AST is not equal before and after formatting.

([docs/users/style.md#L9-L13](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L9-L13))

Эта safety-проверка — не метафора, а реальный код: `mdformat._util.is_md_equal` рендерит обе
версии Markdown в HTML через `markdown_it.renderer.RendererHTML`, нормализует пробелы и сравнивает
результат
([src/mdformat/_util.py#L61-L108](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_util.py#L61-L108)).
CLI вызывает эту проверку перед перезаписью файла (опция `validate`, по умолчанию `true`).

### Конвейер: парсинг markdown-it-py → собственный рендерер

mdformat не пишет свой парсер — он использует `markdown_it.MarkdownIt`, подставляя вместо
HTML-рендерера свой класс `MDRenderer`:

```python
mdit = MarkdownIt(
    renderer_cls=renderer_cls
)  # renderer_cls == mdformat.renderer.MDRenderer
```

([src/mdformat/_util.py#L23-L45](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_util.py#L23-L45))

`MDRenderer.render()` получает от markdown-it-py **плоский список токенов** (`Sequence[Token]`),
оборачивает его в `RenderTreeNode` (наследник `markdown_it.tree.SyntaxTreeNode`, который строит
из плоского потока токенов настоящее дерево open/close-пар) и затем рендерит это дерево сверху
вниз, вызывая `RenderTreeNode.render()` рекурсивно на детях:

```python
class RenderTreeNode(SyntaxTreeNode):
    """A syntax tree node capable of making a text rendering of itself."""

    def render(self, context: RenderContext) -> str:
        renderer = context.renderers[self.type]
        text = renderer(self, context)
        for postprocessor in context.postprocessors.get(self.type, ()):
            text = postprocessor(text, self, context)
        return text
```

([src/mdformat/renderer/_tree.py#L1-L15](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_tree.py#L1-L15))

Диспетчеризация "тип узла → функция рендера" — это простой словарь `DEFAULT_RENDERERS: Mapping[str,
Render]`, заполненный функциями вида `heading`, `bullet_list`, `fence`, `paragraph`, `text`,
`link`, `image`, `blockquote` и т.д., каждая из которых — обычная функция
`(RenderTreeNode, RenderContext) -> str`:

```python
DEFAULT_RENDERERS: Mapping[str, Render] = MappingProxyType(
    {
        "inline": make_render_children(""),
        "root": make_render_children("\n\n"),
        "hr": hr,
        "code_inline": code_inline,
        "html_block": html_block,
        "html_inline": html_inline,
        "hardbreak": hardbreak,
        "softbreak": softbreak,
        "text": text,
        "fence": fence,
        "code_block": code_block,
        "link": link,
        "image": image,
        "em": em,
        "strong": strong,
        "heading": heading,
        "blockquote": blockquote,
        "paragraph": paragraph,
        "bullet_list": bullet_list,
        "ordered_list": ordered_list,
        "list_item": list_item,
    }
)
```

([src/mdformat/renderer/_context.py#L597-L621](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L597-L621))

`RenderContext` — это `NamedTuple(renderers, postprocessors, options, env)`, который пробрасывается
по всему дереву; он же хранит режим переноса строк (`do_wrap`) и текущий отступ (`indented()`,
контекстный менеджер для вложенных списков/цитат)
([src/mdformat/renderer/_context.py#L624-L655](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L624-L655)).
Именно через `renderers`-словарь плагины подменяют или добавляют функции рендера (см. раздел про
плагины ниже) — механизм полностью открыт для расширения, а не зашит в `if/elif` каскад.

Функция `text()` в `_context.py` наглядно показывает, насколько формат "заточен под round-trip":
она экранирует `\`, `*`, `_`, `[`, `]`, `<`, `` ` ``, амперсанд перед возможной HTML-сущностью, и
даже обрабатывает пограничный случай `!` перед `[ссылкой]`, чтобы после сборки текст не превратился
в изображение
([src/mdformat/renderer/_context.py#L114-L156](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L114-L156)).
Функция `paragraph()` дополнительно экранирует строки, которые иначе были бы ошибочно
переинтерпретированы как ATX-заголовок, элемент списка, цитату, разрыв (`---`/`***`) или
HTML-блок при повторном парсинге
([src/mdformat/renderer/_context.py#L390-L473](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L390-L473)).
Это ровно тот класс проблем, который нам придётся решать, если мы захотим сериализовать наши
кастомные конструкции (wiki-ссылки, `::: note :::`) обратно в Markdown, не боясь, что они
"развалятся" при повторном парсинге.

## Зависимости и поддержка сообществом

`pyproject.toml`:

```toml
dependencies = [
    'markdown-it-py>=1,<5',
    'tomli >=1.1.0; python_version < "3.11"',
]
```

([pyproject.toml#L16-L19](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/pyproject.toml#L16-L19))

- **Одна обязательная рантайм-зависимость** — `markdown-it-py`, причём диапазон `>=1,<5` очень
  широкий (mdformat пережил переход markdown-it-py с 1.x до 4.x без изменения нижней границы). Это
  говорит о двух вещах: (1) mdformat использует достаточно стабильное, "низкоуровневое" API
  markdown-it-py (токены, `MarkdownIt(renderer_cls=...)`, `options`) и не подвязывается на детали
  реализации, которые часто ломаются между мажорными версиями; (2) в CHANGELOG 1.0.0 явно
  зафиксирована задача "добавить поддержку markdown-it-py v4" как отдельный пункт релиза — то
  есть верхнюю границу поднимают вручную и осознанно, а не "на автомате"
  ([docs/users/changelog.md#L6-L19](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/changelog.md#L6-L19)).
- `tomli` — условная зависимость только для Python < 3.11 (в 3.11+ используется `tomllib` из
  стандартной библиотеки, `mdformat._compat.tomllib` реэкспортирует нужный модуль). Она нужна
  исключительно для чтения **собственного конфиг-файла** `.mdformat.toml` — не `pyproject.toml`.
  Поддержка `[tool.mdformat]` внутри `pyproject.toml` — это **отдельный сторонний плагин**
  `mdformat-pyproject`, а не встроенная функция
  ([docs/users/plugins.md#L169-L173](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/plugins.md#L169-L173)).
  Логика поиска и валидации `.mdformat.toml` (поиск вверх по дереву каталогов, whitelist ключей)
  реализована в `mdformat/_conf.py`:
  `read_toml_opts()` рекурсивно поднимается по родительским директориям, пока не найдёт
  `.mdformat.toml` или не дойдёт до корня
  ([src/mdformat/_conf.py#L35-L53](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_conf.py#L35-L53)),
  а `_validate_keys`/`_validate_values` жёстко ограничивают допустимые ключи (`wrap`, `number`,
  `end_of_line`, `validate`, `exclude`, `plugin`, `extensions`, `codeformatters`)
  ([src/mdformat/_conf.py#L56-L106](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_conf.py#L56-L106)).
  Это симптоматично для всего проекта: mdformat умышленно держит поверхность конфигурации
  маленькой ("New configuration will only be added for a very good reason and use case" —
  [docs/contributors/contributing.md#L8-L10](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/contributors/contributing.md#L8-L10)).
- **Автор** — hukkin (Taneli Hukkinen), он же автор `tomli`/`tomli-w`, которые легли в основу
  `tomllib` в стандартной библиотеке Python (PEP 680, Python 3.11). Это сильный маркер качества
  сопровождения: человек с историей попадания кода в stdlib CPython поддерживает и mdformat.
- **Релизы**: 49 релизов, дошли до стабильной `1.0.0` (текущий пин) — заметный сигнал зрелости
  после нескольких лет разработки (создан 2020-07-11). При этом сам проект прямым текстом
  предупреждает, что стиль форматирования **не гарантированно стабилен между версиями**:
  > Note that there is currently no guarantee for a stable Markdown formatting style across
  > versions.
  ([docs/users/changelog.md#L1-L4](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/changelog.md#L1-L4))
  — и это отдельно от гарантии идемпотентности *внутри* одной версии/вызова. Для нас это значит:
  если mdformat используется для канонизации содержимого `.md`-файлов в репозитории, надо жёстко
  пинить версию (README/CHANGELOG также советуют пинить `pipx install mdformat==X.Y.Z` / rev в
  pre-commit).
- **68 открытых issue на GitHub** (824 звезды, 63 форка, MIT, не заброшен, последний push
  2026-08-31). Мы проверили выборку открытых issue напрямую на GitHub: в текущей первой странице
  преобладают не запросы "добавьте плагин под X", а **баг-репорты на грани edge cases самого
  форматирования** — перенос строк (word wrap), экранирование спецсимволов и HTML-комментариев,
  слияние конфигурации, обработка глубоко вложенных списков, плюс пара инфраструктурных issue по
  CI. Запросов новых фич было немного (например, поддержка `include`-паттернов в
  `.mdformat.toml`, флаг `--verbose`). То есть версия "много issue из-за фрагментации экосистемы
  плагинов" **не подтверждается** выборкой буквально — похоже, что высокое число issue у mdformat
  объясняется скорее природой задачи: CommonMark формально сложен, а round-trip-форматтер обязан
  правильно обрабатывать огромное количество текстовых edge cases (что и является основным
  источником багов у любого инструмента такого рода, включая Prettier — см. ниже). Плагинная
  экосистема при этом реальна и активна (mdformat-gfm, mdformat-frontmatter, mdformat-footnote,
  mdformat-toc, mdformat-black и т.д. — см. раздел про плагины), но по выборке issue не она
  является основным источником открытых тикетов.
- В README мdformat сам сравнивает себя с Prettier и явно указывает на то, что баги Prettier для
  Markdown во многом связаны с использованием менее строгого парсера
  (`remark-parse` v8), тогда как mdformat опирается на markdown-it-py, который сам автор remark
  называет более качественным
  ([README.md#L174-L204](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/README.md#L174-L204)).
  Отмечается также малое число зависимостей: у mdformat одна зависимость на Python 3.11+, у
  Prettier 3.3.3 — 73.
- Производительность: собственных заявлений о скорости в README/docs нет — mdformat не позиционирует
  себя как "быстрый" инструмент (в отличие от библиотек парсинга). В tox-конфигурации есть
  вспомогательные окружения `benchmark` (сравнение `--wrap keep` vs `--wrap 50` через `timeit`) и
  `benchmark-import` (замер времени импорта модулей через `-X importtime`)
  ([pyproject.toml#L148-L163](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/pyproject.toml#L148-L163)),
  но это внутренние инструменты разработчиков, а не публичные бенчмарки/гарантии. Подробное
  сравнение производительности всех четырёх библиотек — в отдельном документе
  `docs/references/md-libs/performance.md`.

## Парсинг и сборка markdown обратно

### Что нормализуется (стиль)

Полный перечень — в `docs/users/style.md`. Кратко, самое важное:

| Конструкция | Что делает mdformat |
| --- | --- |
| Заголовки | Только ATX (`#`), setext (`===`/`---`) переписываются в ATX ([style.md#L15-L38](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L15-L38)) |
| Маркеры буллет-списков | Всегда `-`; при вложенных/последовательных списках чередование `-`/`*` ([style.md#L40-L44](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L40-L44)) |
| Нумерованные списки | Маркер `.`, все элементы нумеруются как `1.` (кроме первого) — специально, чтобы диффы не "разъезжались" при вставке элемента в середину; консecutive-нумерация — опция ([style.md#L46-L84](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L46-L84)) |
| Блоки кода | Только fenced (`` ``` ``); indented code blocks переписываются в fenced ([style.md#L86-L92](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L86-L92)) |
| Inline-код | Минимально необходимое число backtick, лишние пробелы по краям убираются ([style.md#L94-L118](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L94-L118)) |
| Ссылки | Убираются лишние `<angle brackets>` вокруг URL; все reference-определения переносятся в конец документа, сортируются, дубликаты/неиспользуемые убираются ([style.md#L120-L157](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L120-L157)) |
| Перенос строк (word wrap) | **По умолчанию НЕ меняется** (`wrap: keep`) — сознательное решение в пользу Semantic Line Breaks; включается через `--wrap {no,ЧИСЛО}` ([style.md#L159-L183](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L159-L183)) |
| Горизонтальные линии | 70 символов `_` ([style.md#L185-L189](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L185-L189), подтверждается кодом [_context.py#L64-L66](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L64-L66)) |
| Пробелы/пустые строки | Одна пустая строка между блоками (кроме tight list), финальный `\n`, единый перевод строки ([style.md#L191-L201](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L191-L201)) |
| Жёсткий перенос строки | Всегда `\` в конце строки, а не two-trailing-spaces (невидимый вариант) ([style.md#L203-L222](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md#L203-L222)) |

Что mdformat **сознательно не трогает**: сам текст содержимого (только форму), перенос строк в
параграфах (по умолчанию), и **любой синтаксис за пределами CommonMark** — включая YAML
front matter, wiki-ссылки `[[...]]`, кастомные контейнеры `::: ... :::`, callout-блоки
`> [!warning]`. Для этого нужны плагины (см. ниже), а без них mdformat интерпретирует такие
конструкции просто как обычный CommonMark, что мы проверили эмпирически в
`examples/mdformat_roundtrip.py` на файле `sample.md` (см. Deliverable 2) — и результат важнее, чем
"не превращается в ссылку":

- `[[Заготовки/Бульон]]` и `![[borscht-final.jpg]]` не распознаются как wiki-ссылка/эмбед (это и
  ожидалось), но **не остаются нетронутым текстом**: mdformat экранирует квадратные скобки
  обратным слэшем — `\[[Заготовки/Бульон]\]` и `!\[[borscht-final.jpg]\]` — потому что
  `escape_square_brackets()` в `text()`-рендерере обязана гарантировать, что `[` никогда не будет
  ошибочно переинтерпретирован как начало ссылки при повторном парсинге
  ([src/mdformat/renderer/_context.py#L131-L140](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L131-L140)).
  Это значит, что даже "просто текст" не проходит через mdformat совсем без изменений — для
  будущего wiki-links-плагина это прямое доказательство, что без parser_extension наши ссылки
  будут ломаться визуально при каждом прогоне форматтера.
- **YAML frontmatter, скормленный mdformat.text() без плагина `mdformat-frontmatter`, полностью
  разваливается**, а не просто "остаётся текстом". Мы прогнали через `mdformat.text()` документ
  вида `---\ntitle: Борщ\ntags:\n- recipe\n- soup\n- draft\nservings: 4\n...\n---\n<тело>` и
  получили на выходе:
  ```
  ______________________________________________________________________

  title: Борщ
  tags:

  - recipe
  - soup
  - draft
    servings: 4
    published: false
    processed_by: mdformat

  ______________________________________________________________________
  ```
  Причина в самом CommonMark, а не в баге: открывающая `---` — это thematic break (mdformat всегда
  рендерит его как 70 символов `_`); `title: Борщ` начинает параграф; `- recipe` — валидный список,
  который по правилам CommonMark может прервать параграф; а `servings: 4`, `published: false` и
  `processed_by: mdformat` не начинают новый список/блок и потому становятся **ленивыми
  продолжающими строками последнего элемента списка** (`draft`) — отсюда их отступ и то, что они
  "приклеились" к последнему буллету; закрывающая `---` — снова thematic break. **Вывод: голый
  YAML frontmatter нельзя безопасно прогонять через `mdformat.text()` без включённого
  `mdformat-frontmatter` (или другого `parser_extension`, знающего про front matter) — это не
  крайний случай, это гарантированное разрушение структуры при любом документе с frontmatter.**
  Для нашего бэкенда (у которого frontmatter — основной способ хранения полей модели) это самый
  важный практический вывод всего исследования: **`mdformat-frontmatter` обязателен**, если мы
  когда-либо решим прогонять файлы через `mdformat.text()`/`mdformat.file()` целиком.

### Идемпотентность

Идемпотентность — не рекламный слоган, а часть API-контракта, обеспечиваемая CLI-safety-check
через `is_md_equal()` (сравнение HTML до/после,
[src/mdformat/_util.py#L61-L108](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_util.py#L61-L108))
и тестами в `tests/test_api.py`, где явно прогоняются "опасные" крайние случаи (вертикальная
табуляция, code block без завершающего перевода строки, одинокий NBSP между параграфами и т.п.) и
проверяется, что `is_md_equal(input_, mdformat.text(input_))` истинно — то есть смысл документа не
меняется при форматировании:

```python
def test_output_is_equal(input_):
    output = mdformat.text(input_)
    assert is_md_equal(input_, output)
```

([tests/test_api.py#L49-L63](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/tests/test_api.py#L49-L63))

Мы также проверили byte-for-byte идемпотентность (`mdformat.text(x) == mdformat.text(mdformat.text(x))`)
эмпирически в `examples/mdformat_roundtrip.py` — совпадает (см. отчёт по Deliverable 2). Отдельный
механизм для случая, когда включён нестандартный `wrap`, — двойной проход рендеринга внутри самой
`mdformat.text()`:

```python
# If word wrap is changed, add a second pass of rendering.
# Some escapes will be different depending on word wrap, so
# rendering after 1st and 2nd pass will be different. Rendering
# twice seems like the easiest way to achieve stable formatting.
if options.get("wrap", DEFAULT_OPTS["wrap"]) != "keep":
    rendering = mdit.render(rendering)
```

([src/mdformat/_api.py#L35-L40](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_api.py#L35-L40))

### Плагинная архитектура — три вида плагинов

Это ключевая часть исследования: именно плагинный API mdformat — единственный документированный,
поддерживаемый способ научить round-trip-форматтер сохранять произвольный синтаксис (наши
wiki-ссылки, `::: note :::`, callout-блоки). Плагины обнаруживаются через
`importlib.metadata.entry_points()` по трём группам
([src/mdformat/plugins.py#L15-L107](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/plugins.py#L15-L107)):

1. **`mdformat.codeformatter`** — форматирование содержимого fenced code block по языку
   (`mdformat-black` для `python`, `mdformat-gofmt` для `go` и т.д.). Интерфейс — простая функция
   `Callable[[str, str], str]` (код, info-строка → отформатированный код), подключаемая через
   entry point с именем языка
   ([docs/contributors/contributing.md#L36-L70](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/contributors/contributing.md#L36-L70)).
   Реально используется внутри `fence()`-рендерера:
   `fmt_func = context.options.get("codeformatters", {}).get(lang)`, ошибки форматирования
   перехватываются и логируются, не роняя весь прогон
   ([src/mdformat/renderer/_context.py#L159-L194](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L159-L194)).
   Для нашей задачи неактуально напрямую (мы не форматируем код внутри рецептов), но полезно знать
   на будущее для, например, форматирования встроенных `json`/`yaml`-примеров.

2. **`mdformat.parser_extension`** — **главный механизм для нас**: добавляет markdown-it-py
   правило синтаксиса + функцию(-и) рендера для нового типа узла. Интерфейс задан протоколом
   `ParserExtensionInterface` в `mdformat/plugins.py`:

   ```python
   class ParserExtensionInterface(Protocol):
       """An interface for parser extension plugins."""

       # Does the plugin's formatting change Markdown AST or not?
       # (optional, default: False)
       CHANGES_AST: bool = False

       # A mapping from `RenderTreeNode.type` to a `Render` function that can
       # render the given `RenderTreeNode` type. These override the default
       # `Render` funcs defined in `mdformat.renderer.DEFAULT_RENDERERS`.
       RENDERERS: Mapping[str, Render]

       # A mapping from `RenderTreeNode.type` to a `Postprocess` that does
       # postprocessing for the output of the `Render` function. ...
       # (optional)
       POSTPROCESSORS: Mapping[str, Postprocess]

       @staticmethod
       def add_cli_argument_group(group: argparse._ArgumentGroup) -> None: ...

       @staticmethod
       def update_mdit(mdit: MarkdownIt) -> None:
           """Update the parser, e.g. by adding a plugin: `mdit.use(myplugin)`"""
   ```

   ([src/mdformat/plugins.py#L34-L71](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/plugins.py#L34-L71))

   `update_mdit()` обычно просто вызывает `mdit.use(some_markdown_it_plugin)` — то есть плагин
   mdformat чаще всего *обёртывает* уже существующий синтаксис-плагин markdown-it-py (см. таблицу
   готовых расширений markdown-it-py в докe про markdown-it-py) и добавляет к нему только сторону
   рендера обратно в Markdown. `RENDERERS` — это ровно тот же словарь `{тип_узла: функция}`, что и
   `DEFAULT_RENDERERS` в `mdformat/renderer/_context.py`; плагинные записи **перекрывают**
   стандартные при совпадении ключа (с предупреждением в лог при конфликте между двумя плагинами):

   ```python
   for plugin in options.get("parser_extension", []):
       for syntax_name, renderer_func in plugin.RENDERERS.items():
           if syntax_name in updated_renderers:
               LOGGER.warning("Plugin conflict. ...")
           else:
               updated_renderers[syntax_name] = renderer_func
   renderer_map = MappingProxyType({**DEFAULT_RENDERERS, **updated_renderers})
   ```

   ([src/mdformat/renderer/__init__.py#L70-L92](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/__init__.py#L70-L92))

   **Реальный пример** — пакет `mdformat-frontmatter` (используется как раз для YAML frontmatter,
   то есть максимально близко к нашему кейсу). Полный исходник (`mdformat_frontmatter/plugin.py`,
   ветка master на момент исследования):

   ```python
   from mdit_py_plugins.front_matter import front_matter_plugin

   yaml = ruamel.yaml.YAML()
   yaml.preserve_quotes = True
   yaml.indent(mapping=2, sequence=4, offset=2)
   yaml.width = sys.maxsize


   def update_mdit(mdit: MarkdownIt) -> None:
       """Update the parser, e.g. by adding a plugin: `mdit.use(myplugin)`"""
       mdit.use(front_matter_plugin)


   def _render_frontmatter(node: "RenderTreeNode", context: "RenderContext") -> str:
       dump_stream = io.StringIO()
       try:
           parsed = yaml.load(node.content)
           yaml.dump(parsed, stream=dump_stream)
       except ruamel.yaml.YAMLError as e:
           mdformat.renderer.LOGGER.warning(f"Invalid YAML in a front matter block: {e}.")
           formatted_yaml = node.content + "\n"
       else:
           formatted_yaml = dump_stream.getvalue()
           if formatted_yaml.endswith("\n...\n"):
               formatted_yaml = formatted_yaml[:-4]
       return node.markup + "\n" + formatted_yaml + node.markup


   RENDERERS: Mapping[str, "Render"] = {"front_matter": _render_frontmatter}
   ```

   (источник: <https://github.com/butler54/mdformat-frontmatter>, файл
   `mdformat_frontmatter/plugin.py`, дата обращения 2026-09-27 — сторонний репозиторий, не
   зафиксирован конкретным тегом-коммитом в задаче, поэтому цитируем как master на момент
   исследования)

   Регистрация плагина — обычный entry point PEP 621 в `pyproject.toml` плагина:

   ```toml
   [project.entry-points."mdformat.parser_extension"]
   frontmatter = "mdformat_frontmatter"
   ```

   Разбор по шагам, применимо напрямую к дизайну будущего `wiki-links`-плагина:
   - `update_mdit()` подключает **готовое** markdown-it-py-правило синтаксиса
     (`mdit_py_plugins.front_matter.front_matter_plugin`) — само распознавание `---\n...\n---`
     не пишется с нуля, это обязанность markdown-it-py/его плагина.
   - `RENDERERS = {"front_matter": _render_frontmatter}` — рендер-функция получает узел с
     `node.content` (сырой текст между разделителями) и `node.markup` (сам маркер, `---`), и
     обязана вернуть текст, который при повторном парсинге даст тот же узел — тот самый принцип
     идемпотентности на уровне отдельного плагина.
   - Для нашего кейса: у wiki-ссылок `[[Заготовки/Бульон]]` и эмбедов `![[borscht-final.jpg]]` нет
     готового markdown-it-py-правила в комплекте (в отличие от frontmatter), поэтому придётся
     писать собственное inline-правило (`markdown_it.rules_inline`) — но структура плагина мдформат
     (обёртка `update_mdit` + словарь `RENDERERS`) переиспользуется один в один. Аналогично для
     `::: note ... :::` — есть готовое markdown-it-py/mdit-py-plugins правило `container` (см.
     референс по markdown-it-py), и по аналогии с frontmatter-плагином потребуется только
     `update_mdit(mdit): mdit.use(container_plugin, "note")` + рендер-функция вида
     `f"::: note\n{content}:::"`.
   - Флаг `CHANGES_AST` нужен, если рендер-функция плагина меняет семантику AST в терминах
     `is_md_equal` (например, mdformat-toc генерирует контент, которого не было в исходнике) — по
     умолчанию `False`, что означает "мы обещаем не ломать безопасность round-trip".

3. **`mdformat.renderer_extension`** — не добавляет новый синтаксис, а **модифицирует/оборачивает**
   уже существующие функции рендера (например, чтобы изменить форматирование существующей
   CommonMark-конструкции без нового типа узла — таблица из плагинов README упоминает
   `mdformat-gfm-alerts`, добавляющий поддержку GitHub Alerts поверх обычных blockquote, что
   ближе к этому виду или к комбинации с parser extension). Механизм для постобработки — тот же
   упомянутый выше `POSTPROCESSORS`: любое число плагинов может зарегистрировать постпроцессор для
   одного и того же типа узла, они выполняются цепочкой, в отличие от `RENDERERS`, где выигрывает
   только один плагин
   ([src/mdformat/renderer/__init__.py#L84-L90](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/__init__.py#L84-L90),
   `Postprocess = Callable[[str, "RenderTreeNode", Any], str]` —
   [src/mdformat/renderer/typing.py#L16](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/typing.py#L16)).

   Наш `> [!warning] ...` callout — хороший кандидат именно для комбинации: синтаксически это
   обычный CommonMark blockquote (mdformat уже умеет его рендерить), но нам, возможно, захочется
   гарантировать, что `[!warning]` не "расползётся" при экранировании квадратных скобок в
   параграфе — это можно решить постпроцессором на `blockquote`/`paragraph`, не трогая базовый
   `RENDERERS["blockquote"]`.

Активация плагинов **не автоматическая** при установке — они должны быть явно перечислены в
`extensions=`/`codeformatters=` (Python API) или разрешены через `--extensions`/`--codeformatters`
(CLI, по умолчанию — все установленные включены), что подчёркнуто и в `docs/users/plugins.md`, и
прямо в docstring `text()`
([docs/users/plugins.md#L80-L94](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/plugins.md#L80-L94)).
Это осознанное решение ради стабильности API: "For stability, mdformat Python API behavior will
not change simply due to a plugin being installed."

## Типизация

- Пакет содержит `src/mdformat/py.typed` (маркер PEP 561) —
  ([src/mdformat/py.typed](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/py.typed)),
  и `src/`-layout (изоляция пакета от корня репозитория при тестировании — общепринятая практика
  для качественно упакованных библиотек).
- В `pyproject.toml` включён строгий mypy: `disallow_untyped_defs = true`, `check_untyped_defs =
  true`, `warn_unreachable = true`, `warn_redundant_casts = true`, `strict_equality = true`,
  `implicit_reexport = false`
  ([pyproject.toml#L171-L188](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/pyproject.toml#L171-L188))
  — послабления сделаны только для `tests.*`. То есть основной код проверяется на уровне,
  сравнимом с промышленными типизированными библиотеками.
- Плагинный интерфейс `ParserExtensionInterface` в `mdformat/plugins.py` — это `typing.Protocol`
  (структурная типизация, а не абстрактный базовый класс, от которого нужно наследоваться), с
  типизированными полями `RENDERERS: Mapping[str, Render]`, `POSTPROCESSORS: Mapping[str,
  Postprocess]` и методами `update_mdit(mdit: MarkdownIt) -> None`,
  `add_cli_argument_group(group: argparse._ArgumentGroup) -> None`
  ([src/mdformat/plugins.py#L34-L71](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/plugins.py#L34-L71)).
  Это значит, что автор плагина получает реальную статическую проверку сигнатур через mypy/pyright
  (Protocol проверяется структурно, plugin-модуль не обязан ничего импортировать из mdformat, но
  если импортирует — получает подсказки типов), а не просто соглашение об именах атрибутов в
  документации.
- Типы для функций рендера вынесены в отдельный модуль `mdformat/renderer/typing.py`:
  `Render = Callable[["RenderTreeNode", Any], str]`, `Postprocess = Callable[[str,
  "RenderTreeNode", Any], str]`
  ([src/mdformat/renderer/typing.py#L11-L16](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/typing.py#L11-L16)).
  Второй параметр — `Any` вместо `RenderContext` из-за ограничения мыпи на рекурсивные типы (см.
  комментарий в файле, ссылается на нерешённый апстрим-issue mypy #731) — то есть авторы
  сознательно пошли на компромисс в типизации из-за ограничений инструмента, а не по небрежности.
  `TypedDict` в публичном плагинном API не используется — конфигурация плагина, пришедшая из TOML
  или CLI, хранится как обычный `dict`/`Mapping[str, Any]` в `options["mdformat"]["plugin"][...]`,
  без строгой типизации содержимого (естественное следствие того, что схему такой конфигурации
  определяет сам плагин, а не mdformat).
- `RenderContext` — это `typing.NamedTuple`
  ([src/mdformat/renderer/_context.py#L624-L626](https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py#L624-L626)),
  что даёт неизменяемость и автогенерируемые `__eq__`/`__repr__`/статическую проверку количества
  полей — более "типобезопасный" выбор, чем произвольный объект или словарь.

Итог: для write-heavy обвязки типизация mdformat не так важна, но конкретно для нас — как для
команды, которая планирует писать/поддерживать собственный `mdformat.parser_extension` для
wiki-ссылок и контейнеров — наличие `Protocol`-интерфейса и `py.typed` означает, что мы можем
статически проверять свой плагин мыпи, а не только через smoke-тесты вручную.

## Ссылки на исходный код

Все ссылки зафиксированы на коммит `82912cdaea4fb830f751504486a7879c70526547` (тег `1.0.0`).

- Точка входа Python API (`text()`, `file()`, второй проход рендера при `wrap != "keep"`):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_api.py#L13-L77>
- Конфигурация (`.mdformat.toml`, поиск вверх по дереву, валидация ключей):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_conf.py>
- `build_mdit()` — сборка `MarkdownIt` с подстановкой `MDRenderer` и подключением расширений:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_util.py#L23-L45>
- `is_md_equal()` — AST/HTML-safety-check, лежащий в основе гарантии "не меняем смысл":
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/_util.py#L61-L108>
- `MDRenderer` (обёртка markdown-it-py `renderer_cls`, точка входа рендеринга, слияние
  `RENDERERS`/`POSTPROCESSORS` от плагинов):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/__init__.py>
- `RenderTreeNode` (обёртка `SyntaxTreeNode`, рекурсивный `render()`):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_tree.py>
- `DEFAULT_RENDERERS` и все встроенные функции рендера (`heading`, `paragraph`, `text`, `fence`,
  `bullet_list`, `ordered_list`, `blockquote`, `link`, `image`, экранирование и словесный перенос):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/_context.py>
- Типы `Render`/`Postprocess`:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/renderer/typing.py>
- `ParserExtensionInterface`, реестры `CODEFORMATTERS`/`PARSER_EXTENSIONS` через entry points:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/plugins.py>
- PEP 561 маркер:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/src/mdformat/py.typed>
- Тесты идемпотентности/безопасности AST:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/tests/test_api.py#L45-L77>
- Строгий mypy-конфиг:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/pyproject.toml#L171-L188>
- Стиль форматирования (правила, до/после примеры):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/style.md>
- Документация по плагинам (виды, готовые плагины, как включать):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/plugins.md>
- Гайд по разработке плагинов (entry points, шаблоны кода):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/contributors/contributing.md>
- Конфиг-файл, формат и опции:
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/configuration_file.md>
- Changelog (важно: нет гарантии стабильности стиля между версиями):
  <https://github.com/hukkin/mdformat/blob/82912cdaea4fb830f751504486a7879c70526547/docs/users/changelog.md>
- Внешний пример реального `mdformat.parser_extension`-плагина (не входит в пин коммита, сторонний
  репозиторий, состояние на момент исследования 2026-09-27):
  <https://github.com/butler54/mdformat-frontmatter/blob/master/mdformat_frontmatter/plugin.py>
