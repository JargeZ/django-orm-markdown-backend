# /// script
# requires-python = ">=3.12"
# dependencies = ["markdown-it-py==4.2.0", "pyyaml"]
# ///
"""Read/inspect/modify/write-back demo for markdown-it-py.

markdown-it-py is a *parser*, not a formatter: it has exactly one shipped
renderer (``RendererHTML``, see ``markdown_it/renderer.py`` -- its
``__output__`` class attribute is literally the string ``"html"``) and no
Markdown-out renderer at all. So "write the tree back to Markdown" is not
something this library can do on its own; that gap is what the separate
``mdformat`` package fills (it reuses markdown-it-py's tokenizer and adds its
own Markdown renderer -- see mdformat_roundtrip.py in this same directory).

To keep this example honest about that limitation, steps 1-5 below use the
real token tree (parse only), and step 6 (add blocks + write back) is done at
the *text* level: we append raw Markdown source and re-parse to confirm it is
still valid, rather than pretending markdown-it-py can serialize a token tree
to Markdown.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode

SAMPLE_PATH = Path(__file__).parent / "sample.md"
OUTPUT_PATH = Path(__file__).parent / "sample.markdown_it_py.out.md"

# gfm-like2 additionally enables GFM alerts ("> [!NOTE] ..."), which is the
# closest built-in thing to our custom "> [!warning] ..." callout. See
# markdown_it/presets/__init__.py::gfm_like2 and
# markdown_it/rules_block/blockquote.py::_detect_alert.
PRESET = "gfm-like2"


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """markdown-it-py has no frontmatter support at all, so we split it off by hand."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.index("\n---\n", 4)
    frontmatter_src = text[4:end]
    body = text[end + len("\n---\n") :]
    metadata = yaml.safe_load(frontmatter_src) or {}
    return metadata, body


def dump_frontmatter(metadata: dict[str, Any]) -> str:
    return (
        "---\n"
        + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
        + "---\n"
    )


def collect_headings(root: SyntaxTreeNode) -> list[tuple[int, str]]:
    headings = []
    for node in root.walk():
        if node.type == "heading":
            level = int(node.tag[1])  # "h1" -> 1, "h2" -> 2, ...
            text = node.children[0].content if node.children else ""
            headings.append((level, text))
    return headings


def collect_fences(root: SyntaxTreeNode) -> list[tuple[str, str]]:
    return [
        (node.info.strip(), node.content)
        for node in root.walk()
        if node.type == "fence"
    ]


def describe_custom_syntax(
    root: SyntaxTreeNode, md: MarkdownIt, body: str
) -> dict[str, str]:
    """Show how our non-standard constructs land in the token stream.

    None of "[[wikilink]]", "![[embed]]" or "::: note ... :::" are CommonMark or
    GFM syntax, so markdown-it-py does not know about them -- they simply
    survive as plain text / paragraphs. The "> [!warning] Осторожно" callout
    *looks* like a GFM alert, but our sample gives it a trailing title on the
    marker line, which markdown_it/rules_block/blockquote.py::_detect_alert
    explicitly rejects (it requires the whole line, after "> ", to be exactly
    "[!TYPE]"), so it stays a plain blockquote too.
    """
    findings = {}
    for node in root.walk():
        if node.type == "inline" and "[[" in node.content:
            findings["wikilink_paragraph_raw_text"] = node.content
        if (
            node.type == "paragraph"
            and node.children
            and "::: note" in (node.children[0].content or "")
        ):
            findings["container_seen_as_paragraph"] = node.children[0].content
        if node.type == "blockquote":
            first_child = node.children[0] if node.children else None
            text = ""
            if first_child and first_child.children:
                text = first_child.children[0].content
            if text.startswith("[!"):
                findings["callout_seen_as_plain_blockquote"] = text
    # Sanity check: no "alert" tokens were produced, confirming the note above.
    alert_tokens = [t for t in md.parse(body) if t.type.startswith("alert")]
    findings["native_gfm_alert_tokens_found"] = str(len(alert_tokens))
    return findings


def main() -> None:
    raw = SAMPLE_PATH.read_text(encoding="utf-8")
    metadata, body = split_frontmatter(raw)

    md = MarkdownIt(PRESET)
    tokens: list[Token] = md.parse(body)
    root = SyntaxTreeNode(tokens)

    print("=== metadata ===")
    print(metadata)

    print("\n=== headings (level, text) ===")
    headings = collect_headings(root)
    for level, text in headings:
        print(level, repr(text))

    print("\n=== fenced code blocks (lang, content) ===")
    fences = collect_fences(root)
    for lang, content in fences:
        print(lang, "->", repr(content))

    print("\n=== custom / non-standard constructs ===")
    for key, value in describe_custom_syntax(root, md, body).items():
        print(f"{key}: {value!r}")

    # Bonus: this is the library's *actual* designed output format. There is no
    # file written for it -- just a short excerpt to prove `.render()` works and
    # to show concretely what "HTML-only renderer" means in practice.
    html = md.render(body)
    print("\n=== bonus: RendererHTML.render() output (first 300 chars) ===")
    print(html[:300].replace("\n", "\\n") + " ...")

    # --- modify: add new blocks (text-level, since there is no MD renderer) ---
    stats = {"headings": len(headings), "fenced_code_blocks": len(fences)}
    new_section = (
        "\n## Заметки скрипта\n\n"
        "Секция добавлена скриптом markdown_it_py_roundtrip.py.\n\n"
        "```json\n"
        f"{json.dumps(stats, ensure_ascii=False, indent=2)}\n"
        "```\n"
    )
    new_body = body.rstrip("\n") + "\n" + new_section
    metadata["processed_by"] = "markdown-it-py"

    # Re-parse the modified text to prove it is still well-formed Markdown.
    new_tokens = md.parse(new_body)
    assert any(t.type == "fence" for t in new_tokens)

    OUTPUT_PATH.write_text(
        dump_frontmatter(metadata) + "\n" + new_body, encoding="utf-8"
    )
    print(f"\nWrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
