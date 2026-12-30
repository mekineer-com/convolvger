"""Lifting numbered citation markers out of an answer's Markdown.

Several providers number their citations inline -- DeepSeek writes
``[citation:3]``, Qwen writes ``[[3]]`` -- and each number points at a
search result the payload carries beside the answer. Left in, the
markers clutter the document a reader sees with numbers that lead
nowhere, since the results they name are kept in the JSON and not
rendered.

Two things make a marker safe to lift, and both are checked. It must
resolve: a number the payload has no result for is left where it is and
reported, because text this tool cannot account for is shown rather
than hidden. And it must not be inside code: ``x = [[3]]`` in a Python
answer is a nested list, not a citation, and a fenced or inline code
span is content whatever it looks like.

A marker that resolves is replaced rather than dropped when the caller
asks: the reader then sees ``[1]``, ``[2]`` and a list of what they name
under the message, numbered in the order the message first cites each
source, whatever the provider's own numbering. ``Sources`` keeps that
count and builds the list.

Nothing here knows a provider. The caller supplies the marker pattern,
whose first group is the number, and says which numbers resolve.
"""

import re
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, field

from markdown_it import MarkdownIt
from markdown_it.token import Token

from convolvger.core.models import Citation

MARKDOWN = MarkdownIt()
INLINE = re.compile(r"(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\1(?!`)", re.S)
"""An inline code span, which as in CommonMark may wrap a line but never
crosses a blank one. Without that limit, one stray backtick in prose pairs
with a backtick paragraphs later and hides every citation between them."""


@dataclass
class Lifted:
    """The visible text, and what happened to each marker outside code."""

    text: str
    lifted: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def _within(position: int, intervals: list[tuple[int, int]], lows: list[int]) -> bool:
    """True when ``position`` lies in one of the sorted, disjoint ``intervals``.

    A binary search, not a scan: a text with thousands of stray
    backticks has thousands of spans, and checking each one against
    every other made the time grow with the square of their number.
    """
    index = bisect_right(lows, position) - 1
    return index >= 0 and position < intervals[index][1]


def _block_spans(text: str) -> list[tuple[int, int]]:
    """The fenced and indented code blocks, as a Markdown reader finds them."""
    offsets = [0, *(m.end() for m in re.finditer(r"\r\n?|\n", text)), len(text)]
    tokens: list[Token] = []
    MARKDOWN.block.parse(re.sub(r"\r\n?", "\n", text), MARKDOWN, {}, tokens)
    return [
        (offsets[token.map[0]], offsets[token.map[1]])
        for token in tokens
        if token.type in ("fence", "code_block") and token.map
    ]


def code_spans(text: str) -> list[tuple[int, int]]:
    """Return disjoint code spans in order. Inline code cannot cross a block."""
    spans: list[tuple[int, int]] = []
    position = 0
    for start, end in _block_spans(text):
        spans.extend(m.span() for m in INLINE.finditer(text, position, start))
        spans.append((start, end))
        position = end
    spans.extend(m.span() for m in INLINE.finditer(text, position))
    return spans


class Sources:
    """The sources one message cites, numbered by first citation.

    ``describe`` gives the link and title of the source a provider's own
    reference names. A source cited twice keeps its first number.
    """

    def __init__(
        self, describe: Callable[[str], tuple[str | None, str | None]]
    ) -> None:
        self._describe = describe
        self._numbers: dict[str, int] = {}
        self.citations: list[Citation] = []

    def number(self, ref: str) -> int:
        """Return the number ``ref`` is shown as, giving it the next one if new."""
        known = self._numbers.get(ref)
        if known is not None:
            return known
        number = len(self._numbers) + 1
        self._numbers[ref] = number
        url, title = self._describe(ref)
        self.citations.append(Citation(number=number, url=url, title=title, ref=ref))
        return number

    def marker(self, ref: str) -> str:
        """The marker a reader sees in place of the provider's own."""
        return f"[{self.number(ref)}]"


def lift(
    text: str,
    marker: re.Pattern[str],
    resolves: Callable[[str], bool],
    replacement: Callable[[str], str] | None = None,
) -> Lifted:
    """Remove every marker that resolves and lies outside code.

    With ``replacement``, a resolving marker is replaced by what it
    returns for the marker's number instead of being removed.
    """
    spans = code_spans(text)
    lows = [low for low, _ in spans]
    kept: list[str] = []
    result = Lifted(text="")
    position = 0
    for match in marker.finditer(text):
        if _within(match.start(), spans, lows):
            continue
        if not resolves(match.group(1)):
            result.unresolved.append(match.group(0))
            continue
        kept.append(text[position : match.start()])
        if replacement is not None:
            kept.append(replacement(match.group(1)))
        result.lifted.append(match.group(0))
        position = match.end()
    kept.append(text[position:])
    result.text = "".join(kept)
    return result


def markdown_link(text: str, url: str) -> str:
    """A Markdown link that neither its text nor its address can break.

    The text escapes its brackets, and its backslashes so that one cannot
    escape a bracket of the link itself. The address is written between angle
    brackets, which allow spaces and parentheses; only the brackets
    themselves and line breaks could end it early, so those are
    percent-encoded, as a browser would send them.
    """
    safe = text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    address = (
        url.replace("<", "%3C").replace(">", "%3E").replace("\n", "%0A")
    ).replace("\r", "%0D")
    return f"[{safe}](<{address}>)"
