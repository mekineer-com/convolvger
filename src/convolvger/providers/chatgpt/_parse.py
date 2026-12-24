"""Mapping of a decoded ChatGPT share snapshot onto a Conversation."""

import re
from datetime import UTC, datetime
from typing import Any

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
from convolvger.providers.chatgpt import _widgets
from convolvger.providers.chatgpt._content import to_blocks
from convolvger.providers.chatgpt._turbostream import decode_html, load_json

PROVIDER = "chatgpt"
PASSTHROUGH_KEYS = ("channel", "end_turn")

SCAFFOLDING_RECIPIENTS = (None, "all", "assistant")
"""Recipients that address a message inside the conversation.

A recipient outside this set names a tool, so an empty message sent
there is content the snapshot did not carry. An empty message
addressed inside the conversation is expected instead: OpenAI does
not share custom instructions with share-link viewers, so those
nodes arrive empty in every such capture.
"""


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=UTC)
    return None


def _role(raw: Any, findings: list[Finding]) -> MessageRole:
    try:
        return MessageRole(raw)
    except ValueError:
        findings.append(finding("unrecognised_role", f"{raw!r} preserved as unknown"))
        return MessageRole.UNKNOWN


_ABSENT = object()
"""Marks a weight the snapshot did not carry at all.

``dict.get`` cannot tell an omitted key from an explicit null, and the
two mean different things: one is a field this snapshot never had, the
other is a value ChatGPT was not expected to send.
"""


def _active(
    weight: Any, findings: list[Finding], message_id: str | None = None
) -> bool:
    if weight is _ABSENT:
        findings.append(
            finding(
                "message_weight_absent",
                "no weight in snapshot; recorded as active",
                message_id,
            )
        )
        return True
    if weight in (0, 0.0):
        return False
    if weight in (1, 1.0):
        return True
    findings.append(
        finding("unexpected_message_weight", f"{weight!r} treated as active")
    )
    return True


def _share_payload(decoded: dict[str, Any], findings: list[Finding]) -> dict[str, Any]:
    loader = decoded.get("loaderData")
    if not isinstance(loader, dict):
        raise ParseError("Snapshot has no loaderData", findings)

    for value in loader.values():
        if isinstance(value, dict) and "serverResponse" in value:
            server = value["serverResponse"]
            data = server.get("data") if isinstance(server, dict) else None
            if isinstance(data, dict):
                return data

    raise ParseError("Snapshot contains no shared conversation payload", findings)


def _message(node: dict[str, Any], findings: list[Finding]) -> Message | None:
    raw = node.get("message")
    if not isinstance(raw, dict):
        return None

    for field in ("author", "metadata", "content"):
        if raw.get(field) is not None and not isinstance(raw[field], dict):
            raise ParseError(f"Invalid ChatGPT message {field}", findings)
    author = raw.get("author") or {}
    metadata = dict(raw.get("metadata") or {})
    hidden = metadata.pop("is_visually_hidden_from_conversation", False)
    references = metadata.pop("content_references", None)
    passthrough = {
        key: raw[key] for key in PASSTHROUGH_KEYS if raw.get(key) is not None
    }
    if metadata:
        passthrough["metadata"] = metadata
    if references:
        passthrough["content_references"] = references
    content = to_blocks(raw.get("content"), findings, passthrough)
    if not content:
        content_type = (raw.get("content") or {}).get("content_type")
        withheld = raw.get("recipient") not in SCAFFOLDING_RECIPIENTS
        findings.append(
            finding(
                "message_content_withheld" if withheld else "message_has_no_content",
                f"no content blocks (content_type={content_type!r})",
                raw.get("id"),
            )
        )
    role = _role(author.get("role"), findings)
    citations: list[Citation] = []
    # Reference offsets address one answer, not each part independently.
    if role is MessageRole.ASSISTANT:
        parts = [block.text for block in content if isinstance(block, TextBlock)]
        single = len(content) == 1 and len(parts) == 1
        if single:
            refs = references if isinstance(references, list) else []
            text, citations = _widgets.expand_widgets(parts[0], refs, findings)
            if text != parts[0]:
                passthrough["content"] = raw["content"]
                content = [TextBlock(text=text)] if text else []
        elif any(_widgets.WIDGET.search(part) for part in parts):
            findings.append(
                finding(
                    "unmodelled_content_type", "unresolved multipart ChatGPT widget"
                )
            )

    return Message(
        id=raw.get("id"),
        role=role,
        author=author.get("name"),
        timestamp=_timestamp(raw.get("create_time")),
        content=content,
        visible=not hidden,
        active=_active(raw.get("weight", _ABSENT), findings, raw.get("id")),
        status=raw.get("status"),
        recipient=raw.get("recipient"),
        citations=citations,
        provider_metadata=passthrough,
    )


def parse(source: RawSource) -> ParseResult:
    """Convert a fetched ChatGPT share snapshot into a Conversation."""
    findings: list[Finding] = []
    legacy = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', source.content, re.S
    )
    if legacy or source.content.lstrip().startswith("{"):
        try:
            payload = load_json(legacy[1] if legacy else source.content, findings)
            if legacy:
                payload = payload["props"]["pageProps"]["serverResponse"]["data"]
                if not isinstance(payload, dict):
                    raise ValueError("missing conversation")
        except (KeyError, TypeError) as exc:
            raise ParseError("Invalid saved ChatGPT page", findings) from exc
        except ValueError as exc:
            raise ParseError(f"Invalid ChatGPT share JSON: {exc}") from exc
    else:
        decoded = decode_html(source.content)
        findings.extend(decoded.findings)
        payload = _share_payload(decoded.value, findings)
    nodes = payload.get("linear_conversation")
    if not isinstance(nodes, list):
        raise ParseError("Snapshot has no linear_conversation", findings)

    messages = [
        message
        for node in nodes
        if isinstance(node, dict) and (message := _message(node, findings)) is not None
    ]
    if not messages:
        raise ParseError("Snapshot contains no messages", findings)

    conversation = Conversation(
        id=payload.get("conversation_id") or payload.get("id"),
        provider=PROVIDER,
        source_url=source.url,
        title=payload.get("title"),
        created_at=_timestamp(payload.get("create_time")),
        updated_at=_timestamp(payload.get("update_time")),
        messages=messages,
    )
    return ParseResult(conversation=conversation, findings=collapse(findings))
