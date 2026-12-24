"""Code delimiters shared by Markdown exports and HTML imports."""

import re


def _delimiter(text: str, mark: str, minimum: int) -> str:
    longest = max(map(len, re.findall(mark + "+", text)), default=0)
    return mark * max(minimum, longest + 1)


def fenced_code(text: str, language: str | None = None) -> str:
    # A backtick in the language would invalidate a backtick fence.
    fence = _delimiter(text, "~" if language and "`" in language else "`", 3)
    return f"{fence}{language or ''}\n{text}\n{fence}"


def inline_code(text: str) -> str:
    mark = _delimiter(text, "`", 1)
    if text.startswith("`") or text.endswith("`"):
        text = f" {text} "
    return f"{mark}{text}{mark}"
