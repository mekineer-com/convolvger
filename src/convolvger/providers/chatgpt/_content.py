"""Mapping of ChatGPT content payloads onto canonical content blocks.

Each ``content_type`` carries its text under a different key, so the
mapping is explicit per type. Unrecognised types are preserved verbatim
as ``UnknownBlock`` rather than dropped.
"""

from typing import Any

from convolvger.core.findings import Finding, finding
from convolvger.core.models import (
    CodeBlock,
    ContentBlock,
    ReasoningBlock,
    TextBlock,
    ToolResultBlock,
    UnknownBlock,
)

THOUGHT_KNOWN_KEYS = frozenset({"summary", "content", "finished"})
"""Thought fields this module maps or deliberately discards as bookkeeping.

Anything outside this set is real content we cannot represent, so the
whole thought is preserved verbatim rather than partially mapped.
"""


def _transcript(part: Any) -> str | None:
    if not isinstance(part, dict):
        return None
    text = part.get("transcript")
    if part.get("content_type") == "audio_transcription":
        text = text or part.get("text")
    return text if isinstance(text, str) and text.strip() else None


def _text_blocks(content: dict[str, Any]) -> list[ContentBlock]:
    blocks: list[ContentBlock] = []
    for part in content.get("parts") or []:
        if isinstance(part, str):
            if part:
                blocks.append(TextBlock(text=part))
        elif transcript := _transcript(part):
            blocks.append(TextBlock(text=transcript))
        else:
            blocks.append(UnknownBlock(type="text_part", raw={"part": part}))
    return blocks


def _code_blocks(content: dict[str, Any]) -> list[ContentBlock]:
    text = content.get("text")
    if not isinstance(text, str) or not text:
        return []
    language = content.get("language")
    if language in (None, "", "unknown"):
        language = None
    return [CodeBlock(text=text, language=language)]


def _thought_blocks(content: dict[str, Any]) -> list[ContentBlock]:
    blocks: list[ContentBlock] = []
    for thought in content.get("thoughts") or []:
        if not isinstance(thought, dict):
            blocks.append(UnknownBlock(type="thoughts", raw={"thought": thought}))
            continue
        summary = thought.get("summary") or None
        body = thought.get("content") or ""
        extras = {
            key: value
            for key, value in thought.items()
            if key not in THOUGHT_KNOWN_KEYS and value not in (None, [], {}, "")
        }
        if not body and not summary:
            continue
        if not body:
            body, summary = summary or "", None
        if extras:
            blocks.append(
                UnknownBlock(type="thoughts", text=body or summary, raw=thought)
            )
        else:
            blocks.append(ReasoningBlock(text=body, label=summary))
    return blocks


def _recap_blocks(content: dict[str, Any]) -> list[ContentBlock]:
    text = content.get("content")
    if not isinstance(text, str) or not text:
        return []
    return [ReasoningBlock(text=text, label="recap")]


def to_blocks(
    content: dict[str, Any] | None,
    findings: list[Finding],
    passthrough: dict[str, Any],
) -> list[ContentBlock]:
    """Convert one ChatGPT content payload into canonical blocks."""
    if not content:
        return []

    content_type = content.get("content_type")
    parts = content.get("parts")
    if (
        content_type in ("text", "multimodal_text", None)
        and isinstance(parts, list)
        and any(_transcript(part) for part in parts)
    ):
        passthrough["content"] = content
        blocks = _text_blocks(content)
        if any(isinstance(block, UnknownBlock) for block in blocks):
            findings.append(finding("unmodelled_content_type", "unrendered attachment"))
        return blocks
    if content_type == "text" or (
        content_type is None and isinstance(content.get("parts"), list)
    ):
        return _text_blocks(content)
    if content_type == "code":
        return _code_blocks(content)
    if content_type == "execution_output":
        text = content.get("text")
        if isinstance(text, str) and text:
            return [ToolResultBlock(content=[CodeBlock(text=text)], raw=content)]
    if content_type == "thoughts":
        return _thought_blocks(content)
    if content_type == "reasoning_recap":
        return _recap_blocks(content)

    remainder = {key: value for key, value in content.items() if key != "content_type"}
    if not any(value not in (None, "", [], {}) for value in remainder.values()):
        return []

    findings.append(
        finding(
            "unmodelled_content_type",
            f"{content_type} preserved verbatim",
        )
    )
    block = UnknownBlock(type=str(content_type), raw=remainder)
    if content_type == "multimodal_text" and isinstance(content.get("parts"), list):
        # Keep the complete mixed payload in JSON; its strings are the user's question.
        return [
            block,
            *(TextBlock(text=p) for p in content["parts"] if isinstance(p, str) and p),
        ]
    return [block]
