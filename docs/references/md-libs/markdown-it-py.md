# markdown-it-py

Репозиторий: <https://github.com/executablebooks/markdown-it-py>
Исследованная версия: `v4.2.0`, коммит
[`36c5f547144df2d01970a5792d68c71a3380b227`](https://github.com/executablebooks/markdown-it-py/tree/36c5f547144df2d01970a5792d68c71a3380b227).
Документация: <https://markdown-it-py.readthedocs.io/> (исходники — `docs/` в самом репозитории).

## Суть

`markdown-it-py` — питоновский порт JS-библиотеки [markdown-it](https://github.com/markdown-it/markdown-it),
сделанный и поддерживаемый организацией [executablebooks](https://github.com/executablebooks) (та же
команда стоит за MyST, Jupyter Book, `mdformat` и `mdit-py-plugins`). Главный лозунг —
«100% CommonMark support, extensions, syntax plugins & high speed» — это **парсер**, спроектированный
вокруг конвейера независимых правил (`rules`), а не вокруг единственного жёстко зашитого алгоритма.
Библиотека — фундамент целой экосистемы: `mdformat` парсит ей текст и рендерит обратно в Markdown,
Sphinx/MyST используют её как базовый парсер для документации с расширениями типа ролей и директив.

## Зависимости и поддержка сообществом

- **Обязательная рантайм-зависимость всего одна** — [`mdurl~=0.1`](https://pypi.org/project/mdurl/)
  (нормализация URL, тоже порт из markdown-it). Всё остальное — необязательные `extras`, по
  [`pyproject.toml`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/pyproject.toml#L36-L71):
  - `linkify` → `linkify-it-py` — автоссылки на голые URL (правило `linkify` в core-конвейере).
  - `plugins` → `mdit-py-plugins>=0.5.0` — стандартный набор сторонних расширений
    (контейнеры, definition lists, footnotes, front-matter, attrs и т. д.).
  - `compare` → `commonmark`, `markdown`, `mistletoe`, `mistune`, `panflute`,
    `markdown-it-pyrs` — конкурирующие парсеры, нужны только для сравнительных бенчмарков
    (см. ниже про `benchmarking/`).
  - `rtd` → `mdit-py-plugins`, `myst-parser`, `pyyaml`, `sphinx` и темы/расширения Sphinx —
    сборка документации проекта (сама зависит от MyST, который, в свою очередь, построен
    поверх markdown-it-py — наглядный пример того, насколько плотно эта библиотека вплетена
    в собственную документацию executablebooks).
  - `testing` → `coverage`, `pytest`, `pytest-cov`, `pytest-regressions`, `pytest-timeout`,
    `requests`.
  - `benchmarking` → `psutil`, `pytest`, `pytest-benchmark`.
  - `profiling` → `gprof2dot`.
- `requires-python = ">=3.10"`.
- **Собственный бенчмарк-набор проекта** — каталог
  [`benchmarking/`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/benchmarking)
  в самом репозитории (не наш код, а код мейнтейнеров). Методология: `pytest-benchmark` гоняет
  `parser.render(spec_text)` на полном CommonMark spec-файле (`samples/spec.md`) — есть отдельный
  файл `bench_core.py` (только markdown-it-py, группа `"core"`, используется для отслеживания
  регрессий между версиями самой библиотеки) и `bench_packages.py`
  ([`bench_packages.py#L1-L78`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/benchmarking/bench_packages.py#L1-L78)),
  где та же самая задача (полный рендер в HTML) прогоняется через markdown-it-py,
  `markdown-it-pyrs` (Rust-реализация с тем же API), `mistune`, `commonmark`, `Python-Markdown`
  (в т.ч. с `extensions=["extra"]`), **`mistletoe`** и (если установлен `pandoc`) `panflute` —
  то есть мейнтейнеры сами держат mistletoe как контрольную точку сравнения производительности,
  что напрямую релевантно нашему исследованию. В самом репозитории на пине `v4.2.0` каталог
  `.benchmarks/` с сохранёнными прогонами пуст — то есть готовых цифр в коде нет, есть только
  инфраструктура для их получения; конкретные числа по всем библиотекам собираются отдельно в
  [`performance.md`](performance.md) этого проекта.
- **GitHub**: 1370 ★, 127 форков, 25 открытых issues, 20 watchers, MIT-лицензия, создан
  2020-03-25, последний push — 2026-09-21, репозиторий активен и не заархивирован.
- **Релизы**: 45 версий на PyPI, регулярный ритм (4.0.0 — 2024-08-10, 4.1.0 — 2025-05-06,
  4.2.0 — 2026-05-07 согласно
  [`CHANGELOG.md`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/CHANGELOG.md)).
  Компания разработчиков пересекается с мейнтейнерами `mdformat` и `mdit-py-plugins` — то есть
  весь стек «парсинг → плагины → форматирование обратно» держится одной и той же командой,
  что снижает риск рассинхронизации API между этими тремя пакетами.
- Часть организации executablebooks — используется как ядро парсинга в Jupyter Book / MyST,
  то есть имеет промышленную обкатку за пределами собственного репозитория.

## Парсинг и сборка markdown обратно

### Устройство: токены и конвейер правил

Парсер строится вокруг трёх последовательных стадий, каждая — независимый `Ruler` с
именованными правилами, которые можно включать/выключать/переставлять:

- **core** — `ParserCore`
  ([`parser_core.py#L26-L34`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/parser_core.py#L26-L34)):
  фиксированный список `normalize → block → inline → linkify → replacements → smartquotes → text_join`
  (имена подтверждены в
  [`rules_core/__init__.py`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_core/__init__.py#L1-L10)).
- **block** — `ParserBlock`, набор построчных правил (`fence`, `heading`, `blockquote`,
  `list`, `table`, …) в `markdown_it/rules_block/`.
- **inline** — `ParserInline`, построчные инлайн-правила (`emphasis`, `link`, `image`,
  `autolink`, `strikethrough`, …) в `markdown_it/rules_inline/`.

Результат разбора — плоский список объектов `Token`
([`token.py#L21-L76`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/token.py#L21-L76)),
это `@dataclass(slots=True)` с полями `type`, `tag`, `nesting` (`-1/0/1` — закрытие/самозакрытие/
открытие), `attrs`, `children`, `content`, `map` (номера строк исходника), `meta` (свободное поле
для данных плагинов). Для удобной навигации есть надстройка `SyntaxTreeNode`
([`tree.py#L23-L108`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/tree.py#L23-L108)),
которая склеивает пары `*_open`/`*_close` в настоящее дерево с `.children`, `.walk()`,
`.pretty()` и умеет обратно разворачиваться в плоский список токенов через `to_tokens()`
(но это разворачивание в токены, не в Markdown-текст).

### Критичный вывод: сборки обратно в Markdown нет

`markdown_it/renderer.py` содержит **единственный** класс рендерера — `RendererHTML`, и это
буквально прошито в код: `__output__ = "html"`
([`renderer.py#L28-L58`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/renderer.py#L28-L58)).
Метод `render()` проходит по токенам и для каждого типа вызывает функцию-правило, которая
возвращает HTML-фрагмент; никакого «Markdown-рендерера» в комплекте нет и в документации он
не упоминается. `MarkdownIt.render()` прямым текстом называет свой результат HTML:
«Render markdown string into html»
([`main.py#L275-L287`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/main.py#L275-L287)).

Это принципиально для нашей задачи: **markdown-it-py — вход в Markdown, но не выход из него**.
Именно этот пробел закрывает `mdformat` — он использует тот же токенайзер, но пишет свой
собственный набор правил рендеринга «токен → Markdown-текст» (см.
[`docs/references/md-libs/mdformat.md`](mdformat.md)). Для round-trip-сценария нашего бэкенда
(прочитать → изменить дерево → записать Markdown) сам markdown-it-py **не подходит без
mdformat поверх него** — это и продемонстрировано в
[`examples/markdown_it_py_roundtrip.py`](examples/markdown_it_py_roundtrip.py): шаг «добавить
блоки и сохранить» там сделан на уровне текста, а не дерева, с явным комментарием почему.

### Фронтматтер

Ядро не понимает YAML-фронтматтер вообще — ни как отдельный узел дерева, ни как опцию. Для
CommonMark-парсера это просто первая строка `---`, которая не образует валидный блочный
элемент верхнего уровня (в лучшем случае будет воспринята как `hr`, если реализация её не
проверяет отдельно). Фронтматтер обычно вырезают вручную до парсинга (как сделано в нашем
примере) либо через плагин `front_matter` из `mdit-py-plugins`, который просто вырезает блок и
кладёт его сырой YAML-текст в `token.meta`, не парся его — парсинг YAML всё равно остаётся на
вызывающей стороне.

## Расширяемость

Расширение живёт на уровне `Ruler`
([`ruler.py#L75-L189`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/ruler.py#L75-L189)):
у каждого из трёх конвейеров (`core`, `block`, `inline`) есть свой `Ruler` с методами
`push` (добавить в конец), `before(name, ...)` / `after(name, ...)` (вставить рядом с
существующим правилом по имени) и `at(name, ...)` (заменить). `MarkdownIt.use(plugin, ...)`
— просто сахар, вызывающий `plugin(md, *params, **options)`
([`main.py#L235-L250`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/main.py#L235-L250)),
то есть плагин — обычная функция, которая руками регистрирует свои правила через `md.inline.ruler`
/ `md.block.ruler` и, если нужно, добавляет функцию рендера через `md.add_render_rule(name, fn)`.

Готовый небольшой пример инлайн-правила — `autolink`
([`rules_inline/autolink.py`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_inline/autolink.py)):
проверяет символ в текущей позиции, при совпадении регэкспа кладёт токены через
`state.push(...)` и сдвигает `state.pos`, при несовпадении возвращает `False` и не трогает
состояние — это ровно тот шаблон, по которому будет писаться правило для `[[wikilink]]`.

### Реальный сторонний плагин как модель для wikilink-правила: `container`

`mdit_py_plugins.container.container_plugin` из установленного в исследовательском venv пакета
`mdit-py-plugins==0.6.1` (тот же код в репозитории —
[`mdit_py_plugins/container/index.py`](https://github.com/executablebooks/mdit-py-plugins/blob/v0.6.1/mdit_py_plugins/container/index.py))
— это блочный плагин, синтаксически близкий к нашему `::: note ... :::`, и удобная сквозная модель
для проектирования собственного правила:

- Сигнатура — `def container_plugin(md, name, marker=":", validate=None, render=None) -> None`
  (строка 20 файла) — та же форма `def plugin(md, *args, **opts) -> None`, что описана в спеках
  на плагины.
- Внутри объявлена построчная функция-правило `container_func(state, startLine, endLine, silent)`
  (строка 70). Она: (1) быстро проверяет первый символ строки на совпадение с маркером
  (`marker_char != state.src[start]` — строка 82); (2) считает длину маркера и сверяет число
  повторов с минимумом (`marker_count < min_markers` — строка 97); (3) в режиме `silent=True`
  сразу возвращает `True`/`False` без побочных эффектов — это фаза «быстрой проверки», которую
  парсер использует, чтобы решить, можно ли продолжать текущий контейнер (списки, цитаты и т. п.),
  не коммитя токены; (4) ищет строку с закрывающим маркером; (5) кладёт пару токенов
  `container_{name}_open` / `container_{name}_close` через `state.push(...)` (строки 168 и 176) и
  между ними рекурсивно вызывает `state.md.block.tokenize(state, startLine + 1, nextLine)` — то
  есть содержимое контейнера разбирается всем обычным блочным конвейером (абзацы, списки и т. д.
  внутри `::: note` работают как везде).
- Регистрация — в конце функции-плагина (строки 186-193):
  `md.block.ruler.before("fence", "container_" + name, container_func, {"alt": [...]})` вставляет
  правило перед `fence` в цепочке блочных правил, а два вызова `md.add_render_rule(f"container_{name}_open", render)`
  / `..._close` регистрируют HTML-рендер для пары токенов.

Это прямая модель для гипотетического инлайн-правила `[[wikilink]]`: по аналогии с
`container_func` мы бы зарегистрировали `md.inline.ruler.before("link", "wikilink", wikilink_rule)`
(перед `link`, чтобы `[[` не путалось с `[текст](...)`); правило проверяло бы
`state.src[state.pos:state.pos + 2] == "[["`, искало закрывающие `]]`, при удаче звало бы
`state.push("wikilink", "", 0)` с `token.meta = {"target": ...}` (self-closing токен, как `image`)
и сдвигало `state.pos` на длину совпадения, а рендер регистрировался бы через
`md.add_render_rule("wikilink", render_fn)` — ровно тот же трёхшаговый рецепт «быстрая проверка →
разбор и `state.push` → регистрация рендера», что и в `container_plugin`.

Пример уже встроенного, но опционального синтаксиса, близкого к нашим кастомным сниппетам —
**GitHub-style alerts** (`> [!NOTE] ...`), добавленные прямо в блочное правило `blockquote`
и включаемые опцией `alerts=True` в пресете `gfm-like2`
([`rules_block/blockquote.py#L276-L313`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_block/blockquote.py#L276-L313),
детектор — [`_detect_alert`, строки 346-366](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_block/blockquote.py#L346-L366)).
Важный нюанс, который мы поймали на своём тестовом файле: детектор требует, чтобы **вся**
первая строка цитаты после `> ` была ровно `[!TYPE]` — никакого текста заголовка после
скобки. Наш `> [!warning] Осторожно` (стиль Obsidian-колаутов, где после типа разрешён
произвольный заголовок) под это правило не подпадает и разбирается как обычная `blockquote`
— в этом легко убедиться, запустив [`examples/markdown_it_py_roundtrip.py`](examples/markdown_it_py_roundtrip.py),
он явно печатает `native_gfm_alert_tokens_found: 0`. Это конкретный пример того, что «похожий»
неофициальный диалект может не совпасть с готовым правилом даже на одну деталь синтаксиса —
для собственных колаутов/wiki-ссылок нам почти наверняка потребуется писать свой обработчик,
а не полагаться на встроенный.

Помимо `alerts`, ядро уже включает (но не всегда по умолчанию) таблицы, зачёркивание и
чек-листы задач — полный список опциональных «встроенных плагинов» и ссылка на внешний
`mdit-py-plugins` (definition lists, footnotes, front-matter, containers, LaTeX и т. д.)
приведены в
[`docs/plugins.md`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/docs/plugins.md).
Как пример стороннего плагина мы посмотрели `mdit_py_plugins.deflist` — он тоже просто
регистрирует блочное правило через `md.block.ruler.before(...)` и правило рендера через
`md.add_render_rule(...)`, никакой отдельной инфраструктуры не требуется.

## Типизация

- Пакет содержит маркер [`markdown_it/py.typed`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/py.typed)
  (PEP 561) — заявляет себя как полностью типизированный.
- Аннотации по факту качественные и активно используют современные конструкции:
  `Token` — типизированный `@dataclass(slots=True)` со строгими полями (например,
  `nesting: Literal[-1, 0, 1]`), `Ruler` и `Rule` — `Generic[RuleFuncTv]` с параметризацией по
  типу функции-правила (у core/block/inline разные сигнатуры состояний), в `main.py` для
  метода `__getitem__` расписаны `@overload` под каждый литерал ключа
  (`"inline"/"block"/"core"/"renderer"`), используется `TypedDict` (`RuleOptionsType`,
  `OptionsDict`).
- В CHANGELOG отдельно фигурируют записи вида «Add typing to Scanner» — типизация
  поддерживается как отдельная область работ, а не как разовая формальность.
- Итог: одна из лучше всего типизированных библиотек в этом сравнении, mypy практически не
  ругается на прикладной код поверх публичного API.

## Ссылки на исходный код

- Токен и его поля: [`markdown_it/token.py#L21-L76`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/token.py#L21-L76)
- Дерево токенов: [`markdown_it/tree.py#L23-L108`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/tree.py#L23-L108)
- Единственный рендерер, только HTML: [`markdown_it/renderer.py#L28-L58`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/renderer.py#L28-L58)
- `MarkdownIt.__init__` / `use` / `render`: [`markdown_it/main.py#L34-L66`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/main.py#L34-L66), [`#L235-L250`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/main.py#L235-L250), [`#L275-L287`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/main.py#L275-L287)
- Механизм правил (`Ruler`): [`markdown_it/ruler.py#L75-L189`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/ruler.py#L75-L189)
- Порядок core-правил: [`markdown_it/parser_core.py#L26-L34`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/parser_core.py#L26-L34)
- Пример инлайн-правила: [`markdown_it/rules_inline/autolink.py`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_inline/autolink.py)
- Пример стороннего блочного плагина (`mdit-py-plugins==0.6.1`), модель для wikilink-правила: [`mdit_py_plugins/container/index.py`](https://github.com/executablebooks/mdit-py-plugins/blob/v0.6.1/mdit_py_plugins/container/index.py)
- GFM alerts и их ограничение: [`markdown_it/rules_block/blockquote.py#L276-L366`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/rules_block/blockquote.py#L276-L366)
- Пресеты (`gfm-like`, `gfm-like2`): [`markdown_it/presets/__init__.py`](https://github.com/executablebooks/markdown-it-py/blob/36c5f547144df2d01970a5792d68c71a3380b227/markdown_it/presets/__init__.py)
- Наш пример: [`examples/markdown_it_py_roundtrip.py`](examples/markdown_it_py_roundtrip.py)
