# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "mistletoe==1.6.0",
#     "markdown-it-py==4.2.0",
#     "mdformat==1.0.0",
#     "marko==2.2.4",
# ]
# ///
"""Throughput benchmark for mistletoe, markdown-it-py, marko and mdformat.

Methodology
-----------
This project's workload is read-mostly: many small-to-medium Markdown files
(one per model instance), not a handful of huge documents. So the primary
benchmark is throughput over a *corpus* of small synthetic notes shaped like
this repo's own `sample.md` fixture (frontmatter + headings + lists + a code
fence + a wikilink + a callout), not a single giant file.

A secondary benchmark repeats the same measurement on one large document
(the whole corpus concatenated) to see how each library scales with input
size, since large notes are still possible.

For each library we measure two independent stages where the library
supports them separately:

- parse only: source text -> in-memory tree/token list
- parse + render to HTML: the one output format all four libraries can
  reach today (mdformat has no HTML renderer of its own, so it is measured
  through the same markdown-it-py instance it is built on; mdformat's own
  contribution -- rendering *back to Markdown* -- is timed separately as
  "format", since that is its actual product).

Numbers are wall-clock, single-process, on whatever machine runs this
script -- treat them as an order-of-magnitude comparison, not a lab result.
Run with: `uv run docs/references/md-libs/examples/benchmark.py`
"""

from __future__ import annotations

import gc
import platform
import statistics
import sys
import time
from dataclasses import dataclass, field

import marko
import mdformat
import mistletoe
from markdown_it import MarkdownIt

N_DOCS = 500
REPEATS = 5


def make_doc(i: int) -> str:
    return f"""---
title: Заметка {i}
tags: [recipe, soup, draft]
servings: {i % 8 + 1}
published: {"true" if i % 2 else "false"}
---

# Борщ {i}

Классический борщ на говяжьем бульоне, вариант номер {i}.

## Ингредиенты

- свёкла — {i % 5 + 1} шт
- капуста — 300 г
- картофель — {i % 3 + 1} шт
- говядина — 500 г

Смотри также [[Заготовки/Бульон-{i}]] и ![[borscht-{i}.jpg]].

## Приготовление

Сначала варим бульон, затем добавляем овощи по очереди. Шаг номер {i}.

```python
def cook_{i}(ingredients: list[str]) -> str:
    \"\"\"Return a string describing the cooked dish.\"\"\"
    return f"Борщ {{len(ingredients)}} готов, вариант {i}"
```

::: note
Не забудь посолить в конце варки, а не в начале ({i}).
:::

> [!warning] Осторожно
> Свёкла сильно красит — используй отдельную разделочную доску ({i}).

## Хранение

Хранится в холодильнике до {i % 7 + 1} дней.
"""


@dataclass
class Timing:
    label: str
    seconds_per_run: list[float] = field(default_factory=list)

    @property
    def best(self) -> float:
        return min(self.seconds_per_run)

    @property
    def median(self) -> float:
        return statistics.median(self.seconds_per_run)


def timeit(label: str, fn, repeats: int = REPEATS) -> Timing:
    t = Timing(label)
    for _ in range(repeats):
        gc.collect()
        start = time.perf_counter()
        fn()
        t.seconds_per_run.append(time.perf_counter() - start)
    return t


def bench_corpus(docs: list[str]) -> list[Timing]:
    md_it = MarkdownIt("commonmark")
    marko_obj = marko.Markdown()

    results = []

    results.append(
        timeit("mistletoe: parse", lambda: [mistletoe.Document(d) for d in docs])
    )
    results.append(
        timeit(
            "mistletoe: parse+render html",
            lambda: [mistletoe.markdown(d) for d in docs],
        )
    )

    results.append(
        timeit("markdown-it-py: parse", lambda: [md_it.parse(d) for d in docs])
    )
    results.append(
        timeit(
            "markdown-it-py: parse+render html",
            lambda: [md_it.render(d) for d in docs],
        )
    )

    results.append(timeit("marko: parse", lambda: [marko_obj.parse(d) for d in docs]))
    results.append(
        timeit("marko: parse+render html", lambda: [marko_obj(d) for d in docs])
    )

    # mdformat's own product is markdown-in -> markdown-out normalization.
    results.append(
        timeit("mdformat: format (md -> md)", lambda: [mdformat.text(d) for d in docs])
    )

    return results


def print_report(title: str, n_bytes: int, timings: list[Timing]) -> None:
    print(f"\n=== {title} ({n_bytes:,} bytes total input) ===")
    header = f"{'stage':32s} {'best (s)':>10s} {'median (s)':>12s} {'MB/s (best)':>12s}"
    print(header)
    print("-" * len(header))
    for t in timings:
        mb_s = (n_bytes / (1024 * 1024)) / t.best if t.best > 0 else float("inf")
        print(f"{t.label:32s} {t.best:10.4f} {t.median:12.4f} {mb_s:12.2f}")


def main() -> None:
    print(f"Python {sys.version.splitlines()[0]} on {platform.platform()}")
    print(f"mistletoe {mistletoe.__version__}, marko {marko.__version__}")
    import importlib.metadata as im

    print(
        f"markdown-it-py {im.version('markdown-it-py')}, "
        f"mdformat {im.version('mdformat')}"
    )

    docs = [make_doc(i) for i in range(N_DOCS)]
    corpus_bytes = sum(len(d.encode()) for d in docs)
    print_report(f"Corpus of {N_DOCS} small notes", corpus_bytes, bench_corpus(docs))

    big_doc = "\n\n".join(docs)
    big_bytes = len(big_doc.encode())
    print_report("Single large document", big_bytes, bench_corpus([big_doc]))


if __name__ == "__main__":
    main()
