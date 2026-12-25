"""Markdown rendering of a canonical conversation.

This renderer produces a reader-facing document, not a complete record.
Following the OAIS distinction between an archival package and a
dissemination package, it may omit content the provider itself withheld
(hidden messages) or deactivated (branched-away messages). Every
omission is reported in the provenance header, so the rendered file
stays a trustworthy representation of what the snapshot contained.

The header also names what the provider itself did not serve. Those
are the findings bearing on completeness, and they answer the question
a reader of this file actually has. Findings bearing on fidelity are
counted rather than named: they record what this tool could not model,
which is a fact about the extraction and belongs to the JSON archive.
Observations are merged across messages for display, because the
message id that keeps them apart in the record is not shown here and
cannot be: this file has no anchor a reader could follow. The counts
are summed, so nothing is lost -- only the attribution, which the JSON
still carries.
No verdict is rendered here -- ``convolvger verify`` recomputes one
from the archive on demand, and a verdict written into a file would
outlive the reasoning behind it.

Nothing here is provider-specific.
"""

import json
from datetime import datetime
from itertools import groupby
from typing import Any

from convolvger.core.citations import markdown_link
from convolvger.core.findings import Finding, Level, collapse
from convolvger.core.markdown import fenced_code, inline_code
from convolvger.core.models import (
    CONVERSATION_RECIPIENTS,
    Citation,
    CodeBlock,
    ContentBlock,
    Conversation,
    Message,
    MessageRole,
    ReasoningBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UnknownBlock,
)
from convolvger.validation.aspects import ASPECTS, Aspect

ROLE_HEADINGS = {
    MessageRole.USER: "User",
    MessageRole.ASSISTANT: "Assistant",
    MessageRole.SYSTEM: "System",
    MessageRole.TOOL: "Tool",
    MessageRole.UNKNOWN: "Unknown",
}


def _reference(raw: dict[str, Any]) -> str | None:
    """A readable label for an unmodelled block, from what it carries.

    A block this version does not model may still hold a title and a
    link the provider served, and dropping them leaves the reader a
    placeholder where a source was. The keys are read generically
    rather than per provider: nothing here knows what a ``knowledge``
    block is, only that a string ``title`` or ``url`` is worth showing.
    Neither present means there is nothing to say, and the block keeps
    its placeholder rather than inventing one.
    """
    title = raw.get("title")
    url = raw.get("url")
    if isinstance(title, str) and title.strip():
        title = " ".join(title.split())
    else:
        title = None
    url = url.strip() if isinstance(url, str) and url.strip() else None
    if title and url:
        return markdown_link(title, url)
    return title or url


def _sources(citations: list[Citation]) -> str:
    """The sources a message cites, numbered as its text shows them."""
    lines = ["**Sources**", ""]
    for citation in citations:
        title = " ".join(citation.title.split()) if citation.title else None
        if citation.url:
            entry = markdown_link(title or citation.url, citation.url)
        else:
            entry = title or "(no link or title served)"
        lines.append(f"{citation.number}. {entry}")
    return "\n".join(lines)


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def _render_block(block: ContentBlock) -> str:
    if isinstance(block, TextBlock):
        return block.text
    if isinstance(block, CodeBlock):
        return fenced_code(block.text, block.language)
    if isinstance(block, ReasoningBlock):
        label = f"**Reasoning — {block.label}**" if block.label else "**Reasoning**"
        return f"{label}\n{_quote(block.text)}"
    if isinstance(block, ToolUseBlock):
        header = f"**Tool call — `{block.name}`**"
        if not block.input:
            return f"{header}\n> (no arguments recorded)"
        arguments = json.dumps(block.input, indent=2, ensure_ascii=False)
        return f"{header}\n```json\n{arguments}\n```"
    if isinstance(block, ToolResultBlock):
        named = f" — `{block.name}`" if block.name else ""
        header = f"**Tool result{named}**"
        if block.is_error:
            header = f"{header} (the provider reported an error)"
        if not block.content:
            return f"{header}\n> (the shared snapshot carried no result)"
        body = "\n\n".join(_render_block(item) for item in block.content)
        return f"{header}\n{body}"
    if isinstance(block, UnknownBlock):
        header = f"**Unrendered content — `{block.type}`**"
        if block.text:
            return f"{header}\n{_quote(block.text)}"
        reference = _reference(block.raw)
        if reference:
            return (
                f"{header}\n> {reference}\n"
                "> (the full block is preserved in the JSON export)"
            )
        return f"{header}\n> (preserved in the JSON export)"
    raise TypeError(f"Unsupported content block: {type(block).__name__}")


def _heading(message: Message) -> str:
    heading = ROLE_HEADINGS.get(message.role, "Unknown")
    if message.author:
        heading = f"{heading} ({message.author})"
    notes = []
    if not message.visible:
        notes.append("hidden")
    if not message.active:
        notes.append("deactivated")
    if message.recipient and message.recipient != "all":
        notes.append(f"to {message.recipient}")
    suffix = f" — {', '.join(notes)}" if notes else ""
    return f"## {heading}{suffix}"


