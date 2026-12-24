"""Read AI Mode turns from a rendered page or the original answer response."""

import re
from html import unescape
from html.parser import HTMLParser

from convolvger.core import jsonload
from convolvger.core.citations import Sources
from convolvger.core.findings import finding
from convolvger.core.markdown import fenced_code, inline_code
from convolvger.core.models import (
    CodeBlock,
    ContentBlock,
    Conversation,
    Message,
    MessageRole,
    TextBlock,
)
from convolvger.core.results import ParseError, ParseResult
from convolvger.core.source import RawSource

VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
IGNORE = {
    "aside",
    "button",
    "footer",
    "form",
    "iframe",
    "nav",
    "noscript",
    "script",
    "style",
    "svg",
    "template",
    "textarea",
}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK = HEADINGS | {
    "div",
    "p",
    "li",
    "section",
    "article",
    "blockquote",
    "dt",
    "dd",
    "figcaption",
}
CHALLENGE = (
    "The saved page contains a Google bot challenge (CAPTCHA), not a conversation. "
    "Save the rendered conversation in your browser and retry with --from-file."
)
INCOMPLETE = (
    "Google AI Mode conversation is incomplete: expected a prompt "
    "and a rendered answer for each turn."
)


def _table(rows: list[list[str]]) -> str:
    # Markdown readers discard cells beyond the header's width.
    width = max(map(len, rows), default=0)
    if not width:
        return ""
    rows.insert(1, ["---"] * width)
    lines = []
    for row in rows:
        row.extend([""] * (width - len(row)))
        lines.append("| " + " | ".join(row) + " |")
    return "\n\n" + "\n".join(lines) + "\n\n"


class _CitationGroups(HTMLParser):
    """Google puts source cards after the claims, sometimes after a whole list."""

    def __init__(self) -> None:
        super().__init__()
        self.urls: dict[str, dict[str, None]] = {}
        self.titles: dict[str, str] = {}
        self.card = False
        self.unread = 0
        self.hidden_url = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.card = tag == "div" and "data-crb-el" in dict(attrs)

    def handle_endtag(self, tag: str) -> None:
        self.card = False

    def handle_comment(self, data: str) -> None:
        if not self.card or "|[[" not in data:
            return
        self.card = False
        self.unread += 1
        try:
            payload = jsonload.loads(unescape(data.split("|", 4)[-1]))
        except ValueError:
            return
        # A full card embeds its URL in the description. A repeated source
        # has only a reference number there and carries its URL separately.
        match payload:
            case [[str(group), [title, _, _, _, _, str(url), *_], *_]]:
                if isinstance(title, str) and title.strip():
                    self.titles[url] = title
            case [[str(group), [str()], None, 0, str(url), *_]]:
                pass
            case _:
                return
        if url.startswith(("https://", "http://", "/goto?url=")):
            self.urls.setdefault(f"nCd0md|{group}-|", {})[url] = None
            self.unread -= 1

    def describe(self, ref: str) -> tuple[str | None, str | None]:
        if ref.startswith("/goto?url="):
            self.hidden_url = True
            return None, self.titles.get(ref)
        return ref, self.titles.get(ref)


