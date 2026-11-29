"""Body sections and code blocks (docs/spec/04-format.md FMT-011..FMT-015)."""

from __future__ import annotations

import pytest
from django.db import DataError

from django_markdown_backend.storage.codec import is_plain_text
from django_markdown_backend.storage.document import (
    Body,
    code_block,
    contains_field_heading,
    parse_body,
    single_code_block,
)


def test_parse_sections_and_preamble() -> None:
    body = parse_body(
        "Intro text\n\n# Field a\n\nA text\n\n## Sub\n\nmore\n\n# Field b\n\n# Field c\n\nC\n"
    )
    assert body.preamble == "Intro text"
    assert body.sections == [("a", "A text\n\n## Sub\n\nmore"), ("b", ""), ("c", "C")]


def test_heading_inside_code_block_is_content() -> None:
    text = "# Field a\n\n```text\n# Field b\n```\n\n# Field c\n\nx"
    assert parse_body(text).names() == ["a", "c"]
    assert not contains_field_heading("```\n# Field x\n```")
    assert contains_field_heading("text\n# Field x\n")
    assert not contains_field_heading("## Field x\n# Fieldx\n# Field \n")
    # Section names are column names and may contain spaces (db_column="Entry ID").
    assert parse_body("# Field Entry ID\n\n[[t/1]]").sections == [("Entry ID", "[[t/1]]")]


def test_repeated_section_is_an_error() -> None:
    with pytest.raises(DataError, match="more than once"):
        parse_body("# Field a\n\n1\n\n# Field a\n\n2")


def test_render_and_put_keep_order() -> None:
    body = Body("pre", [("a", "1"), ("c", "3")])
    body.put("b", "2", order=["a", "b", "c"])
    body.put("z", "26", order=["a", "b", "c"])
    body.put("c", None, order=["a", "b", "c"])
    assert body.render() == "pre\n\n# Field a\n\n1\n\n# Field b\n\n2\n\n# Field z\n\n26"
    assert parse_body(body.render()).sections == body.sections


def test_code_blocks() -> None:
    assert code_block("x", "json") == "```json\nx\n```"
    assert code_block("a\n```\nb", "text") == "````text\na\n```\nb\n````"
    assert code_block("", "base64") == "```base64\n```"
    block = single_code_block("``` text\n\n  spaced  \n\n```")
    assert block is not None and (block.info, block.content) == ("text", "\n  spaced  \n")
    assert single_code_block("```json\n1\n```\n\nafter") is None
    assert single_code_block("plain") is None


@pytest.mark.parametrize(
    ("value", "plain"),
    [
        ("Hello, world.", True),
        ("Two\nlines", True),
        ("Para one.\n\nPara two.", True),
        ("", True),
        ("Price: 10% off!", True),
        ("a  b", True),
        (" leading", False),
        ("trailing ", False),
        ("a\n\n\nb", False),
        ("- list", False),
        ("1. ordered", False),
        ("> quote", False),
        ("*emphasis*", False),
        ("snake_case", False),
        ("C:\\path", False),
        ("<b>", False),
        ("tab\there", False),
        ("# heading", False),
    ],
)
def test_plain_text_detection(value: str, plain: bool) -> None:
    assert is_plain_text(value) is plain