def _reading_copy(message: Message) -> tuple[list[ContentBlock], int]:
    """Replace consecutive tool blocks with one marker in their original position."""
    tool_message = message.role == MessageRole.TOOL or (
        message.role == MessageRole.ASSISTANT
        and message.recipient not in CONVERSATION_RECIPIENTS
    )
    tool_name = (
        message.author if message.role == MessageRole.TOOL else message.recipient
    )

    def hidden(block: ContentBlock) -> bool:
        return tool_message or isinstance(block, (ToolUseBlock, ToolResultBlock))

    content: list[ContentBlock] = []
    omitted = 0
    for hide, blocks in groupby(message.content, hidden):
        if not hide:
            content.extend(blocks)
            continue
        names: dict[str, None] = {}
        for block in blocks:
            omitted += 1
            name = (
                block.name
                if isinstance(block, (ToolUseBlock, ToolResultBlock))
                else tool_name
            )
            if name and name.strip():
                names[inline_code(" ".join(name.split()))] = None
        label = "tools" if len(names) > 1 else "tool"
        detail = ": " + ", ".join(names) if names else ""
        content.append(TextBlock(text=f"[Hidden {label}{detail}]"))
    return content, omitted


def _render_message(message: Message, content: list[ContentBlock]) -> str:
    parts = [_heading(message)]
    if message.timestamp:
        parts.append(f"*{message.timestamp.isoformat()}*")
    parts.extend(_render_block(block) for block in content)
    if message.citations:
        parts.append(_sources(message.citations))
    return "\n\n".join(parts)


def _title(title: str | None) -> str:
    """The title on one line: a heading ends at the first line break."""
    if title is None or not title.strip():
        return "Untitled conversation"
    return " ".join(title.split())


def _provenance(
    conversation: Conversation,
    rendered: int,
    omitted_hidden: int,
    omitted_inactive: int,
    omitted_empty: int,
    omitted_roles: int,
    omitted_tools: int,
    findings: list[Finding] | None,
    fetched_at: datetime | None,
) -> str:
    lines = [
        f"# {_title(conversation.title)}",
        "",
        f"- Source: {conversation.source_url}",
        f"- Provider: {conversation.provider}",
    ]
    if conversation.id:
        lines.append(f"- Conversation id: {conversation.id}")
    if conversation.created_at:
        lines.append(f"- Snapshot created: {conversation.created_at.isoformat()}")
    if fetched_at:
        lines.append(f"- Retrieved: {fetched_at.isoformat()}")
    lines.append(
        f"- Messages: {len(conversation.messages)} in snapshot, {rendered} rendered"
    )
    if omitted_hidden:
        lines.append(f"- Omitted as hidden by the provider: {omitted_hidden}")
    if omitted_inactive:
        lines.append(f"- Omitted as deactivated branches: {omitted_inactive}")
    if omitted_empty:
        lines.append(f"- Omitted as carrying no renderable content: {omitted_empty}")
    if omitted_roles:
        lines.append(f"- Omitted by role filter: {omitted_roles}")
    if omitted_hidden or omitted_inactive or omitted_empty or omitted_roles:
        lines.append("- Omitted messages are preserved in full in the JSON export.")
    if omitted_tools:
        lines.append(f"- Omitted tool blocks: {omitted_tools} (kept in JSON)")
    withheld = collapse(
        item.model_copy(update={"message_id": None})
        for item in findings or []
        if ASPECTS.get(item.code) is Aspect.COMPLETENESS
    )
    if withheld:
        lines.append("- Referenced by the snapshot but not served:")
        for item in withheld:
            seen = f" (x{item.occurrences})" if item.occurrences > 1 else ""
            lines.append(f"  - {item.code}: {item.message}{seen}")
    for level in (Level.WARNING, Level.NOTE):
        count = sum(1 for item in findings or [] if item.level is level)
        if count:
            lines.append(f"- Extraction {level.value}s: {count}")
    if findings:
        lines.append("- Every finding is recorded in full in the JSON export.")
    lines.extend(
        [
            "",
            (
                "> **Note on snapshots.** A provider's public share page can "
                "change after it is published: content present when a "
                "conversation was shared may be withheld or altered later. "
                "This archive records what the snapshot contained when it "
                "was retrieved, and nothing more."
            ),
        ]
    )
    return "\n".join(lines)


def render_markdown(
    conversation: Conversation,
    *,
    include_hidden: bool = False,
    include_inactive: bool = False,
    hide_tools: bool = False,
    exclude_roles: frozenset[MessageRole] = frozenset(),
    findings: list[Finding] | None = None,
    fetched_at: datetime | None = None,
) -> str:
    """Render a conversation as Markdown.

    Hidden and deactivated messages are omitted by default and the
    omission is recorded in the header. Pass the flags to include them.
    Set hide_tools to skip tool calls and their results without changing the archive.
    """
    selected: list[str] = []
    omitted_hidden = 0
    omitted_inactive = 0
    omitted_empty = 0
    omitted_roles = 0
    omitted_tools = 0
    rendered = 0

    for message in conversation.messages:
        if not message.visible and not include_hidden:
            omitted_hidden += 1
            continue
        if not message.active and not include_inactive:
            omitted_inactive += 1
            continue
        if not message.content:
            omitted_empty += 1
            continue
        if message.role in exclude_roles:
            omitted_roles += 1
            continue
        content = message.content
        if hide_tools:
            content, omitted = _reading_copy(message)
            omitted_tools += omitted
            if omitted == len(message.content) and not message.citations:
                marker = _render_block(content[0])
                if not selected or selected[-1] != marker:
                    selected.append(marker)
                continue
        selected.append(_render_message(message, content))
        rendered += 1

    sections = [
        _provenance(
            conversation,
            rendered,
            omitted_hidden,
            omitted_inactive,
            omitted_empty,
            omitted_roles,
            omitted_tools,
            findings,
            fetched_at,
        ),
        *selected,
    ]
    return "\n\n".join(sections) + "\n"
