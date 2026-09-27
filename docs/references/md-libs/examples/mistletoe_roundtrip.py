# /// script
# requires-python = ">=3.12"
# dependencies = ["mistletoe==1.6.0", "pyyaml"]
# ///
"""
Read -> inspect -> modify -> write-back demo for mistletoe.

Run with: uv run docs/references/md-libs/examples/mistletoe_roundtrip.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml
from mistletoe import block_token
from mistletoe.block_token import CodeFence, Document, Heading
from mistletoe.markdown_renderer import Fragment, MarkdownRenderer
from mistletoe.span_token import RawText, SpanToken

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample.md"
OUTPUT = HERE / "sample.mistletoe.out.md"

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n\n?", re.DOTALL)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """mistletoe has no frontmatter support; split it off by hand."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    metadata = yaml.safe_load(match.group(1)) or {}
    body = text[match.end() :]
    return metadata, body


def collect_text(token: object) -> str:
    """Flatten a span-token subtree to plain text, ignoring formatting."""
    if isinstance(token, RawText):
        return token.content
    children = getattr(token, "children", None) or []
    return "".join(collect_text(child) for child in children)


def walk(token: object):
    yield token
    children = getattr(token, "children", None) or []
    for child in children:
        yield from walk(child)


# --- A minimal custom span token, demonstrating mistletoe's extension hook ---
# Modeled directly on mistletoe.contrib.github_wiki.GithubWiki, which uses the
# exact same "regex SpanToken subclass" mechanism for its own `[[a|b]]` syntax.
class WikiLink(SpanToken):
    pattern = re.compile(r"\[\[ *([^\n|\]]+?) *\]\]")
    parse_inner = False

    def __init__(self, match):
        self.target = match.group(1)


class WikiLinkRenderer(MarkdownRenderer):
    """MarkdownRenderer needs a `render_<snake_case_class_name>` method for
    every extra token type it is given (see BaseRenderer._cls_to_func)."""

    def __init__(self, *extras):
        super().__init__(WikiLink, *extras)

    def render_wiki_link(self, token: WikiLink):
        # Span-level render methods yield Fragments, not a plain string
        # (see MarkdownRenderer.render_raw_text / render_strong for the pattern).
        yield Fragment(f"[[{token.target}]]", wordwrap=True)


def main() -> None:
    raw = SAMPLE.read_text(encoding="utf-8")
    metadata, body = split_frontmatter(raw)
    print("=== metadata (parsed by hand with PyYAML, not mistletoe) ===")
    print(metadata)

    # Parse WITHOUT the custom token first, to show baseline behavior on
    # non-standard syntax ([[wikilink]], ::: note :::, > [!warning] callout).
    baseline_doc = Document(body)
    headings = [
        (t.level, collect_text(t)) for t in walk(baseline_doc) if isinstance(t, Heading)
    ]
    code_blocks = [
        (t.language, collect_text(t))
        for t in walk(baseline_doc)
        if isinstance(t, CodeFence)
    ]
    print("\n=== headings ===")
    for level, text in headings:
        print(f"{'#' * level} {text}")
    print("\n=== code blocks ===")
    for lang, code in code_blocks:
        print(f"[{lang}]\n{code}")

    print("\n=== how non-standard constructs look without an extension ===")
    for t in walk(baseline_doc):
        if isinstance(t, block_token.Paragraph):
            text = collect_text(t)
            if "[[" in text or ":::" in text:
                print(f"Paragraph(raw text) -> {text!r}")
    for t in walk(baseline_doc):
        if isinstance(t, block_token.Quote):
            print(f"Quote(callout) -> {collect_text(t)!r}")

    # Now parse again, this time with the WikiLink extension registered, to
    # prove the [[...]] span is recognized as a distinct node when we opt in.
    with WikiLinkRenderer() as renderer:
        doc = Document(body)  # re-parse now that WikiLink is registered
        wikilinks = [t.target for t in walk(doc) if isinstance(t, WikiLink)]
        print(
            f"\n=== wikilinks recognized once WikiLink token is registered: {wikilinks} ==="
        )

        # --- Modify: append a new section with a heading, a paragraph and a code block ---
        stats = {
            "headings_found": len(headings),
            "code_blocks_found": len(code_blocks),
            "wikilinks_found": len(wikilinks),
        }
        new_section_md = (
            "\n## Заметки скрипта\n\n"
            "Этот раздел добавлен скриптом mistletoe_roundtrip.py.\n\n"
            "```json\n" + json.dumps(stats, ensure_ascii=False, indent=2) + "\n```\n"
        )
        extra_doc = Document(new_section_md)
        # Re-assign through the `children` setter (not list.extend) so the
        # new nodes get their `_parent` back-reference set correctly.
        doc.children = list(doc.children) + list(extra_doc.children)

        metadata["processed_by"] = "mistletoe"

        rendered_body = renderer.render(doc)

    new_frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
    OUTPUT.write_text(f"---\n{new_frontmatter}---\n\n{rendered_body}", encoding="utf-8")
    print(f"\nWrote round-tripped file to {OUTPUT}")


if __name__ == "__main__":
    main()
