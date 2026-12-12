"""Case-insensitive text search across a project's items."""

import re

CONTEXT_CHARS = 60


def find_all(text: str, query: str, limit: int) -> list[tuple[int, int]]:
    """Return (start, end) code point offsets of case-insensitive matches."""
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    return [
        (m.start(), m.end()) for _, m in zip(range(limit), pattern.finditer(text), strict=False)
    ]


def context(text: str, start: int, end: int) -> tuple[str, str, str]:
    """Text before, the match itself, and text after, trimmed to word boundaries."""
    before = text[max(0, start - CONTEXT_CHARS) : start]
    after = text[end : end + CONTEXT_CHARS]
    if start > CONTEXT_CHARS and " " in before:
        before = "…" + before[before.index(" ") + 1 :]
    if end + CONTEXT_CHARS < len(text) and " " in after:
        after = after[: after.rindex(" ")] + "…"
    return before.replace("\n", " "), text[start:end], after.replace("\n", " ")
