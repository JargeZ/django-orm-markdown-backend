"""Field sections of a document body (docs/spec/04-format.md FMT-011, FMT-012).

A body is an optional preamble followed by sections. A section starts with the level-1
heading ``# Field <name>`` and runs until the next such heading or the end of the body.
Headings inside fenced code blocks do not count.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.db import DataError

FIELD_HEADING_PREFIX = "# Field "
# Section names are column names, which may contain spaces ("Entry ID").
_FIELD_HEADING = re.compile(r"^# Field (\S(?:.*\S)?)[ \t]*$")
_FENCE_OPEN = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})[ \t]*(?P<info>[^`]*?)[ \t]*$")


def field_heading(name: str) -> str:
    return f"{FIELD_HEADING_PREFIX}{name}"


def _closes(line: str, fence: str) -> bool:
    stripped = line.strip()
    return (
        len(stripped) >= len(fence)
        and set(stripped) == {fence[0]}
        and len(line) - len(line.lstrip(" ")) <= 3
    )


def _scan(lines: list[str]) -> list[str | None]:
    """For every line, the field name if it is a field heading outside code, else None."""
    result: list[str | None] = []
    fence: str | None = None
    for line in lines:
        if fence is not None:
            if _closes(line, fence):
                fence = None
            result.append(None)
            continue
        opened = _FENCE_OPEN.match(line)
        if opened is not None and not (
            opened.group("fence")[0] == "`" and "`" in opened.group("info")
        ):
            fence = opened.group("fence")
            result.append(None)
            continue
        heading = _FIELD_HEADING.match(line)
        result.append(heading.group(1) if heading else None)
    return result


def contains_field_heading(text: str) -> bool:
    """Whether ``text`` has a line that would be read as a field heading (FMT-012)."""
    return any(name is not None for name in _scan(text.split("\n")))


def _strip_blank_lines(lines: list[str]) -> str:
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[start:end])


@dataclass
class Body:
    """A parsed body: preamble text and ordered ``(name, content)`` sections."""

    preamble: str = ""
    sections: list[tuple[str, str]] = field(default_factory=list)

    def get(self, name: str) -> str | None:
        for section_name, content in self.sections:
            if section_name == name:
                return content
        return None

    def names(self) -> list[str]:
        return [name for name, _content in self.sections]

    def remove(self, name: str) -> None:
        self.sections = [(n, c) for n, c in self.sections if n != name]

    def rename(self, old: str, new: str) -> None:
        self.sections = [(new if n == old else n, c) for n, c in self.sections]

    def put(self, name: str, content: str | None, order: list[str]) -> None:
        """Set a section (``None`` removes it), keeping ``order`` for new sections."""
        if content is None:
            self.remove(name)
            return
        for index, (section_name, _content) in enumerate(self.sections):
            if section_name == name:
                self.sections[index] = (name, content)
                return
        rank = {n: i for i, n in enumerate(order)}
        position = len(self.sections)
        if name in rank:
            for index, (section_name, _content) in enumerate(self.sections):
                if section_name in rank and rank[section_name] > rank[name]:
                    position = index
                    break
        self.sections.insert(position, (name, content))

    def render(self) -> str:
        parts: list[str] = []
        if self.preamble:
            parts.append(self.preamble)
        for name, content in self.sections:
            parts.append(field_heading(name))
            if content:
                parts.append(content)
        return "\n\n".join(parts)


def parse_body(text: str | None) -> Body:
    """Split a body into preamble and sections; a repeated section is a ``DataError``."""
    lines = (text or "").split("\n")
    marks = _scan(lines)
    body = Body()
    current: str | None = None
    chunk: list[str] = []
    seen: set[str] = set()

    def flush() -> None:
        content = _strip_blank_lines(chunk)
        if current is None:
            body.preamble = content
        else:
            body.sections.append((current, content))

    for line, name in zip(lines, marks, strict=True):
        if name is None:
            chunk.append(line)
            continue
        flush()
        if name in seen:
            raise DataError(f"The section {field_heading(name)!r} appears more than once")
        seen.add(name)
        current, chunk = name, []
    flush()
    return body


# ---------------------------------------------------------------------- code blocks


def fence_for(content: str) -> str:
    """A backtick fence longer than any backtick run in ``content``."""
    longest = max((len(run) for run in re.findall(r"`+", content)), default=0)
    return "`" * max(3, longest + 1)


def code_block(content: str, info: str) -> str:
    fence = fence_for(content)
    if content == "":
        return f"{fence}{info}\n{fence}"
    return f"{fence}{info}\n{content}\n{fence}"


@dataclass(frozen=True)
class CodeBlock:
    info: str
    content: str


def single_code_block(section: str) -> CodeBlock | None:
    """The code block if ``section`` consists of exactly one fenced block, else None."""
    lines = section.split("\n")
    if len(lines) < 2:
        return None
    opened = _FENCE_OPEN.match(lines[0])
    if opened is None:
        return None
    fence = opened.group("fence")
    if fence[0] == "`" and "`" in opened.group("info"):
        return None
    if not _closes(lines[-1], fence):
        return None
    for line in lines[1:-1]:
        if _closes(line, fence):
            return None
    info = opened.group("info").split(maxsplit=1)
    return CodeBlock(info[0] if info else "", "\n".join(lines[1:-1]))


# ---------------------------------------------------------------------- heading levels

_ATX_HEADING = re.compile(r"^ {0,3}(#{1,6})(?=[ \t]|$)(.*)$")
_SETEXT_H1 = re.compile(r"^ {0,3}=+[ \t]*$")


def shift_headings(text: str, delta: int) -> str:
    """Move every heading outside code blocks by ``delta`` levels (FMT-007).

    Markdown sections are stored one level below their field heading, so that field
    headings are the only level-1 headings of a body. Levels stay within 1..6; a setext
    level-1 heading is rewritten as an ATX heading first.
    """
    lines = text.split("\n")
    out: list[str] = []
    fence: str | None = None
    for line in lines:
        if fence is not None:
            if _closes(line, fence):
                fence = None
            out.append(line)
            continue
        opened = _FENCE_OPEN.match(line)
        if opened is not None and not (
            opened.group("fence")[0] == "`" and "`" in opened.group("info")
        ):
            fence = opened.group("fence")
            out.append(line)
            continue
        if _SETEXT_H1.match(line) and out and out[-1].strip() and not out[-1].startswith("#"):
            line = "#" + " " + out.pop().strip()
        heading = _ATX_HEADING.match(line)
        if heading is not None:
            level = min(6, max(1, len(heading.group(1)) + delta))
            line = "#" * level + heading.group(2)
        out.append(line)
    return "\n".join(out)
