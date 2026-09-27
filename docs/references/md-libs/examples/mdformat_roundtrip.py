# /// script
# requires-python = ">=3.12"
# dependencies = ["mdformat==1.0.0", "markdown-it-py==4.2.0", "pyyaml"]
# ///
"""Read -> inspect -> modify -> write-back demo for mdformat.

Unlike the other three libraries in this comparison, mdformat's real, documented
use case genuinely *is* "read Markdown text, tweak it, write Markdown text back
out" -- it is a Markdown-to-Markdown formatter (like black/prettier, but for
CommonMark), not a library meant for building tools around an AST. So this
script's "modify + write back" step (5) does the idiomatic mdformat thing:
edit plain Markdown *source text*, then run the whole document through
``mdformat.text()`` to get real, idempotent, normalized formatting -- no AST
surgery, no custom renderer.

Steps 3-4 (frontmatter split + inspection) are still needed for symmetry with
the other three scripts, and are explicitly *not* mdformat's own API:

- mdformat itself does not understand YAML frontmatter at all unless the
  ``mdformat-frontmatter`` plugin is installed and enabled. That plugin adds a
  ``front_matter`` parser_extension (wrapping mdit_py_plugins' front_matter
  block rule) plus a RENDERERS entry that reformats the YAML with ruamel.yaml
  and re-attaches it between "---" markers. It is NOT installed here (network
  access exists in this environment, but installing it is unnecessary since we
  only need to *describe* it -- see docs/references/md-libs/mdformat.md).
- The inspection step (headings / fenced code blocks / how custom syntax
  looks) uses ``markdown_it.MarkdownIt`` / ``markdown_it.tree.SyntaxTreeNode``
  directly. mdformat depends on markdown-it-py, so it is available in this
  venv, but walking its token tree is not part of mdformat's public API --
  mdformat only exposes ``mdformat.text()`` / ``mdformat.file()``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import mdformat
import yaml
from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample.md"
OUTPUT = HERE / "sample.mdformat.out.md"


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split off the leading YAML frontmatter and parse it with PyYAML.

    mdformat does not touch frontmatter on its own -- without the
    ``mdformat-frontmatter`` plugin enabled, a leading "---\\n...\\n---\\n"
    block is just parsed as a thematic break + paragraph(s) + thematic break,
    which mdformat would then happily "normalize" into nonsense. So, same as
    the markdown-it-py and mistletoe scripts in this directory, we split it
    off by hand before handing the body to mdformat, and re-attach it after.
    """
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


def describe_custom_syntax(root: SyntaxTreeNode) -> dict[str, str]:
    """Show how our non-standard constructs land in the (unextended) token tree.

    Plain CommonMark markdown-it-py (what mdformat uses by default, without
    parser_extension plugins) has no idea about "[[wikilink]]", "![[embed]]",
    "::: note ... :::" or the "[!warning]" callout marker -- they all survive
    as ordinary text / blockquote content. This is read-only inspection, not
    mdformat's own API; it exists purely to compare against the other three
    scripts and to show *why* a parser_extension plugin would be needed to
    round-trip these constructs faithfully (see mdformat.md's plugin section).
    """
    findings: dict[str, str] = {}
    for node in root.walk():
        if node.type == "inline" and "[[" in node.content:
            findings["wikilink_and_embed_raw_text"] = node.content
        if (
            node.type == "paragraph"
            and node.children
            and "::: note" in (node.children[0].content or "")
        ):
            findings["container_seen_as_paragraph"] = node.children[0].content
        if node.type == "blockquote":
            first_child = node.children[0] if node.children else None
            text = (
                first_child.children[0].content
                if first_child and first_child.children
                else ""
            )
            if text.startswith("[!"):
                findings["callout_seen_as_plain_blockquote"] = text
    return findings


