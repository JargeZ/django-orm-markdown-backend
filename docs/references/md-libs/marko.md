# marko

- Репозиторий: <https://github.com/frostming/marko>
- Зафиксированная версия: `v2.2.4`, коммит
  [`fb4c770`](https://github.com/frostming/marko/commit/fb4c770528a0c21a82dbc17178be1017cf4547b2)
  (PyPI: `marko==2.2.4`)
- Лицензия: MIT
- Документация: <https://marko-py.readthedocs.io>

## Суть

marko — CommonMark/GFM-совместимый парсер, чья заявленная главная особенность — расширяемость.
Заголовок README на самом верху репозитория так и звучит:

> A markdown parser with high extensibility.
> — [README.md#L1-L4](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/README.md#L1-L4)
> (то же самое — в `description` пакета в
> [`pyproject.toml#L17`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml#L17))

В отличие от mistletoe (тоже token/AST-based) marko строит расширения не через "голые" классы
токенов, а через формальный объект-расширение (`MarkoExtension`), который одновременно поставляет
новые элементы AST **и** миксины для парсера/рендерера — то есть расширение мыслится как единый
пакет "синтаксис + как минимум один способ его отрендерить", а не два независимых куска кода,
которые нужно вручную соединять (как в mistletoe, где кастомный токен передаётся в конструктор
рендерера как позиционный аргумент).

Встроенные расширения в `marko/ext/` — это одновременно и продакшн-функциональность, и живые
образцы для написания своих:

- `gfm/` — таблицы, зачёркивание, автоссылки, чеклисты (полный GFM поверх базового CommonMark);
- `footnote.py` — сноски (`[^1]`), разобран подробно ниже;
- `toc.py` — оглавление (использует опциональный `python-slugify`);
- `codehilite.py` — подсветка синтаксиса в блоках кода через `pygments`;
- `pangu.py` — автоматическая расстановка пробелов между CJK-текстом и латиницей/цифрами;
- `latex_renderer.py` — ещё один рендерер (не просто расширение синтаксиса, а альтернативный
  бэкенд вывода, как `LaTeXRenderer` у mistletoe).

## Зависимости и поддержка сообществом

- **Обязательных рантайм-зависимостей нет**: `pyproject.toml` объявляет `dependencies = []`
  ([pyproject.toml#L13](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml#L13)).
  Три опциональных экстра — `toc` → `python-slugify` (генерация якорей заголовков), `codehilite` →
  `pygments` (подсветка кода), `repr` → `objprint` (более читаемый `__repr__` элементов AST, см.
  `element.py` ниже) —
  [pyproject.toml#L33-L36](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml#L33-L36).
  По количеству зависимостей marko в той же весовой категории, что и mistletoe (обе — ноль).
- `requires-python = ">=3.9"`; классификаторы доходят до 3.14 —
  [pyproject.toml#L9-L21](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml#L9-L21).
- **GitHub**: 469 звёзд, 55 форков, MIT, создан 2018-08-06, последний push — 2026-09-08, не заброшен.
  Всего 2 открытых issue на момент снимка (2026-09-27) — на первый взгляд похоже на "забыли", но
  прямая проверка через GitHub API опровергает это: **90 закрытых issue**, причём последние по
  времени закрытия — не мелочи, а нетривиальные баги и security-фикс: `CVE Vulnerability Report:
  Cross-Site Scripting (XSS) in marko` (закрыт 2026-04-17), `Infinite loop` при ненормализованных
  переносах строк (закрыт тем же днём), `marko.parse has quadratic time for some input` (закрыт
  2026-06-01), и совсем недавний `[FEAT] Source mapping info` (закрыт 2026-08-12, вылился в
  `source_span`/`syntax_spans` на каждом элементе AST — см. `element.py` ниже). Журнал коммитов
  подтверждает ту же картину:
  [`fix: restore Python 3.9 compatibility`](https://github.com/frostming/marko/commit/fb4c770528a0c21a82dbc17178be1017cf4547b2),
  [`feat: Implement source mapping for elements and enhance inline parsing (#275)`](https://github.com/frostming/marko/commit/5456f1f),
  [`fix: preserve loose list spacing in MarkdownRenderer (#272)`](https://github.com/frostming/marko/commit/c898b78),
  [`Fix quadratic-time linebreak parsing (#268)`](https://github.com/frostming/marko/commit/5fcfc0d)
  — то есть низкое число открытых issue здесь означает **быструю триажу и закрытие**, а не
  отсутствие активности. 47 релизов на PyPI.
- **Автор** — Frost Ming, он же автор и активный мейнтейнер [PDM](https://github.com/pdm-project/pdm)
  (популярный менеджер пакетов/окружений Python) — сильный сигнал качества сопровождения:
  человек поддерживает крупный, широко используемый инструмент экосистемы Python, а не только
  marko в одиночку.
- Лицензия MIT, `Development Status :: 5 - Production/Stable` в классификаторах
  ([pyproject.toml#L19](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml#L19)).

## Парсинг и сборка markdown обратно

### Конвейер: `Markdown` = `Parser` + `Renderer`

Класс `Markdown` — тонкая обвязка, которая берёт класс парсера (по умолчанию `Parser`) и класс
рендерера (по умолчанию `HTMLRenderer`), опционально примешивает расширения и даёт
`parse()`/`render()`/`convert()`:

```python
def __init__(
    self,
    parser: type[Parser] = Parser,
    renderer: type[Renderer] = HTMLRenderer,
    extensions: Iterable[str | MarkoExtension] | None = None,
) -> None: ...
```

([`marko/__init__.py#L51-L70`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/__init__.py#L51-L70))

Настройка расширений откладывается до первого вызова (`_setup_extensions`, ленивая инициализация,
после которой `use()` бросает `SetupDone`) и **динамически создаёт классы** через
`type("_Parser", tuple(mixins) + (base,), {})` — то есть расширения работают через классическое
множественное наследование (mixin), собираемое во время выполнения:
[`marko/__init__.py#L93-L111`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/__init__.py#L93-L111).
Порядок расширений имеет значение — более ранние получают более высокий приоритет в MRO
(явно задокументировано в docstring `use()`,
[`__init__.py#L72-L82`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/__init__.py#L72-L82)).

`Parser.parse_source` перебирает зарегистрированные типы блочных элементов, отсортированные по
`priority` (по убыванию), и для каждой позиции источника берёт первый подошедший
(`ele_type.match(source)` → `ele_type.parse(source)`):
[`marko/parser.py#L71-L93`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/parser.py#L71-L93).
Инлайн-парсинг откладывается до момента, когда весь документ уже разобран на блоки (чтобы
reference-style ссылки, определённые ниже по документу, уже были известны) —
[`marko/parser.py#L95-L112`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/parser.py#L95-L112).

### `Element`/`BlockElement`/`InlineElement`

Общий предок `Element` ([`marko/element.py#L91-L165`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/element.py#L91-L165))
даёт: `get_type(snake_case=...)` (имя класса → имя типа элемента, с оглядкой на `override`, см.
ниже), `__repr__` (использует необязательный `objprint`, если установлен экстра `repr`), и — что
особенно интересно и **появилось совсем недавно** (issue "Source mapping info", закрыт
2026-08-12) — `source_span`/`syntax_spans`: точные индексы элемента и его "синтаксических" (не
содержательных) кусков в исходном тексте после нормализации. Это прямо релевантно для round-trip
сценариев: имея `source_span`, можно резать/склеивать исходный markdown-текст на границах
элементов, не полагаясь только на рендерер.

`InlineElement` ([`marko/inline.py#L33-L88`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/inline.py#L33-L88))
задаёт контракт для инлайн-токена: `pattern` (regex или строка, компилируется лениво),
`priority` (по умолчанию 5), `parse_children`/`parse_group` (нужно ли рекурсивно разбирать
захваченную группу как вложенные инлайны), `virtual` (элемент не участвует в поиске сам по себе, а
производится другим элементом), `override` (заменяет собой родительский класс при том же имени
типа). `find(cls, text, *, source)` по умолчанию — просто `pattern.finditer(text)`. `BlockElement`
в `marko/block.py` устроен аналогично (`match(source)`/`parse(source)`, `priority`, `virtual`).

### Официальный round-trip рендерер

Ключевая находка, как и у mistletoe: marko поставляет `marko.md_renderer.MarkdownRenderer` —
самостоятельный, официальный рендерер AST **обратно в Markdown**, а не только в HTML:

> Render the AST back to markdown document. It is useful for, e.g. merging sections and
> formatting documents.
> — [md_renderer.py#L17-L23](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/md_renderer.py#L17-L23)

Устройство: рендерер держит два строковых префикса — `_prefix` (для текущей строки) и
`_second_prefix` (для последующих строк того же контейнера) — которые аккумулируются через
контекстный менеджер `container()` при рекурсивном спуске в списки/цитаты, так что вложенность
списков и `> `-цитат воспроизводится накоплением префиксов, а не постфактум-отступом:
[md_renderer.py#L35-L74](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/md_renderer.py#L35-L74).
Практическое наблюдение из своего же CHANGELOG — `fix: preserve loose list spacing in
MarkdownRenderer (#272)` — показывает, что "loose"/"tight" список (наличие пустых строк между
пунктами) когда-то терялся при round-trip и был осознанно исправлен, то есть авторы относятся к
верности round-trip как к тестируемому контракту, а не к побочному эффекту.

Мы проверили это эмпирически (`examples/marko_roundtrip.py`, см. ниже, раздел "Пример интерфейса"):
фенс-код, списки, `> [!warning]`-каллаут (это валидный CommonMark blockquote, marko не различает
его особый смысл — просто рендерит `> `-префиксом) и добавленный скриптом новый раздел проходят
цикл разбор → рендер без потери структуры. Нестандартные `[[wikilink]]`/`::: note :::` тоже
"выживают" — но **только** как текстовый мусор внутри параграфа: без расширения marko не знает про
них, поэтому в `render_raw_text` они проходят как обычный текст (за вычетом функции `pangu`,
которая трогает только CJK/латиницу-цифры).

Один нюанс round-trip'а, замеченный именно на нашем каллауте (`sample.marko.out.md`, строки 39-40):
исходный двухстрочный `> [!warning] Осторожно\n> Свёкла сильно красит...` после цикла
разбор → рендер теряет `> ` у второй строки — `MarkdownRenderer` печатает префикс только на первой
строке абзаца внутри цитаты, а не на каждой физической строке. Смысл документа не меняется
(CommonMark продолжает читать вторую строку как ту же цитату по правилу lazy continuation), но
байтовый diff в git — не пустой, хотя семантика не изменилась. Для нашего read-mostly бэкенда,
где "лишний" diff при простом чтении/пересохранении файла — нежелательное поведение (ср. с
явным приоритетом mdformat на минимальные diff'ы, `mdformat.md`), это конкретный аргумент **в
пользу** пары markdown-it-py/mdformat перед marko, если ключевым критерием станет байтовая
стабильность round-trip, а не просто структурная эквивалентность.

Другие рендереры для сравнения: `HTMLRenderer` (по умолчанию,
[`html_renderer.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/html_renderer.py)),
`ASTRenderer`/`XMLRenderer` (сериализация дерева для отладки,
[`ast_renderer.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ast_renderer.py)),
`ext/latex_renderer.py` (LaTeX, по аналогии с mistletoe).

### Базовый `Renderer` и диспетчеризация по имени

Как и у mistletoe, диспетчеризация "тип элемента → метод рендера" идёт по соглашению имён:
`render_<snake_case(ClassName)>`, с фолбэком на `render_children`, если такого метода нет —
[`renderer.py#L57-L80`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/renderer.py#L57-L80).
Разница с mistletoe: у marko это заложено в *единственный* базовый класс `Renderer`, а не
переопределяется в каждом рендерере отдельно, и есть флаг `delegate`/декоратор `@force_delegate`
для управления тем, участвует ли конкретный рендер-метод при смешивании (mixin) нескольких
рендереров — что напрямую нужно расширениям (см. ниже).

## Расширяемость

Это область, где marko отличается от остальных трёх сильнее всего — расширение оформлено как один
объект-контракт, а не как набор слабо связанных ручных шагов:

```python
@dataclasses.dataclass(frozen=True)
class MarkoExtension:
    parser_mixins: list[type] = dataclasses.field(default_factory=list)
    renderer_mixins: list[type] = dataclasses.field(default_factory=list)
    elements: list[type[Element]] = dataclasses.field(default_factory=list)
```

([`marko/helpers.py#L111-L115`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/helpers.py#L111-L115))

Использование — `Markdown(extensions=["footnote"])` или `Markdown(extensions=[my_ext])`; строки
разрешаются через `load_extension`, который сначала пробует `marko.ext.<name>.make_extension()`
([`helpers.py#L118-L139`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/helpers.py#L118-L139)).

### Разобранный образец: `marko.ext.footnote`

Полностью прочитан
([`marko/ext/footnote.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py)) —
лучшая модель для будущего `[[wikilink]]`-расширения, потому что решает ровно ту же задачу
(новый инлайн-синтаксис, который должен отрисовываться по-разному для HTML и для Markdown):

1. **Элементы** — `FootnoteDef(BlockElement)` и `FootnoteRef(InlineElement)`, плюс
   переопределённый `Document` (добавляет поле `footnotes: dict`, где копятся определения по мере
   парсинга блоков — типичный паттерн "состояние на корне дерева, доступное поздним инлайн-стадиям
   парсинга").
2. **Рендер-миксин** — `FootnoteRendererMixin`, который для **одного и того же** элемента
   `FootnoteRef` регистрирует **два разных** тела рендер-метода через дескриптор
   `render_dispatch`/`.dispatch(...)`:

   ```python
   @helpers.render_dispatch(HTMLRenderer)
   def render_footnote_ref(self, element): ...  # <sup><a href="#fn-...">N</a></sup>


   @render_footnote_ref.dispatch(MarkdownRenderer)
   def render_footnote_ref(self, element):
       return f"[^{element.label}]"
   ```

   ([`ext/footnote.py#L73-L88`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py#L73-L88))

   Механизм — дескриптор `_RendererDispatcher` в `helpers.py`: он хранит словарь
   `{тип-рендерера-или-кортеж-типов: функция}`, а его `__get__` во время обращения к атрибуту
   смотрит на реальный класс текущего рендерера (`isinstance(obj, types)`) и возвращает нужную
   реализацию; если совпадения нет — идёт вверх по MRO (`super_render`), а для `ASTRenderer`/
   `XMLRenderer` есть встроенный дефолт (`render_ast` = просто рендерит детей)
   ([`helpers.py#L142-L221`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/helpers.py#L142-L221)).
   Практический вывод: **один и тот же класс расширения корректно работает и с
   `Markdown()` (HTML), и с `Markdown(renderer=MarkdownRenderer)` (round-trip)** — ровно то, что
   нужно нашему кастомному `[[wikilink]]`: показывать `<a href="...">` в предпросмотре, но
   сохранять буквальный `[[Заготовки/Бульон]]` при записи файла обратно.
3. **Регистрация** — `make_extension()` в конце модуля возвращает
   `MarkoExtension(elements=[Document, FootnoteDef, FootnoteRef], renderer_mixins=[FootnoteRendererMixin])`
   ([`ext/footnote.py#L118-L121`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py#L118-L121)).
   `Document` в списке элементов — пример `override=False` обычного добавления нового элемента,
   переопределяющего встроенный `block.Document` через приоритет `find`/порядок разрешения типов
   в `Parser.add_element` (по `get_type()` — то есть новый `Document` **заменяет** ключ
   `"Document"` в реестре парсера).

### Применимо к `[[wikilink]]`

По образцу footnote: `WikiLink(InlineElement)` с `pattern = re.compile(r"\[\[\s*([^\n|\]]+?)\s*\]\]")`,
без `parse_children` (весь текст внутри — не markdown, а путь к файлу); миксин с
`@helpers.render_dispatch(HTMLRenderer)` → `<a href="...">` (после резолва пути в бэкенде) и
`.dispatch(MarkdownRenderer)` → буквальный `f"[[{element.target}]]"`. Мы реализовали ровно это в
`examples/marko_roundtrip.py` (см. ниже) — работает предсказуемо и без сюрпризов, что подтверждает
вывод: у marko это, пожалуй, наиболее формально оформленный (в сравнении с mistletoe и
markdown-it-py) механизм расширения именно для случая "нужно разное поведение для
предпросмотра и для записи обратно в файл".

## Типизация

- Пакет несёт маркер PEP 561 —
  [`marko/py.typed`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/py.typed).
- Аннотации по всему ядру полные и современные: `from __future__ import annotations` почти
  везде, `Generic`/`TypeVar` в `helpers.py` (`_RendererDispatcher(Generic[T, ElementT, U])`,
  где `T` — тип рендерера, `ElementT` — тип элемента, `U` — тип результата рендера),
  `@overload` для `__get__`/`_SourceMap.__getitem__`
  ([`element.py#L47-L53`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/element.py#L47-L53),
  [`helpers.py#L185-L198`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/helpers.py#L185-L198)).
- Есть отдельные `# type: ignore[attr-defined]` в ровно двух местах `renderer.py`, оба — законный
  monkey-patch стандартной библиотеки (`html._charref`, приватный атрибут `html.escape`, временно
  подменяемый на время рендера) —
  [`renderer.py#L16`, `#L50`, `#L54`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/renderer.py#L16-L54).
  Не признак небрежной типизации, а честная пометка неизбежного нарушения приватности stdlib.
- **Важный нюанс именно для динамической диспетчеризации по имени.** Оба механизма marko —
  "найти `render_<snake_case>` по имени класса" (`Renderer.render`,
  [`renderer.py#L73-L79`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/renderer.py#L73-L79))
  и `_RendererDispatcher.__get__`, выбирающий реализацию по `isinstance(obj, types)` во время
  выполнения — принципиально непрозрачны для статического анализа: mypy не может проверить, что
  для каждого зарегистрированного элемента у каждого используемого рендерера действительно есть
  подходящий `render_*`-метод (несовпадение проявится только в рантайме как
  `render_children`-фолбэк, без ошибки). Сам `_RendererDispatcher` внутри себя типизирован
  образцово (Generic + overload, см. выше) — непрозрачность у **потребителей** API (наши
  собственные расширения), а не в реализации библиотеки.
- Итог: типизация ядра на уровне markdown-it-py — полная, современная, с продуманными Generic; но
  ключевой публичный API для написания расширений (соглашение об именах методов, `MarkoExtension`
  со списками произвольных классов-миксинов) статически не проверяем в принципе — это плата за
  простоту синтаксиса расширения, а не недостаток именно типизации библиотеки.

## Пример интерфейса

Рабочий скрипт: [`examples/marko_roundtrip.py`](examples/marko_roundtrip.py). Он:

1. вручную отделяет YAML-frontmatter (marko, как и остальные три библиотеки, не умеет его
   парсить "из коробки") и парсит через PyYAML;
2. парсит тело файла базовым `marko.Markdown()` и достаёт заголовки/фенс-код-блоки;
3. показывает как есть (без расширений), что `[[wikilink]]`, `![[embed]]`, `::: note :::` — это
   просто `RawText` внутри `Paragraph`, а `> [!warning]` — обычный `Quote`;
4. регистрирует `WikiLink(InlineElement)` + `WikiLinkRendererMixin` (по образцу
   `marko.ext.footnote`, с раздельным рендером для `HTMLRenderer` и `MarkdownRenderer`) и парсит
   ещё раз, чтобы показать `[[...]]` как отдельный узел дерева;
5. добавляет новый раздел `## Заметки скрипта` с JSON-блоком статистики и поле `processed_by` в
   frontmatter;
6. рендерит изменённый документ обратно в Markdown через `marko.md_renderer.MarkdownRenderer` и
   пишет результат в `examples/sample.marko.out.md`.

Запуск: `uv run docs/references/md-libs/examples/marko_roundtrip.py` (или через venv-python
напрямую). Наблюдение из фактического прогона: структура документа (заголовки, списки, фенс-код,
callout-цитата) воспроизводится корректно; `[[Заготовки/Бульон]]` и `![[borscht-final.jpg]]`
после регистрации `WikiLink` рендерятся HTML-рендерером как `<a href="...">`, а
`MarkdownRenderer`-ом — буквально как `[[...]]`, подтверждая раздельный `render_dispatch` на
практике, а не только по чтению кода.

## Ссылки на исходный код

- [`marko/__init__.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/__init__.py) — класс `Markdown`, `use()`, ленивая сборка mixin-классов.
- [`marko/parser.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/parser.py) — конвейер парсинга, приоритеты, отложенный инлайн-парсинг.
- [`marko/element.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/element.py) — `Element`, `get_type`, `source_span`/`syntax_spans`.
- [`marko/inline.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/inline.py) — контракт `InlineElement`.
- [`marko/renderer.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/renderer.py) — базовый `Renderer`, диспетчеризация по имени, `force_delegate`.
- [`marko/md_renderer.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/md_renderer.py) — официальный round-trip рендерер в Markdown.
- [`marko/html_renderer.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/html_renderer.py) — рендерер по умолчанию, для сравнения.
- [`marko/helpers.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/helpers.py) — `MarkoExtension`, `load_extension`, `render_dispatch`/`_RendererDispatcher`.
- [`marko/ext/footnote.py`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/marko/ext/footnote.py) — образцовое расширение с раздельным HTML-/Markdown-рендером.
- [`pyproject.toml`](https://github.com/frostming/marko/blob/fb4c770528a0c21a82dbc17178be1017cf4547b2/pyproject.toml) — зависимости (их нет), экстра, классификаторы.
- Наш пример: [`examples/marko_roundtrip.py`](examples/marko_roundtrip.py).
