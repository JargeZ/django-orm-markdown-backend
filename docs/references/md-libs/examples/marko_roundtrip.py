# /// script
# requires-python = ">=3.12"
# dependencies = ["marko==2.2.4", "pyyaml"]
# ///
"""
Read -> inspect -> modify -> write-back demo for marko.

Run with: uv run docs/references/md-libs/examples/marko_roundtrip.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml
from marko import Markdown, helpers, inline
from marko import block as marko_block
from marko.html_renderer import HTMLRenderer
from marko.md_renderer import MarkdownRenderer

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample.md"
OUTPUT = HERE / "sample.marko.out.md"

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n\n?", re.DOTALL)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """marko has no built-in frontmatter support; split it off by hand."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    metadata = yaml.safe_load(match.group(1)) or {}
    body = text[match.end() :]
    return metadata, body


def collect_text(element: object) -> str:
    """Flatten an element subtree to plain text (RawText.children is a str)."""
    children = getattr(element, "children", None)
    if isinstance(children, str):
        return children
    if children is None:
        return ""
    return "".join(collect_text(child) for child in children)


def walk(element: object):
    """Depth-first walk over an element and its children, if any."""
    yield element
    children = getattr(element, "children", None)
    if isinstance(children, str) or children is None:
        return
    for child in children:
        yield from walk(child)


# --- A minimal custom inline element, demonstrating marko's extension hook ---
# Modeled directly on marko.ext.footnote.FootnoteRef / FootnoteRendererMixin,
# which solve the exact same shape of problem: a new inline token that must
# render differently for HTML preview vs. Markdown-out round trip.
class WikiLink(inline.InlineElement):
    pattern = re.compile(r"\[\[\s*([^\n|\]]+?)\s*\]\]")
    parse_children = False

    def __init__(self, match: re.Match[str]) -> None:
        self.target = match.group(1)


class WikiLinkRendererMixin:
    @helpers.render_dispatch(HTMLRenderer)
    def render_wiki_link(self, element: WikiLink) -> str:
        url = self.escape_url(element.target)  # type: ignore[attr-defined]
        return f'<a href="{url}">{element.target}</a>'

    @render_wiki_link.dispatch(MarkdownRenderer)
    def render_wiki_link(self, element: WikiLink) -> str:
        # The whole point of a Markdown-out renderer: give back the literal
        # wiki syntax, not a resolved link, so the file stays portable.
        return f"[[{element.target}]]"


WIKILINK_EXTENSION = helpers.MarkoExtension(
    elements=[WikiLink],
    renderer_mixins=[WikiLinkRendererMixin],
)


def main() -> None:
    raw = SAMPLE.read_text(encoding="utf-8")
    metadata, body = split_frontmatter(raw)
    print("=== metadata (parsed by hand with PyYAML, not marko) ===")
    print(metadata)

    # --- Parse WITHOUT any extension first, to show baseline behavior on
    # non-standard syntax ([[wikilink]], ::: note :::, > [!warning] callout). ---
    baseline = Markdown()
    baseline_doc = baseline.parse(body)

    headings = [
        (t.level, collect_text(t))
        for t in walk(baseline_doc)
        if isinstance(t, marko_block.Heading)
    ]
    fences = [
        (t.lang, collect_text(t))
        for t in walk(baseline_doc)
        if isinstance(t, marko_block.FencedCode)
    ]
    print("\n=== headings (level, text) ===")
    for level, text in headings:
        print(level, repr(text))
    print("\n=== fenced code blocks (lang, content) ===")
    for lang, code in fences:
        print(lang, "->", repr(code))

    print("\n=== how non-standard constructs look without an extension ===")
    for t in walk(baseline_doc):
        if isinstance(t, marko_block.Paragraph):
            text = collect_text(t)
            if "[[" in text or ":::" in text:
                print(f"Paragraph(raw text) -> {text!r}")
    for t in walk(baseline_doc):
        if isinstance(t, marko_block.Quote):
            print(f"Quote(callout) -> {collect_text(t)!r}")

    # --- Bonus: same WikiLink extension, two different renderers ---
    # Proves render_dispatch actually resolves differently per renderer,
    # not just that the code compiles.
    html_md = Markdown(extensions=[WIKILINK_EXTENSION])
    html_preview = html_md.convert("See [[Заготовки/Бульон]] for details.\n")
    print(f"\n=== WikiLink rendered by HTMLRenderer: {html_preview!r} ===")

    # --- Parse again, this time with the WikiLink extension registered on a
    # MarkdownRenderer-based instance, to build the tree we will modify and
    # write back. ---
    md_out = Markdown(renderer=MarkdownRenderer, extensions=[WIKILINK_EXTENSION])
    doc = md_out.parse(body)
    wikilinks = [t.target for t in walk(doc) if isinstance(t, WikiLink)]
    print(
        f"\n=== wikilinks recognized once WikiLink element is registered: {wikilinks} ==="
    )

    # --- Modify: append a new section (heading, paragraph, fenced code block) ---
    # Built as real AST nodes (parsed with the same Markdown instance) and
    # spliced onto the document, rather than string-concatenating source text.
    stats = {
        "headings_found": len(headings),
        "code_blocks_found": len(fences),
        "wikilinks_found": len(wikilinks),
    }
    new_section_md = (
        "\n## Заметки скрипта\n\n"
        "Этот раздел добавлен скриптом marko_roundtrip.py.\n\n"
        "```json\n" + json.dumps(stats, ensure_ascii=False, indent=2) + "\n```\n"
    )
    extra_doc = md_out.parse(new_section_md)
    doc.children = list(doc.children) + list(extra_doc.children)

    metadata["processed_by"] = "marko"

    rendered_body = md_out.render(doc)

    new_frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
    OUTPUT.write_text(f"---\n{new_frontmatter}---\n\n{rendered_body}", encoding="utf-8")
    print(f"\nWrote round-tripped file to {OUTPUT}")


if __name__ == "__main__":
    main()
