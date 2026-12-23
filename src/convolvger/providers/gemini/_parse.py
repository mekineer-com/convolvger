"""Mapping of a Gemini share payload onto a Conversation.

The payload is JSPB: nested arrays with no keys, where meaning comes
from position alone. Every index below was measured against a live
share response and confirmed against a reduced fixture built from it.

A Gemini turn holds both sides of an exchange, so each one becomes two
messages: the prompt at ``[2][0][0]`` and the answer at
the selected draft in ``[3][0]``, identified by ``[3][3]``. The Markdown was
complete -- every heading, bullet and table cell of the rendered reply
appears in it. The parallel block tree at ``[3][12]`` supplies what the
Markdown lacks: the source ids attached to spans of the answer. Only
the sources those spans name are listed. Citation rows locate the claims
in the flat Markdown. The original answer parts, when marked, are kept
with the rows and search queries in ``provider_metadata``.

Unlike a keyed snapshot, this cannot be lossless by construction: with
no keys there is no "every field not mapped" to sweep up, so what is
preserved is enumerated by hand and this docstring is the record of
what was looked at. A position not named here is not modelled.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from convolvger.core.citations import Sources, code_spans
from convolvger.core.findings import Finding, collapse, finding
from convolvger.core.models import (
    Citation,
    Conversation,
    Message,
    MessageRole,
    TextBlock,
)
from convolvger.core.results import ParseError, ParseResult
from convolvger.core.source import RawSource
from convolvger.providers.gemini._batchexecute import BatchExecuteError, decode

PROVIDER = "gemini"

CONVERSATION_RPC = "ujx1Bf"
"""The RPC a share page calls to load its conversation."""


def _at(node: Any, *indices: int) -> Any:
    """Return the value at a positional path, or None if it is absent."""
    for index in indices:
        if not isinstance(node, list) or len(node) <= index:
            return None
        node = node[index]
    return node


def _timestamp(value: Any) -> datetime | None:
    """Turn a ``[seconds, nanoseconds]`` pair into a datetime."""
    seconds = _at(value, 0)
    if not isinstance(seconds, int | float):
        return None
    nanos = _at(value, 1)
    fraction = nanos / 1_000_000_000 if isinstance(nanos, int | float) else 0.0
    return datetime.fromtimestamp(seconds + fraction, tz=UTC)


def _references(node: Any) -> Iterator[str]:
    """Read source ids in answer order, including spans in nested list items."""
    if not isinstance(node, list):
        return
    if isinstance(_at(node, 0), int) and isinstance(_at(node, 1), int):
        refs = _at(node, 2, 3, 1)
        if isinstance(refs, list):
            yield from (ref for ref in refs if isinstance(ref, str))
            return
    for child in node:
        yield from _references(child)


def _marked(answer: str, claims: list[tuple[Any, str]]) -> str:
    """Require the quote and both ranges to identify the same occurrence."""
    if not claims:
        return answer
    markdown = answer.encode()
    by_end: dict[int, list[tuple[str, int, int, str]]] = {}
    for claim, marker in claims:
        quote = _at(claim, 0)
        match _at(claim, 3):
            case [[start, end], [low, high]] if (
                isinstance(quote, str)
                and quote.strip()
                and all(type(i) is int for i in (start, end, low, high))
                and 0 <= start < end <= len(markdown)
                and markdown[start:end] == quote.encode()
            ):
                by_end.setdefault(end, []).append((quote, low, high, marker))

    # Exact UTF-8 matches give safe boundaries to decode in one pass.
    # Include the final line ending so EOF stays inside block code.
    code = sorted(code_spans(answer + "\n"), reverse=True)
    parts = []
    position = chars = units = 0
    for end, group in sorted(by_end.items()):
        piece = markdown[position:end].decode()
        parts.append(piece)
        position = end
        chars += len(piece)
        units += len(piece.encode("utf-16-le")) // 2
        while code and code[-1][1] <= chars:
            code.pop()
        if code and code[-1][0] < chars:
            continue
        # The measured share cannot distinguish code points from UTF-16
        # units. Neither interpretation can override the byte range.
        markers = [
            marker
            for quote, low, high, marker in group
            if (low, high) == (chars - len(quote), chars)
            or (low, high) == (units - len(quote.encode("utf-16-le")) // 2, units)
        ]
        parts.extend(dict.fromkeys(markers))
    parts.append(answer[chars:])
    return "".join(parts)


def _cited(
    answer: str, rows: Any, tree: Any, findings: list[Finding], message_id: str | None
) -> tuple[str, list[Citation]]:
    by_id = {}
    for row in rows if isinstance(rows, list) else []:
        ref = _at(row, 3)
        if isinstance(ref, str):
            by_id[ref] = row

    # Different spans can name the same link under different ids. Keep
    # the full URL: even two links to one page can highlight different text.
    titles: dict[str, str] = {}
    sources = Sources(lambda url: (url, titles.get(url)))
    claims = []
    for ref in _references(tree):
        row = by_id.get(ref)
        page = _at(row, 2, 0)
        url, title = _at(page, 0), _at(page, 1)
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            findings.append(
                finding(
                    "unmodelled_content_type",
                    "citation references no source with a web address",
                    message_id,
                )
            )
            continue
        if isinstance(title, str) and title:
            titles[url] = title
        claims.append((_at(row, 0), sources.marker(url)))
    try:
        return _marked(answer, claims), sources.citations
    except UnicodeEncodeError:
        # Damaged Unicode has no reliable byte offsets. The provider
        # replaces and reports unpaired surrogates after parsing.
        return answer, sources.citations


def _messages(turn: Any, index: int, findings: list[Finding]) -> list[Message]:
    response_id = _at(turn, 0, 1)
    identifier = response_id if isinstance(response_id, str) else None
    when = _timestamp(_at(turn, 4))

    prompt = _at(turn, 2, 0, 0)
    drafts, selected = _at(turn, 3, 0), _at(turn, 3, 3)
    draft = _at(drafts, 0)
    if isinstance(drafts, list) and drafts:
        if selected:
            draft = next((d for d in drafts if _at(d, 0) == selected), None)
        if draft is None or (len(drafts) > 1 and not selected):
            raise ParseError(f"Turn {index} has no matching selected answer", findings)
    parts = _at(draft, 1)
    answer = None
    if isinstance(parts, list) and all(isinstance(part, str) for part in parts):
        answer = "\n".join(parts)
    elif draft and parts is None:
        answer = "[Answer omitted by the Gemini share]"
        findings.append(
            finding(
                "message_content_withheld",
                f"turn {index} omitted its answer",
                identifier,
            )
        )

    built: list[Message] = []
    if isinstance(prompt, str) and prompt:
        built.append(
            Message(
                role=MessageRole.USER, timestamp=when, content=[TextBlock(text=prompt)]
            )
        )
    else:
        findings.append(
            finding("message_has_no_content", f"turn {index} carried no prompt text")
        )

    metadata: dict[str, Any] = {}
    content_id = _at(draft, 0)
    if isinstance(content_id, str):
        metadata["response_content_id"] = content_id
    parent = _at(turn, 1)
    if parent is not None:
        metadata["parent"] = parent
    citations = _at(draft, 2, 1)
    if citations:
        metadata["citations"] = citations
    queries = _at(turn, 3, 1)
    if queries:
        metadata["search_queries"] = [query[0] for query in queries if _at(query, 0)]

    if isinstance(answer, str) and answer:
        visible, cited = _cited(
            answer, citations, _at(turn, 3, 12), findings, identifier
        )
        if visible != answer:
            metadata["answer_parts"] = parts
        built.append(
            Message(
                id=identifier,
                role=MessageRole.ASSISTANT,
                timestamp=when,
                content=[TextBlock(text=visible)],
                citations=cited,
                provider_metadata=metadata,
            )
        )
    else:
        findings.append(
            finding(
                "message_has_no_content",
                f"turn {index} carried no answer text",
                message_id=identifier,
            )
        )
    return built


def parse(source: RawSource) -> ParseResult:
    """Map a batchexecute share response onto a Conversation."""
    findings: list[Finding] = []
    try:
        result = decode(source.content)
    except BatchExecuteError as error:
        raise ParseError(str(error), findings=findings) from error

    payloads = [
        item.payload for item in result.envelopes if item.rpc_id == CONVERSATION_RPC
    ]
    if not payloads:
        raise ParseError(
            f"Response carried no {CONVERSATION_RPC} conversation payload",
            findings=result.findings,
        )
    findings.extend(result.findings)

    if payloads[0] is None:
        raise ParseError(
            "Share carried no conversation (deleted, never existed, or made private)",
            findings=findings,
        )

    root = _at(payloads[0], 0)
    turns = _at(root, 1)
    if not isinstance(turns, list) or not turns:
        raise ParseError("Conversation payload carried no turns", findings=findings)

    if all(_timestamp(_at(turn, 4)) is not None for turn in turns):
        turns = sorted(turns, key=lambda turn: _at(turn, 4)[:2])
    messages: list[Message] = []
    for index, turn in enumerate(turns):
        messages.extend(_messages(turn, index, findings))

    stamps = [
        message.timestamp for message in messages if message.timestamp is not None
    ]
    title = _at(root, 2, 1)
    share_id = _at(root, 3)
    model = _at(root, 2, 7, 2)

    metadata: dict[str, Any] = {}
    if isinstance(model, str):
        metadata["model"] = model
    if isinstance(share_id, str):
        metadata["share_id"] = share_id
    retrieved = _timestamp(_at(root, 4))
    if retrieved is not None:
        metadata["payload_timestamp"] = retrieved.isoformat()

    conversation = Conversation(
        id=_at(turns[0], 0, 0),
        provider=PROVIDER,
        source_url=source.url,
        title=title if isinstance(title, str) else None,
        created_at=min(stamps) if stamps else None,
        updated_at=max(stamps) if stamps else None,
        messages=messages,
        provider_metadata=metadata,
    )
    return ParseResult(conversation=conversation, findings=collapse(findings))