def main() -> None:
    raw = SAMPLE.read_text(encoding="utf-8")
    metadata, body = split_frontmatter(raw)

    print("=== metadata (parsed by hand with PyYAML, not mdformat) ===")
    print(metadata)

    # --- Read-only inspection via the underlying markdown_it.MarkdownIt ---
    # This is *not* mdformat's API -- see module docstring.
    md = MarkdownIt("commonmark")
    root = SyntaxTreeNode(md.parse(body))

    headings = collect_headings(root)
    print("\n=== headings (level, text) ===")
    for level, text in headings:
        print(level, repr(text))

    fences = collect_fences(root)
    print("\n=== fenced code blocks (language, code) ===")
    for lang, code in fences:
        print(lang, "->", repr(code))

    print("\n=== custom / non-standard constructs, unextended CommonMark view ===")
    for key, value in describe_custom_syntax(root).items():
        print(f"{key}: {value!r}")

    # --- Modify + write back the mdformat way: source-text in, source-text out ---
    # We edit plain Markdown text (append a new section), patch the frontmatter
    # dict, and let mdformat.text() do the actual formatting work end-to-end.
    stats = {
        "headings_found": len(headings),
        "fenced_code_blocks_found": len(fences),
    }
    new_section = (
        "\n## Заметки скрипта\n\n"
        "Этот раздел добавлен скриптом mdformat_roundtrip.py.\n\n"
        "```json\n" + json.dumps(stats, ensure_ascii=False, indent=2) + "\n```\n"
    )
    new_body = body.rstrip("\n") + "\n" + new_section
    metadata["processed_by"] = "mdformat"

    full_source = dump_frontmatter(metadata) + "\n" + new_body

    # This is the real, idiomatic mdformat workflow: whole-document text in,
    # whole-document normalized text out -- no AST surgery.
    #
    # IMPORTANT, and worth demonstrating rather than hiding: feeding a bare
    # "---\n<yaml>\n---\n" frontmatter block through plain CommonMark mdformat
    # (no mdformat-frontmatter plugin enabled) does NOT round-trip safely.
    # CommonMark has no concept of frontmatter, so mdformat's parser sees:
    #   - the opening "---" as a thematic break (mdformat re-renders any
    #     thematic break as 70 underscores, see docs/users/style.md),
    #   - "tags:" as the start of a paragraph, which a following "- recipe"
    #     line is then allowed to interrupt as a bullet list (a list can
    #     interrupt a paragraph in CommonMark),
    #   - the remaining scalar lines ("servings: 4", "published: false", ...)
    #     as *lazy continuation lines* of the list's last paragraph, so they
    #     get silently swallowed into and indented under the last list item,
    #   - the closing "---" as another thematic break.
    # In short: running raw YAML frontmatter through mdformat.text() corrupts
    # it. This is exactly why mdformat-frontmatter (a parser_extension plugin)
    # exists: it teaches the parser a dedicated "front_matter" token so the
    # block is round-tripped (and its YAML reformatted) instead of being
    # reinterpreted as CommonMark. See docs/references/md-libs/mdformat.md for
    # the full plugin walkthrough. We format the whole thing anyway here,
    # exactly as instructed, specifically to make this failure mode visible.
    formatted = mdformat.text(full_source)
    OUTPUT.write_text(formatted, encoding="utf-8")
    print(f"\nWrote {OUTPUT}")
    print(
        "NOTE: inspect the output file's frontmatter block -- mdformat, run "
        "without the mdformat-frontmatter plugin, reinterprets it as plain "
        "CommonMark (thematic breaks + a paragraph/list mashup) rather than "
        "preserving it as YAML. This is a deliberate, honest demonstration of "
        "a real limitation, not a bug in this script."
    )

    # --- Bonus: prove mdformat's headline guarantee -- idempotency ---
    formatted_twice = mdformat.text(formatted)
    idempotent = formatted_twice == formatted
    print(
        "\n=== idempotency check: mdformat.text(mdformat.text(x)) == mdformat.text(x) ==="
    )
    print(f"idempotent: {idempotent}")
    if not idempotent:
        print("First diverging character index:")
        for i, (a, b) in enumerate(zip(formatted, formatted_twice)):
            if a != b:
                print(
                    i,
                    repr(formatted[max(0, i - 20) : i + 20]),
                    repr(formatted_twice[max(0, i - 20) : i + 20]),
                )
                break

    # --- Summary of what changed stylistically vs. the original sample.md ---
    print("\n=== stylistic normalization summary (original sample.md vs. output) ===")
    original_lines = raw.splitlines()
    formatted_lines = formatted.splitlines()
    print(
        f"original line count: {len(original_lines)}, formatted line count: {len(formatted_lines)}"
    )

    def bullet_markers(lines: list[str]) -> set[str]:
        markers = set()
        for line in lines:
            stripped = line.lstrip()
            if stripped[:1] in {"-", "*", "+"}:
                markers.add(stripped[0])
        return markers

    print(
        f"bullet markers before: {bullet_markers(original_lines)}, after: {bullet_markers(formatted_lines)}"
    )
    print(
        "notable normalizations actually observed in sample.mdformat.out.md:\n"
        "  - thematic breaks (both frontmatter '---' delimiters) rewritten to "
        "70 underscores (mdformat's fixed thematic-break style);\n"
        "  - the frontmatter YAML block reinterpreted as CommonMark (a paragraph, "
        "then a bullet list that absorbs the remaining scalar lines as lazy "
        "continuation text) -- see the big comment above main()'s mdformat.text() "
        "call for why, and docs/references/md-libs/mdformat.md for the fix "
        "(mdformat-frontmatter plugin);\n"
        "  - '[[Заготовки/Бульон]]' and '![[borscht-final.jpg]]' backslash-escaped "
        "to '\\[[...]\\]' and '!\\[[...]\\]' -- mdformat's text() renderer escapes "
        "'[' to guarantee the square brackets can never be reinterpreted as a "
        "CommonMark link/image on a future parse (see escape_square_brackets in "
        "mdformat/renderer/_context.py);\n"
        "  - bullet markers ('-'), heading style (already ATX), fenced code blocks, "
        "the '::: note :::' container and the '> [!warning]' callout were already "
        "mdformat-compliant CommonMark/blockquote syntax and came through unchanged;\n"
        "  - a single trailing newline is enforced at EOF, and blank lines between "
        "blocks are normalized to exactly one."
    )


if __name__ == "__main__":
    main()
