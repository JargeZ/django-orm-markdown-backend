# Примеры: чтение / изменение / запись markdown

Один и тот же тестовый файл, [`sample.md`](sample.md), и один сценарий для всех
четырёх библиотек — так проще сравнивать удобство API напрямую.

`sample.md` содержит:

- YAML frontmatter (`title`, `tags`, `servings`, `published`);
- заголовки нескольких уровней (`#`, `##`);
- списки;
- "кастомные" для CommonMark конструкции: wiki-ссылку `[[Заготовки/Бульон]]`,
  эмбед `![[borscht-final.jpg]]`, контейнер `::: note ... :::` и callout
  `> [!warning] ...` (все три ни одна из четырёх библиотек не разбирает нативно —
  см. разбор в [`../wiki-links.md`](../wiki-links.md));
- fenced code block с Python.

## Скрипты

Каждый скрипт — самодостаточный (PEP 723, версии зависимостей зафиксированы
прямо в файле) и следует одному контракту:

1. Прочитать `sample.md`, отделить frontmatter (парсится вручную через
   `yaml.safe_load` — ни одна из библиотек не разбирает YAML-frontmatter "из
   коробки", кроме как через отдельный плагин, см. разбор в файлах библиотек).
2. Распарсить тело файла средствами библиотеки.
3. Вывести метаданные, список заголовков, список code fence блоков, и
   показать, как в дереве разбора выглядят "кастомные снипеты" (обычно —
   как обычный текст внутри параграфа/цитаты, раз библиотека их не знает).
4. Добавить новую секцию (`## Заметки скрипта` + JSON code fence) и поле
   `processed_by` в frontmatter.
5. Собрать всё обратно в Markdown и записать в `sample.<library>.out.md`.

| Библиотека     | Скрипт                                                      | Как собирает markdown обратно |
|----------------|--------------------------------------------------------------|--------------------------------|
| mistletoe      | [`mistletoe_roundtrip.py`](mistletoe_roundtrip.py)           | см. вывод скрипта и [mistletoe.md](../mistletoe.md) |
| markdown-it-py | [`markdown_it_py_roundtrip.py`](markdown_it_py_roundtrip.py) | нет своего рендерера в markdown — правка на уровне текста, см. [markdown-it-py.md](../markdown-it-py.md) |
| mdformat       | [`mdformat_roundtrip.py`](mdformat_roundtrip.py)             | `mdformat.text()`, нормализующий рендер поверх markdown-it-py, см. [mdformat.md](../mdformat.md) |
| marko          | [`marko_roundtrip.py`](marko_roundtrip.py)                   | собственный Markdown-рендерер, см. [marko.md](../marko.md) |

## Запуск

Нужен только [uv](https://docs.astral.sh/uv/) — он сам поднимет окружение по
метаданным в шапке каждого скрипта:

```sh
uv run docs/references/md-libs/examples/mistletoe_roundtrip.py
uv run docs/references/md-libs/examples/markdown_it_py_roundtrip.py
uv run docs/references/md-libs/examples/mdformat_roundtrip.py
uv run docs/references/md-libs/examples/marko_roundtrip.py
uv run docs/references/md-libs/examples/benchmark.py
```

Результаты запуска (`sample.<library>.out.md`) — рабочие артефакты для
чтения глазами при исследовании, в репозиторий не коммитятся (см.
`.gitignore` в этой директории).

Эти скрипты не входят в пакет проекта и не участвуют в `task check` —
`pyproject.toml` явно исключает `docs/references/md-libs/` из mypy, так как
они используют свой собственный, независимый набор зависимостей.
