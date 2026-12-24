from typing import Any

import pytest

from convolvger.core.findings import Finding
from convolvger.core.models import (
    CodeBlock,
    ReasoningBlock,
    TextBlock,
    UnknownBlock,
)
from convolvger.providers.chatgpt._content import to_blocks


def convert(content: dict[str, Any] | None) -> tuple[list[Any], list[Finding]]:
    findings: list[Finding] = []
    return to_blocks(content, findings, {}), findings


def test_voice_text_does_not_displace_an_unrendered_attachment() -> None:
    parts = [
        {"content_type": "audio_transcription", "text": "Listen."},
        {"asset_pointer": "file-2"},
    ]
    blocks, findings = convert({"content_type": "multimodal_text", "parts": parts})
    assert blocks[0] == TextBlock(text="Listen.")
    assert isinstance(blocks[1], UnknownBlock)
    assert [item.code for item in findings] == ["unmodelled_content_type"]


def test_text_becomes_a_text_block() -> None:
    blocks, findings = convert({"content_type": "text", "parts": ["Hello"]})

    assert blocks == [TextBlock(text="Hello")]
    assert findings == []


def test_multiple_parts_become_multiple_blocks() -> None:
    blocks, _ = convert({"content_type": "text", "parts": ["one", "two"]})

    assert [block.text for block in blocks] == ["one", "two"]


def test_empty_text_part_produces_no_block() -> None:
    blocks, findings = convert({"content_type": "text", "parts": [""]})

    assert blocks == []
    assert findings == []


def test_non_string_part_is_preserved_as_unknown() -> None:
    blocks, findings = convert(
        {"content_type": "text", "parts": [{"asset_pointer": "sediment://x"}]}
    )

    assert isinstance(blocks[0], UnknownBlock)
    assert blocks[0].raw == {"part": {"asset_pointer": "sediment://x"}}
    assert [item.code for item in findings] == ["unmodelled_content_type"]


def test_code_keeps_its_language() -> None:
    blocks, _ = convert(
        {"content_type": "code", "language": "python", "text": "print(1)"}
    )

    assert blocks == [CodeBlock(text="print(1)", language="python")]


def test_code_language_unknown_becomes_none() -> None:
    """ChatGPT writes the literal string 'unknown', which is not a language."""
    blocks, _ = convert(
        {"content_type": "code", "language": "unknown", "text": 'search("x")'}
    )

    assert blocks[0].language is None
    assert blocks[0].text == 'search("x")'


def test_thoughts_map_summary_to_label() -> None:
    blocks, _ = convert(
        {
            "content_type": "thoughts",
            "thoughts": [{"summary": "Considering options", "content": "Body text"}],
        }
    )

    assert blocks == [ReasoningBlock(text="Body text", label="Considering options")]


@pytest.mark.parametrize(
    "thought",
    [
        {"summary": "Searching", "content": "", "chunks": ["a"], "finished": True},
        {"summary": "S", "content": "Body", "chunks": ["a"], "finished": True},
        {"chunks": ["a"]},
    ],
)
def test_thought_with_extra_fields_is_preserved_verbatim(
    thought: dict[str, Any],
) -> None:
    blocks, findings = convert({"content_type": "thoughts", "thoughts": [thought]})

    assert isinstance(blocks[0], UnknownBlock)
    assert blocks[0].raw == thought
    assert [item.code for item in findings] == ["unmodelled_content_type"]


def test_empty_thought_produces_no_block() -> None:
    blocks, _ = convert(
        {
            "content_type": "thoughts",
            "thoughts": [
                {"summary": "", "content": "", "chunks": [], "finished": True}
            ],
        }
    )

    assert blocks == []


def test_reasoning_recap_is_labelled() -> None:
    blocks, _ = convert(
        {"content_type": "reasoning_recap", "content": "Worked for a few seconds"}
    )

    assert blocks == [ReasoningBlock(text="Worked for a few seconds", label="recap")]


def test_unknown_type_with_payload_warns_and_preserves() -> None:
    blocks, findings = convert(
        {"content_type": "multimodal_text", "parts": ["x"], "extra": 1}
    )

    assert isinstance(blocks[0], UnknownBlock)
    assert blocks[0].type == "multimodal_text"
    assert blocks[0].raw == {"parts": ["x"], "extra": 1}
    assert [item.code for item in findings] == ["unmodelled_content_type"]
    assert any("multimodal_text" in item.message for item in findings)


def test_empty_unknown_type_produces_no_block_and_no_finding() -> None:
    """model_editable_context with an empty context carries nothing to keep."""
    blocks, findings = convert(
        {"content_type": "model_editable_context", "model_set_context": ""}
    )

    assert blocks == []
    assert findings == []


def test_missing_content_produces_no_blocks() -> None:
    assert convert(None) == ([], [])


def test_thought_summary_becomes_text_when_body_is_empty() -> None:
    """A search-progress thought has its only content in 'summary'."""
    blocks, _ = convert(
        {
            "content_type": "thoughts",
            "thoughts": [
                {
                    "summary": "Searching 3 websites",
                    "content": "",
                    "chunks": [],
                    "finished": True,
                }
            ],
        }
    )

    assert blocks == [ReasoningBlock(text="Searching 3 websites", label=None)]


def test_finished_flag_alone_does_not_force_passthrough() -> None:
    """'finished' is bookkeeping; it must not turn a thought into UnknownBlock."""
    blocks, _ = convert(
        {
            "content_type": "thoughts",
            "thoughts": [{"summary": "S", "content": "Body", "finished": True}],
        }
    )

    assert isinstance(blocks[0], ReasoningBlock)
