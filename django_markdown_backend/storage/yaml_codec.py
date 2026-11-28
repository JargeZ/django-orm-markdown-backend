"""Frontmatter serialization that is safe for both YAML 1.1 and YAML 1.2 readers.

PyYAML implements YAML 1.1, iwe parses YAML 1.2. A string is emitted unquoted only when
neither version would read it back as something else (docs/spec/04-format.md FMT-006).
"""

from __future__ import annotations

import datetime
import re
from typing import Any

import yaml


class TimestampText(str):
    """An ISO 8601 date-time string emitted as a plain (unquoted) YAML scalar."""

    __slots__ = ()


class _Dumper(yaml.SafeDumper):
    pass


# YAML 1.2 core-schema scalars that YAML 1.1 reads as strings. Registering them as implicit
# resolvers makes PyYAML quote such strings instead of emitting them plain.
_YAML12_RESOLVERS: list[tuple[str, str, str]] = [
    ("tag:yaml.org,2002:int", r"^[-+]?0o[0-7]+$", "-+0"),
    ("tag:yaml.org,2002:int", r"^[-+]?0x[0-9a-fA-F]+$", "-+0"),
    ("tag:yaml.org,2002:int", r"^[-+]?[0-9]+$", "-+0123456789"),
    (
        "tag:yaml.org,2002:float",
        r"^[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?$",
        "-+0123456789.",
    ),
    ("tag:yaml.org,2002:float", r"^[-+]?\.(inf|Inf|INF)$", "-+."),
    ("tag:yaml.org,2002:float", r"^\.(nan|NaN|NAN)$", "."),
    ("tag:yaml.org,2002:bool", r"^(true|True|TRUE|false|False|FALSE)$", "tTfF"),
    ("tag:yaml.org,2002:null", r"^(~|null|Null|NULL)$", "~nN"),
]

for _tag, _pattern, _first in _YAML12_RESOLVERS:
    _Dumper.add_implicit_resolver(_tag, re.compile(_pattern), list(_first))


# Characters a YAML reader would fold, normalize or reject outside double quotes (NEL and the
# Unicode line separators are line breaks in YAML, "\r" is normalized to "\n").
_NEEDS_ESCAPES = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff]")


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    if _NEEDS_ESCAPES.search(data):
        style: str | None = '"'
    else:
        style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


def _represent_timestamp(dumper: yaml.SafeDumper, data: TimestampText) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:timestamp", str(data))


def _represent_date(dumper: yaml.SafeDumper, data: datetime.date) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:timestamp", data.isoformat())


_Dumper.add_representer(str, _represent_str)
_Dumper.add_representer(TimestampText, _represent_timestamp)
_Dumper.add_representer(datetime.date, _represent_date)


def dump_mapping(data: dict[str, Any]) -> str:
    """Serialize a frontmatter mapping (without ``---`` fences)."""
    if not data:
        return ""
    text: str = yaml.dump(
        data,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=2**31 - 1,
        indent=2,
    )
    return text


def render_document(frontmatter: dict[str, Any], body: str) -> str:
    """Assemble a Markdown document: YAML frontmatter fences and the body.

    The frontmatter block is always present: ``iwe update -c`` keeps the old frontmatter when
    the new content has none, and treats an empty ``---``/``---`` pair as body text, so an
    empty mapping is written as ``{}``.
    """
    mapping = dump_mapping(frontmatter) if frontmatter else "{}\n"
    parts = [f"---\n{mapping}---\n"]
    if body:
        parts.append("\n")
        parts.append(body if body.endswith("\n") else body + "\n")
    return "".join(parts)


def dump_value(value: Any) -> str:
    """Serialize any JSON-like value as a YAML document (for ``yaml`` code blocks)."""
    text: str = yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=2**31 - 1,
        indent=2,
    )
    if text.endswith("\n...\n"):
        text = text[: -len("...\n")]
    return text.rstrip("\n")
