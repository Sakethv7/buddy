from __future__ import annotations

import re


_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n?", flags=re.DOTALL)
_FENCED_MD_RE = re.compile(
    r"\A```(?:markdown|md)?\s*\n(?P<body>.*)\n```\s*\Z",
    flags=re.DOTALL | re.IGNORECASE,
)


def split_frontmatter(text: str) -> tuple[str, str]:
    """Return (frontmatter, body). Frontmatter includes delimiters when present."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return "", text
    return text[:match.end()], text[match.end():]


def unwrap_markdown_response(text: str) -> str:
    """
    Strip a single outer fenced markdown block from model output.
    Leaves plain markdown untouched.
    """
    stripped = text.strip()
    match = _FENCED_MD_RE.match(stripped)
    if match:
        return match.group("body").strip("\n")
    return stripped