class _Turns(HTMLParser):
    def __init__(self, groups: _CitationGroups) -> None:
        super().__init__()
        self.groups = groups
        self.group_depth = 0
        self.group_links: dict[str, None] = {}
        self.messages: list[Message] = []
        self.stack: list[str] = []
        self.skip: int | None = None
        self.root: int | None = None
        self.container: str | None = None
        self.pending: str | None = None
        self.role = MessageRole.USER
        self.heading = False
        self.blocks: list[ContentBlock] = []
        self.parts: list[str] = []
        self.rows: list[list[str]] = []
        self.cell_start = 0
        self.lists: list[int | None] = []
        self.items: list[int] = []
        self.formats: dict[int, int] = {}
        self.sources = Sources(groups.describe)
        self.link: str | None = None
        self.omitted_image = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in VOID:
            self.stack.append(tag)
        if self.skip is not None:
            return
        if tag in VOID:
            if tag == "br" and self.root is not None:
                self.parts.append("\n")
            if tag == "img" and self.root is not None and dict(attrs).get("alt") != "":
                self.omitted_image = True
            return
        a = dict(attrs)
        if a.get("id") in {"captcha-form", "recaptcha"} or (
            tag == "iframe" and "/recaptcha/" in (a.get("src") or "")
        ):
            raise ParseError(CHALLENGE)
        classes = set((a.get("class") or "").split())
        if (
            tag in IGNORE
            or "hidden" in a
            or re.search(r"(?:^|;)\s*display\s*:\s*none\b", a.get("style") or "", re.I)
            or a.get("aria-hidden") == "true"
            or a.get("role") == "button"
            or (a.get("id") or "").startswith("table-export-desc-aim-table-")
            or a.get("data-xid") == "aim-aside-initial-corroboration-container"
            or (tag in {"h2", "span"} and "iMqumd" in classes)
            or classes & {"N6Axvb", "L6HOGc", "kwdzO"}
        ):
            self.skip = len(self.stack)
            return
        prompt = bool(classes & {"VndcI", "Ax52xb"}) or (
            {"ilZyRc", "R7mRQb"} <= classes and "hzIy" not in classes
        )
        answer = a.get("data-xid") == "VpUvz" or "mZJni" in classes
        if self.root is not None and (
            (prompt and self.role == MessageRole.ASSISTANT)
            or (answer and self.role == MessageRole.USER)
        ):
            raise ParseError(INCOMPLETE)
        heading = tag == "h3" and bool(classes & {"MheKwc", "iMqumd"})
        # Before rendering, Google sends an empty answer followed by fragments
        # addressed to its container. Other containers hold sidebar content.
        if self.pending and self.root is None:
            if (
                a.get("data-sn-op") == "2"
                and a.get("data-target-container-id") == self.pending
            ):
                self.root = len(self.stack)
                return
            if prompt or answer or heading:
                self._finish()
        if (
            self.role == MessageRole.ASSISTANT
            and self.root == len(self.stack) - 1
            and (container := a.get("data-container-id"))
        ):
            self.container = container
        # Some turns only name the prompt in the accessible answer heading.
        if heading:
            if self.root is not None or len(self.messages) % 2:
                self.skip = len(self.stack)
                return
            self.heading = True
            self.role = MessageRole.USER
            self.root = len(self.stack)
        elif self.root is None:
            # tonYlb wraps the whole shared thread. Its first prompt-shaped
            # child can be an empty placeholder rather than an actual turn.
            if prompt:
                self.role = MessageRole.USER
            elif answer:
                self.role = MessageRole.ASSISTANT
            else:
                return
            self.root = len(self.stack)
        elif tag == "tr" and self.stack.count("table") == 1:
            self.rows.append([])
        elif tag in {"th", "td"} and self.rows and self.stack.count("table") == 1:
            if tag == "td" and self.rows == [[]]:
                self.rows.append([])  # No header: keep the first row as data.
            self.cell_start = len(self.parts)
        elif tag == "pre" and self.role == MessageRole.ASSISTANT and not self.rows:
            if self.items:
                self.formats[len(self.stack)] = len(self.parts)
            else:
                self._flush()
        elif tag in {"ul", "ol"} and not self.rows:
            start = a.get("start") or ""
            number = int(start) if re.fullmatch(r"[0-9]{1,9}", start) else 1
            self.lists.append(number if tag == "ol" else None)
            if not self.items:
                self.parts.append("\n\n")
            elif self.parts and not self.parts[-1].endswith("\n"):
                self.parts.append("\n")
        elif tag == "li" and self.lists and not self.rows:
            self.items.append(len(self.parts))
        elif (
            self.role == MessageRole.ASSISTANT
            and not self.rows
            and (tag in HEADINGS or a.get("role") == "heading")
        ):
            level = tag[1] if tag in HEADINGS else a.get("aria-level")
            depth = int(level) if level in {"3", "4", "5", "6"} else 3
            self.parts.append("\n\n" + "#" * depth + " ")
        elif tag in BLOCK:
            self.parts.append("\n")
        elif tag in {"th", "td"}:
            self.parts.append(" ")
        elif self.role == MessageRole.ASSISTANT and "pre" not in self.stack:
            if tag in {"code", "strong"}:
                self.formats[len(self.stack)] = len(self.parts)
            elif tag == "span" and (
                urls := self.groups.urls.get(a.get("data-suuid") or "")
            ):
                self.group_depth = len(self.stack)
                self.group_links = urls.copy()
            elif tag == "a":
                href = a.get("href") or ""
                if href.startswith(("https://", "http://")):
                    self.link = href

    def handle_data(self, data: str) -> None:
        if self.skip is not None:
            return
        if self.root is not None:
            if "pre" not in self.stack:
                data = re.sub(r"\s+", " ", data)
                if not self.parts or self.parts[-1].endswith("\n"):
                    data = data.lstrip()
            if data:
                self.parts.append(data)
        elif "our systems have detected unusual traffic" in data.lower():
            raise ParseError(CHALLENGE)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            return
        depth = len(self.stack)
        self.stack.pop()
        if self.skip is not None:
            if depth == self.skip:
                self.skip = None
        elif self.root == depth:
            if self.pending:
                self.parts.append("\n")
                self.root = None
            elif self.container and not self.blocks and not "".join(self.parts).strip():
                self.pending = self.container
                self.root = None
            else:
                self._finish()
        elif self.root is not None:
            if depth in self.formats:
                self._end_format(tag, self.formats.pop(depth))
            elif tag in {"th", "td"} and self.rows and self.stack.count("table") == 1:
                cell = "".join(self.parts[self.cell_start :])
                del self.parts[self.cell_start :]
                self.rows[-1].append(" ".join(cell.split()).replace("|", r"\|"))
            elif tag == "table" and "table" not in self.stack:
                self.parts.append(_table(self.rows))
                self.rows.clear()
            elif tag == "pre" and self.role == MessageRole.ASSISTANT and not self.rows:
                self._flush(code=True)
            elif tag == "li" and self.items and not self.rows:
                self._end_item()
            elif tag in {"ul", "ol"} and self.lists and not self.rows:
                self.lists.pop()
                self.parts.append("\n")
            elif tag in BLOCK:
                self.parts.append("\n")
            elif depth == self.group_depth:
                self.parts.extend(self.sources.marker(url) for url in self.group_links)
                self.group_links.clear()
                self.group_depth = 0
            elif tag == "a" and self.link:
                self.parts.append(self.sources.marker(self.link))
                self.group_links.pop(self.link, None)  # Already shown by the widget.
                self.link = None

    def _end_format(self, tag: str, start: int) -> None:
        text = "".join(self.parts[start:])
        if not text.strip():
            return
        if tag == "pre":
            # Keep the fence inside the list, indented with the rest of the item.
            text = "\n" + fenced_code(text.removesuffix("\n")) + "\n"
        elif tag == "code":
            text = inline_code(text)
        else:
            text = text.replace(text.strip(), f"**{text.strip()}**", 1)
        self.parts[start:] = [text]

    def _end_item(self) -> None:
        start = self.items.pop()
        body = "".join(self.parts[start:]).strip()
        del self.parts[start:]
        # Google inserts empty items before and after visible bullets.
        if not body:
            return
        number = self.lists[-1]
        marker = "- " if number is None else f"{number}. "
        if number is not None:
            self.lists[-1] = number + 1
        body = body.replace("\n", "\n" + " " * len(marker))
        self.parts.append(marker + body + "\n")

    def _flush(self, *, code: bool = False) -> None:
        text = "".join(self.parts)
        self.parts.clear()
        if code:
            if text.strip():
                self.blocks.append(CodeBlock(text=text))
            return
        # Indented lines can be literal code inside a list.
        text = "\n".join(
            line if line.startswith("  ") else line.rstrip()
            for line in text.split("\n")
        ).strip()
        if self.heading:
            match = re.fullmatch(
                r'AI Mode response for ["\u201c](.+)["\u201d]', text, re.S
            )
            text = match[1] if match else ""
        if text:
            self.blocks.append(TextBlock(text=re.sub(r"\n{3,}", "\n\n", text)))

    def _finish(self) -> None:
        self._flush()
        self.root = None
        self.container = self.pending = None
        if self.heading:
            self.heading = False
            if not self.blocks:
                return
        expected = MessageRole.ASSISTANT if len(self.messages) % 2 else MessageRole.USER
        if not self.blocks or self.role != expected:
            raise ParseError(INCOMPLETE)
        self.messages.append(
            Message(
                role=self.role, content=self.blocks, citations=self.sources.citations
            )
        )
        self.blocks = []
        self.sources = Sources(self.groups.describe)


def parse(source: RawSource) -> ParseResult:
    groups = _CitationGroups()
    groups.feed(source.content)
    groups.close()
    parser = _Turns(groups)
    parser.feed(source.content)
    parser.close()
    if parser.pending:
        if parser.stack:
            raise ParseError(INCOMPLETE)
        parser._finish()
    if parser.root is not None or len(parser.messages) % 2:
        raise ParseError(INCOMPLETE)
    if not parser.messages:
        raise ParseError(
            "No Google AI Mode answers found. Use --from-file with the rendered conversation HTML, "
            "not a Search shell or share preview."
        )
    first = parser.messages[0].content[0]
    assert isinstance(first, TextBlock)
    findings = []
    if parser.omitted_image:
        findings.append(finding("unmodelled_content_type", "AI Mode image omitted"))
    if groups.unread:
        findings.append(
            finding("unmodelled_content_type", "AI Mode source card unreadable")
        )
    if groups.hidden_url:
        findings.append(
            finding("unmodelled_content_type", "AI Mode source URL hidden by Google")
        )
    return ParseResult(
        conversation=Conversation(
            provider="aimode",
            source_url=source.url,
            title=first.text,
            messages=parser.messages,
        ),
        findings=findings,
    )
