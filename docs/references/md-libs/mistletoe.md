# mistletoe

Репозиторий: <https://github.com/miyuchina/mistletoe>. Исследование опирается на исходный код
и документацию, зафиксированные на теге `v1.6.0`, коммит
[`70cced1`](https://github.com/miyuchina/mistletoe/commit/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7)
(PyPI: `mistletoe==1.6.0`).

## Суть

mistletoe — чистый Python-парсер Markdown, спроектированный вокруг трёх целей: скорость,
соответствие спецификации [CommonMark](https://spec.commonmark.org/) и лёгкая расширяемость через
дерево токенов (AST). Парсинг двухфазный: сначала документ разбирается на блочные токены
(`BlockToken`), затем содержимое каждого листового блочного токена разбирается на span-токены
(`SpanToken`, инлайновая разметка — жирный текст, ссылки, код и т.д.). Получившееся дерево токенов
не привязано к конкретному выходному формату — за преобразование дерева в текст отвечает отдельный
класс `Renderer`, который можно подменить (README прямо называет это ключевой идеей библиотеки):

> "Parsing Markdown into an abstract syntax tree also allows us to swap out renderers for
> different output formats, without touching any of the core components."
> — [README.md#L14-L16](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/README.md#L14-L16)

В комплекте четыре "основных" рендерера — HTML, LaTeX, AST (для отладки) и **Markdown** (для
round-trip и программных правок документа) — и ещё шесть в `mistletoe/contrib/` (MathJax, Pygments,
TOC, GitHub-wiki-ссылки, Jira, XWiki, даже игрушечный Scheme-интерпретатор), которые служат живыми
примерами того, как писать свой рендерер/токен.
[README.md#L38-L59](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/README.md#L38-L59)

## Зависимости и поддержка сообществом

- **Зависимости времени выполнения: отсутствуют.** `setup.py` не содержит `install_requires`,
  только `packages`/`entry_points`/`classifiers`:
  [setup.py](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/setup.py#L1-L34).
  PyPI подтверждает: `requires_dist` пуст. Это самая "лёгкая" из четырёх исследуемых библиотек с
  точки зрения дерева зависимостей — важно для read-mostly бэкенда, который сам становится
  зависимостью Django-проектов.
- **Python:** объявлена поддержка `~=3.5` (очень широкий диапазон, включая устаревшие версии), но
  классификаторы доходят до 3.14 и PyPy — библиотека активно тестируется на новых версиях, несмотря
  на низкую формальную планку.
- **Лицензия:** MIT.
- **Активность:** 1063 звезды, 139 форков, 45 открытых issues, 18 наблюдателей (снимок на
  2026-09-27); последний пуш — 2026-09-16, т.е. проект живой. 33 релиза на PyPI, текущая версия
  1.6.0. Проект существует с 2017 года, MIT-лицензия не менялась.
- **CI/качество:** в README — бейджи GitHub Actions и Coveralls, то есть покрытие тестами
  измеряется и видно публично.
- **Триаж issues — смешанная картина, а не явное запустение.** Выборка открытых issues на
  2026-09-27 (через веб-интерфейс GitHub) показывает как свежую активность (#230, #288, #258, #290
  обновлялись 6–9 сентября 2026), так и застоявшиеся тикеты (например, отчёт об XSS-уязвимости
  [#269](https://github.com/miyuchina/mistletoe/issues/269) от мая 2026 и фича-реквест
  [#144](https://github.com/miyuchina/mistletoe/issues/144), которому больше 4 лет). История
  коммитов (`git log`) при этом плотная: с версии 1.0.0 (январь 2023) до 1.6.0 (июль 2026) вышло 6
  минорных релизов примерно раз в 2–8 месяцев, последние фиксы — `fix: guard remove_token against
  duplicate removal`, `fix: avoid crash on overlapping delimiters` — датированы уже 2026 годом,
  т.е. код продолжают чинить.
- **Существенный риск для дальнейшей поддержки:** в issue
  [#288 "Looking for new maintainer(s)"](https://github.com/miyuchina/mistletoe/issues/288)
  (10 августа 2026) действующий мейнтейнер `pbodnar` (тот самый автор коммита версии 1.6.0) объявил,
  что готовится передать проект: "my life priorities have shifted over the years. So the time has
  come to pass the baton to someone else." Автор оригинального пакета (`miyuchina`) согласился
  выдать права преемнику, как только он найдётся; на момент проверки issue открыт, преемник не
  назначен. Для read-mostly зависимости это не блокер прямо сейчас (код стабилен, лицензия не
  изменится), но это стоит учитывать в горизонте 1–2 лет: активность может резко просесть, если
  замена не найдётся.
- **Важный нюанс из первых уст:** собственный файл
  [performance.md](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/performance.md#L1-L30)
  честно признаёт, что заголовок README "the fastest CommonMark-compliant parser" уже не совсем
  соответствует действительности: по их собственным замерам Mistune (не входит в наш список)
  сейчас обгоняет mistletoe, потому что жертвует частью соответствия спецификации ради скорости.
  Авторы объясняют это осознанным компромиссом в пользу корректности разбора (пример с
  `***foo** bar*` из спецификации, где упрощённые парсеры дают неверный результат). Это полезный
  сигнал: числа "самый быстрый" в README нужно всегда перепроверять собственным бенчмарком (см.
  [performance.md](performance.md) в этой директории).

## Парсинг и сборка markdown обратно

### Модель токенов

- `Token` ([token.py#L29-L99](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/token.py#L29-L99)) —
  общий предок. Даёт `parent`/`children` (сеттер `children` сам проставляет `_parent` каждому
  ребёнку) и generic `__repr__`, управляемый атрибутом класса `repr_attributes`.
- `BlockToken` (`block_token.py`) — блочные узлы: `Document`, `Heading`, `Paragraph`, `CodeFence`,
  `Quote`, `List`, `Table`, `ThematicBreak` и т.д. Каждый листовой токен либо хранит `content`
  (строку до внутреннего парсинга инлайнов), либо сразу список span-токенов в `children`.
  Пример — `Heading`:
  [block_token.py#L164-L179](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/block_token.py#L164-L179),
  `CodeFence` (у него `.language` и один child-`RawText`):
  [block_token.py#L421-L436](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/block_token.py#L421-L436).
- `SpanToken` (`span_token.py`) — инлайновые узлы: `Strong`, `Emphasis`, `InlineCode`, `Link`,
  `Image`, `AutoLink`, `RawText` и т.д. У span-токенов есть `pattern` (скомпилированный regex),
  `parse_inner`/`parse_group`, `precedence` — движок разбора инлайнов по очереди прогоняет
  зарегистрированные типы токенов по тексту.
- `Document` — корневой блочный токен, хранит ссылки-определения (`footnotes`) для reference-style
  ссылок.

### Официальный round-trip рендерер

Ключевая находка для наших целей: mistletoe поставляет `mistletoe.markdown_renderer.MarkdownRenderer`
— рендерер, спроектированный именно для **markdown → AST → markdown** с минимальными потерями:

> "Designed to make as "clean" a roundtrip as possible, markdown -> parsing -> rendering ->
> markdown, except for nonessential whitespace."
> — [markdown_renderer.py#L83-L91](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/markdown_renderer.py#L83-L91)

Как он это делает:

- Дополнительно включает в парсинг `HtmlBlock`/`HtmlSpan` (сырые HTML-вставки сохраняются как
  есть), а также собственные служебные токены `BlankLine` (пустая строка как узел дерева, чтобы её
  можно было воспроизвести обратно) и `LinkReferenceDefinitionBlock`/`LinkReferenceDefinition`
  (reference-style `[label]: url "title"` не теряются при рендере) —
  [markdown_renderer.py#L13-L123](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/markdown_renderer.py#L13-L123).
- Блочные узлы рендерятся в списки строк, span-узлы — в поток объектов `Fragment` (кусочек текста +
  метаданные вроде `wordwrap=True`), которые затем собираются в строки с учётом (опционального)
  переноса по длине строки —
  [markdown_renderer.py#L69-L81](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/markdown_renderer.py#L69-L81),
  [render_raw_text/render_strong и др.](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/markdown_renderer.py#L148-L167).
- Два режима: сохранять исходное форматирование как можно точнее (`normalize_whitespace=False`,
  по умолчанию) или привести к единому стилю/перенести по `max_line_length` — удобно для функции
  "причесать" файл, а не только для программных правок.
- **Проверено на практике** (см. `examples/mistletoe_roundtrip.py` в этой же директории): фенс-код,
  списки, обычные абзацы, `> blockquote`-каллаут и даже полностью нестандартный `::: note ... :::`
  и wiki-ссылки `[[...]]`/`![[...]]` (которые mistletoe не распознаёт как разметку, см. ниже)
  сохраняются побайтово идентично при цикле разбор → рендер, если сам документ не редактировался.
  Это самый сильный результат round-trip среди четырёх библиотек: у остальных либо нет
  официального markdown-рендерера вовсе (markdown-it-py), либо перезапись документа осознанно
  нормализует стиль (mdformat, отчасти marko).

### Прочие рендереры как база для сравнения

- `HtmlRenderer` — рендер в HTML, поведение по умолчанию для `mistletoe.markdown(text)`
  ([__init__.py#L18-L27](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/__init__.py#L18-L27)).
- `ASTRenderer` — сериализует дерево токенов в JSON, удобно для отладки/тестов, но не для
  продакшн-парсинга наших моделей.
- `LaTeXRenderer` — показывает, что тот же AST одинаково хорошо ложится на совершенно другой
  целевой формат.

## Расширяемость (важно для будущих wiki-ссылок)

Механизм регистрации пользовательских токенов — это именно то место, где в нашем бэкенде будет
жить поддержка `[[wiki-ссылок]]` между файлами репозитория, если мы решим делать это на mistletoe.

1. **Токен** — обычный класс-наследник `SpanToken` (или `BlockToken`) с атрибутом `pattern`
   (regex) и `__init__(self, match)`. В пакете уже есть готовый образец именно такого
   расширения — `mistletoe.contrib.github_wiki.GithubWiki`, распознающий `[[target|text]]`:
   [contrib/github_wiki.py#L1-L35](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/contrib/github_wiki.py#L1-L35).
   `examples/mistletoe_roundtrip.py` в этой директории идёт по тому же пути и добавляет токен
   `WikiLink` под синтаксис Obsidian `[[Заготовки/Бульон]]` (без `|`).
2. **Регистрация** — токен передаётся *args в конструктор рендерера
   (`SomeRenderer(WikiLink, ...)` → `BaseRenderer.__init__(*extras)`), который сам вызывает
   `span_token.add_token`/`block_token.add_token`, вставляя класс в глобальный список типов токенов
   на время работы рендерера (как context manager — `__exit__` откатывает список обратно):
   [base_renderer.py#L46-L83](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/base_renderer.py#L46-L83),
   [span_token.py#L34-L63](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/span_token.py#L34-L63).
3. **Рендер-метод** — по соглашению имён `render_<snake_case(ClassName)>`
   (`BaseRenderer._cls_to_func`,
   [base_renderer.py#L127-L130](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/base_renderer.py#L127-L130)),
   его нужно определить в подклассе рендерера — то есть кастомный токен обязательно "привязан" к
   конкретному рендереру (для HTML и для Markdown нужно по своему методу, как показано в примере).

Итог: mistletoe даёт, пожалуй, самый прямой и задокументированный путь к кастомному
`[[wiki-ссылка]]`-токену среди всех четырёх библиотек — есть готовый образец в самом пакете, и он
уже почти буквально то, что нужно (осталось изменить regex под `[[путь]]`/`[[путь|текст]]` и
научить резолвить `target` в путь до файла в репозитории). Минус — привязка токена к конкретному
рендереру означает, что при добавлении собственного span-токена нужно определить его отрисовку
отдельно и для HTML-предпросмотра, и для `MarkdownRenderer` (см. `WikiLinkRenderer` в примере).

## Типизация

- Пакет несёт маркер [PEP 561](https://peps.python.org/pep-0561/) —
  `mistletoe/py.typed` присутствует и указан в `package_data` в `setup.py`
  ([setup.py#L1-L34](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/setup.py#L1-L34)),
  так что mypy подхватит аннотации напрямую из исходников (stub-пакет не нужен).
- Аннотации на практике **частичные**: `typing` импортируется только в четырёх модулях —
  `token.py`, `block_token.py` (только сигнатура `Document.__init__`), `markdown_renderer.py`,
  `__init__.py` — и почти всегда на уровне "рамочного" кода (базовые классы, публичные
  точки входа). Конкретные конструкторы токенов (`Heading.__init__(self, match)`,
  `CodeFence.__init__(self, match)` и т.п.) типов не имеют — `match` в них на самом деле результат
  внутреннего тюпла/regex-групп, а не `re.Match`, и типизировать это без `TypedDict`/`overload`
  было бы громоздко. `BaseRenderer.render_*` методы, напротив, аннотированы почти полностью
  (`token: block_token.Heading -> str` и т.д.,
  [base_renderer.py#L147-L206](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/base_renderer.py#L147-L206)).
- На практике: `mypy` не будет ругаться на отсутствующие стабы, но и не даст сильных гарантий по
  собственноручно написанным кастомным токенам — их атрибуты (`self.target` и т.п.) появляются
  динамически в `__init__` без объявления в теле класса, из-за чего mypy в строгом режиме потребует
  явных аннотаций атрибутов в наших собственных подклассах (это не проблема mistletoe, а следствие
  паттерна "duck typing через match").

## Пример интерфейса

Рабочий скрипт: [`examples/mistletoe_roundtrip.py`](examples/mistletoe_roundtrip.py). Он:

1. вручную отделяет YAML-frontmatter (mistletoe, как и остальные три библиотеки, не умеет его
   парсить) и парсит его через PyYAML;
2. разбирает тело файла в `Document` и достаёт заголовки, фенс-код-блоки;
3. показывает как есть (без расширений) что `[[wikilink]]`, `![[embed]]`, `::: note :::` и
   `> [!warning]`-каллаут — это просто текст внутри `Paragraph`/`Quote`, без специального узла;
4. регистрирует кастомный `WikiLink`-токен (по образцу `contrib/github_wiki.py`) и парсит ещё раз,
   чтобы показать, что `[[...]]` теперь находится как отдельный узел;
5. добавляет новый раздел `## Заметки скрипта` с JSON-блоком статистики и поле `processed_by` в
   frontmatter;
6. рендерит изменённое дерево обратно в Markdown через `MarkdownRenderer` и пишет результат в
   `examples/sample.mistletoe.out.md`.

Запуск: `uv run docs/references/md-libs/examples/mistletoe_roundtrip.py` (или через venv-python
напрямую). Наблюдение из фактического прогона: всё содержимое, включая нестандартные
`:::`/wiki-конструкции, воспроизводится побайтово (не считая добавленных скриптом изменений).

## Ссылки на исходный код

- [`mistletoe/token.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/token.py) — базовый класс `Token`.
- [`mistletoe/block_token.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/block_token.py) — блочные токены, `Document`.
- [`mistletoe/span_token.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/span_token.py) — инлайн-токены, `add_token`/`remove_token`.
- [`mistletoe/base_renderer.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/base_renderer.py) — `render_map`, наименование `render_*`, регистрация extras.
- [`mistletoe/markdown_renderer.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/markdown_renderer.py) — round-trip рендерер в Markdown.
- [`mistletoe/contrib/github_wiki.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/mistletoe/contrib/github_wiki.py) — готовый пример `[[wiki]]`-токена.
- [`setup.py`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/setup.py) — зависимости, классификаторы, `py.typed`.
- [`performance.md`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/performance.md) — собственные замеры авторов и честная оговорка про Mistune.
- [`README.md`](https://github.com/miyuchina/mistletoe/blob/70cced16f78f06e1f3b7c6427f6b30839c4bb1b7/README.md) — обзор возможностей, список рендереров.
- [issue #288 "Looking for new maintainer(s)"](https://github.com/miyuchina/mistletoe/issues/288) — действующий мейнтейнер ищет преемника.
- [issue #269, отчёт об XSS](https://github.com/miyuchina/mistletoe/issues/269) — пример застоявшегося тикета в бэклоге.
