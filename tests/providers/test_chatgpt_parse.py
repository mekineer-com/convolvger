import json
from pathlib import Path
from typing import Any

import pytest

from convolvger.core.models import MessageRole
from convolvger.core.results import ParseError
from convolvger.core.source import RawSource
from convolvger.providers.chatgpt._parse import parse
from convolvger.renderers.json import render_json
from convolvger.renderers.markdown import render_markdown

LOCAL = Path(__file__).parent.parent / "fixtures" / "local" / "chatgpt"
URL = "https://chatgpt.com/share/6aa3f5a2-00a4-83eb-8d18-3b2266aac2e6"


@pytest.mark.parametrize("body", ["{", '{"x":' * 65 + "0" + "}" * 65])
def test_bad_share_json_raises_parse_error(body: str) -> None:
    with pytest.raises(ParseError, match="ChatGPT share JSON"):
        parse(RawSource(url=URL, content=body))


def test_malformed_json_message_is_not_silently_skipped() -> None:
    body = '{"linear_conversation":[{"message":{"content":"bad"}}]}'
    with pytest.raises(ParseError, match="message"):
        parse(RawSource(url=URL, content=body))


def test_share_json_handles_nonstandard_numbers_like_embedded_data() -> None:
    body = '{"create_time":NaN,"linear_conversation":[{"message":{"end_turn":NaN}}]}'
    result = parse(RawSource(url=URL, content=body))
    assert result.conversation.created_at is None
    assert "end_turn" not in result.conversation.messages[0].provider_metadata
    assert [f.code for f in result.findings].count("non_standard_json_constant") == 1


def snapshot(payload: dict[str, Any]) -> RawSource:
    """Wrap a share payload in the minimal turbo-stream HTML envelope."""
    flat = [
        {"_1": 2},
        "loaderData",
        {"_3": 4},
        "routes/share.$shareId.($action)",
        {"_5": 6},
        "serverResponse",
        {"_7": 8},
        "data",
        payload,
    ]
    escaped = json.dumps(json.dumps(flat) + "\n")
    html = f"<html><script>streamController.enqueue({escaped})</script></html>"
    return RawSource(url=URL, content=html)


def node(**message: Any) -> dict[str, Any]:
    return {"id": message.get("id", "n"), "message": message}


def reference(text: str, marker: str, kind: str, **fields: Any) -> dict[str, Any]:
    start = text.index(marker)
    return {
        "type": kind,
        "matched_text": marker,
        "start_idx": start,
        "end_idx": start + len(marker),
        **fields,
    }


def test_widgets_show_their_alternatives_and_all_cited_pages() -> None:
    entity = '\ue200entity\ue202["company","Acme","tools"]\ue201'
    images = '\ue200image_group\ue202{"query":["tools"]}\ue201'
    link = "\ue200url\ue202`tools`\ue202https://example.org/tools\ue201"
    cite = "\ue200cite\ue202turn1view0\ue202turn3view0\ue201"
    hidden = "\ue200memcite\ue201"
    text = f"{entity} sells {link}. {cite}\n\n{images}\n\n{hidden}"
    content = {"content_type": "text", "parts": [text]}
    refs = [
        reference(text, entity, "entity", alt="Acme"),
        reference(text, link, "url", alt="[`tools`](https://example.org/tools)"),
        reference(
            text,
            cite,
            "grouped_webpages",
            alt="([Shop](https://example.org))",
            items=[
                {
                    "title": "Shop",
                    "url": "https://example.org",
                    "supporting_websites": [
                        {"title": "Catalog", "url": "https://example.org/catalog"},
                        {"url": "https://example.org"},
                    ],
                }
            ],
        ),
        reference(text, images, "image_group", alt="![Tools](https://example.org/img)"),
        reference(text, hidden, "hidden"),
    ]
    answer = node(
        author={"role": "assistant"},
        content=content,
        metadata={
            "content_references": refs,
            "is_visually_hidden_from_conversation": False,
            "model_slug": "synthetic-model",
        },
    )
    conversation = parse(snapshot({"linear_conversation": [answer]})).conversation

    document = render_markdown(conversation)
    assert "Acme sells [`tools`](https://example.org/tools). [1][2]" in document
    assert "1. [Shop](<https://example.org>)" in document
    assert "2. [Catalog](<https://example.org/catalog>)" in document
    assert "![Tools](https://example.org/img)" in document
    assert "\ue200" not in document
    archived = json.loads(render_json(conversation))["conversation"]["messages"][0]
    assert archived["provider_metadata"] == {
        "content": content,
        "content_references": refs,
        "metadata": {"model_slug": "synthetic-model"},
    }


def test_execution_output_is_literal_and_keeps_metadata() -> None:
    output = "total: 42\n    [[1]]\n```"
    content = {"content_type": "execution_output", "text": output, "extra": 17}
    tool = node(author={"role": "tool"}, content=content, weight=1)
    result = parse(snapshot({"linear_conversation": [tool]}))
    document = render_markdown(result.conversation)
    assert "**Tool result" in document and output in document
    assert "Unrendered content" not in document
    block = json.loads(render_json(result.conversation))["conversation"]["messages"][0][
        "content"
    ][0]
    assert block["raw"]["extra"] == 17


@pytest.mark.parametrize("kind", ["text", "multimodal_text"])
def test_transcript_keeps_its_place_and_the_recording_metadata(kind: str) -> None:
    voice = {"transcript": "Voice note.", "audio_id": "recording-3"}
    content = {"content_type": kind, "parts": ["First.", voice, "Last."]}
    question = node(author={"role": "user"}, content=content, weight=1)
    result = parse(snapshot({"linear_conversation": [question]}))
    document = render_markdown(result.conversation)
    assert (
        document.index("First.")
        < document.index("Voice note.")
        < document.index("Last.")
    )
    assert "recording-3" not in document
    assert "recording-3" in render_json(result.conversation)


def test_entity_without_annotations_uses_name_only_in_prose() -> None:
    entity = '\ue200entity\ue202["book","Moby Dick","1851"]\ue201'
    content = {"content_type": "text", "parts": [f"Read {entity}. Literal: `{entity}`"]}
    answer = node(author={"role": "assistant"}, content=content, weight=1)
    result = parse(snapshot({"linear_conversation": [answer]}))
    assert f"Read Moby Dick. Literal: `{entity}`" in render_markdown(
        result.conversation
    )
    assert result.conversation.messages[0].provider_metadata["content"] == content
    assert not result.warned


@pytest.mark.parametrize("payload", ["not JSON", '["book"]', '["book",null]'])
def test_bad_entity_is_left_in_place_with_a_finding(payload: str) -> None:
    marker = f"\ue200entity\ue202{payload}\ue201"
    answer = node(
        author={"role": "assistant"},
        content={"content_type": "text", "parts": [marker]},
        weight=1,
    )
    result = parse(snapshot({"linear_conversation": [answer]}))
    assert marker in render_markdown(result.conversation)
    assert any(f.code == "unmodelled_content_type" for f in result.findings)


def test_question_sent_with_a_picture_survives_in_markdown() -> None:
    image = {"content_type": "image_asset_pointer", "asset_pointer": "file-1"}
    content = {"content_type": "multimodal_text", "parts": [image, "What is here?"]}
    question = node(author={"role": "user"}, content=content)
    result = parse(snapshot({"linear_conversation": [question]}))
    assert "What is here?" in render_markdown(result.conversation)
    assert "file-1" in render_json(result.conversation)
    assert any(f.code == "unmodelled_content_type" for f in result.findings)


def test_missing_widget_annotations_are_reported_only_outside_code() -> None:
    marker = "\ue200filecite\ue202missing\ue201"
    for text, count in [(f"`{marker}`", 0), (f"{marker} {marker}", 1)]:
        answer = node(
            author={"role": "assistant"},
            content={"content_type": "text", "parts": [text]},
        )
        result = parse(snapshot({"linear_conversation": [answer]}))
        assert text in render_markdown(result.conversation)
        assert (
            sum(f.code == "unmodelled_content_type" for f in result.findings) == count
        )


def test_multipart_widgets_are_kept_and_reported_once_with_a_count() -> None:
    marker = "\ue200filecite\ue202missing\ue201"
    answers = [
        node(
            id=key,
            author={"role": "assistant"},
            content={"content_type": "text", "parts": ["See", marker]},
            weight=1,
        )
        for key in ("a", "b")
    ]
    result = parse(
        RawSource(url=URL, content=json.dumps({"linear_conversation": answers}))
    )
    assert render_markdown(result.conversation).count(marker) == 2
    assert [(f.code, f.occurrences) for f in result.findings] == [
        ("unmodelled_content_type", 2)
    ]


def test_inline_url_without_reference_and_payloadless_marker() -> None:
    link = "\ue200url\ue202Acme [UK]\ue202https://example.org\ue201"
    text = f"Before.\ue200memcite\ue201\n\nKeep this. See {link} and literal `{link}`."
    message = node(
        author={"role": "assistant"}, content={"content_type": "text", "parts": [text]}
    )
    result = parse(snapshot({"linear_conversation": [message]}))
    doc = render_markdown(result.conversation)
    assert r"Keep this. See [Acme \[UK\]](<https://example.org>)" in doc
    assert f"`{link}`" in doc
    assert result.warned


def test_genui_citation_uses_matching_webpage_references() -> None:
    marker = '\ue200genui\ue202{"citation":{"ref":"turn1view0"}}\ue201'
    ref = reference(
        marker, marker, "grouped_webpages", items=[{"url": "https://example.org"}]
    )
    message = node(
        author={"role": "assistant"},
        content={"content_type": "text", "parts": [marker]},
        metadata={"content_references": [ref]},
    )
    result = parse(snapshot({"linear_conversation": [message]}))
    assert result.conversation.messages[0].citations[0].url == "https://example.org"
    assert marker not in render_markdown(result.conversation)


def test_missing_citation_target_is_reported_and_kept() -> None:
    marker = "\ue200cite\ue202turn1view0\ue201"
    ref = reference(marker, marker, "grouped_webpages", items=[])
    answer = node(
        author={"role": "assistant"},
        content={"content_type": "text", "parts": [marker]},
        metadata={"content_references": [ref]},
    )
    result = parse(snapshot({"linear_conversation": [answer]}))
    assert marker in render_markdown(result.conversation)
    assert any(f.code == "unmodelled_content_type" for f in result.findings)


def test_only_the_referenced_widget_in_assistant_prose_changes() -> None:
    marker = '\ue200entity\ue202["company","Acme","tools"]\ue201'
    literal = f"`{marker}`\n\n~~~\n{marker}\n~~~"
    text = f"{marker} or {marker}\n\n{literal}"
    refs = [
        reference(text, marker, "entity", alt="Acme"),
        reference(text, "or", "followup_a", alt="not a widget"),
        reference(text, marker, "entity", alt="wrong offset", start_idx=2),
    ]
    for start in (text.index("`") + 1, text.index("~~~") + 4):
        refs.append({**refs[0], "start_idx": start, "end_idx": start + len(marker)})
    messages = [
        node(
            author={"role": role},
            content={"content_type": "text", "parts": [text]},
            metadata={"content_references": refs},
        )
        for role in ("user", "assistant")
    ]
    conversation = parse(snapshot({"linear_conversation": messages})).conversation
    document = render_markdown(conversation)
    assert text in document
    assert f"Acme or {marker}\n\n{literal}" in document


def test_walks_nodes_into_messages() -> None:
    source = snapshot(
        {
            "title": "T",
            "linear_conversation": [
                {"id": "root", "children": ["a"]},
                node(
                    id="a",
                    author={"role": "user"},
                    content={"content_type": "text", "parts": ["hi"]},
                ),
            ],
        }
    )

    conversation = parse(source).conversation

    assert conversation.title == "T"
    assert conversation.provider == "chatgpt"
    assert conversation.source_url == URL
    assert len(conversation.messages) == 1


def test_root_node_without_message_is_skipped() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                {"id": "root", "children": []},
                node(
                    id="a",
                    author={"role": "user"},
                    content={"content_type": "text", "parts": ["hi"]},
                ),
            ]
        }
    )

    assert [m.id for m in parse(source).conversation.messages] == ["a"]


def test_create_time_becomes_timezone_aware_timestamp() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    create_time=1789025128.637383,
                    content={"content_type": "text", "parts": ["hi"]},
                )
            ]
        }
    )

    timestamp = parse(source).conversation.messages[0].timestamp

    assert timestamp is not None
    assert timestamp.tzinfo is not None
    assert timestamp.year == 2026


def test_hidden_metadata_sets_visible_false() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    content={"content_type": "text", "parts": ["x"]},
                    metadata={"is_visually_hidden_from_conversation": True},
                )
            ]
        }
    )

    assert parse(source).conversation.messages[0].visible is False


@pytest.mark.parametrize(
    ("weight", "expected"),
    [(1, True), (1.0, True), (0, False), (0.0, False)],
)
def test_weight_maps_to_active(weight: float, expected: bool) -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    weight=weight,
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )

    assert parse(source).conversation.messages[0].active is expected


def test_unexpected_weight_warns_and_stays_active() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    weight=0.5,
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )
    result = parse(source)

    assert result.conversation.messages[0].active is True
    assert any(item.code == "unexpected_message_weight" for item in result.findings)


def test_absent_weight_is_noted_not_warned() -> None:
    """An omitted key is not an unexpected value."""
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )
    result = parse(source)

    codes = {item.code for item in result.findings}
    assert "message_weight_absent" in codes
    assert "unexpected_message_weight" not in codes
    assert result.conversation.messages[0].active is True
    assert result.warned is False


def test_explicit_null_weight_still_warns() -> None:
    """A field sent with no value is a value we did not expect."""
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    weight=None,
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )
    result = parse(source)

    assert any(item.code == "unexpected_message_weight" for item in result.findings)


def test_unrecognised_role_becomes_unknown_with_a_finding() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "oracle"},
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )
    result = parse(source)

    assert result.conversation.messages[0].role is MessageRole.UNKNOWN
    assert any(item.code == "unrecognised_role" for item in result.findings)
    assert any("oracle" in item.message for item in result.findings)


def test_author_name_and_recipient_are_carried() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "tool", "name": "web.run"},
                    recipient="all",
                    status="finished_successfully",
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )
    message = parse(source).conversation.messages[0]

    assert message.author == "web.run"
    assert message.recipient == "all"
    assert message.status == "finished_successfully"


def test_channel_and_end_turn_go_to_provider_metadata() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "assistant"},
                    channel="final",
                    end_turn=True,
                    content={"content_type": "text", "parts": ["x"]},
                )
            ]
        }
    )

    assert parse(source).conversation.messages[0].provider_metadata == {
        "channel": "final",
        "end_turn": True,
    }


def test_empty_request_to_a_tool_warns_of_withheld_content() -> None:
    request = node(
        author={"role": "assistant"},
        recipient="web.run",
        content={"content_type": "text", "parts": [""]},
    )
    result = parse(snapshot({"linear_conversation": [request]}))
    assert "message_content_withheld" in {item.code for item in result.findings}


def test_hidden_execution_output_uses_the_tool_author() -> None:
    output = node(
        author={"role": "tool", "name": "python"},
        recipient="all",
        content={"content_type": "execution_output", "text": "4"},
    )
    result = parse(snapshot({"linear_conversation": [output]}))
    assert "[Hidden tool: `python`]" in render_markdown(
        result.conversation, hide_tools=True
    )


def test_empty_content_is_recorded_not_silently_dropped() -> None:
    source = snapshot(
        {
            "linear_conversation": [
                node(
                    id="a",
                    author={"role": "user"},
                    content={"content_type": "text", "parts": [""]},
                )
            ]
        }
    )
    result = parse(source)

    assert result.conversation.messages[0].content == []
    recorded = [
        item for item in result.findings if item.code == "message_has_no_content"
    ]

    assert [item.message_id for item in recorded] == ["a"]


def test_preview_without_conversation_data_raises_parse_error() -> None:
    with pytest.raises(ParseError, match="no conversation data"):
        parse(RawSource(url=URL, content="<html><title>Preview</title></html>"))


def test_missing_payload_raises_parse_error() -> None:
    flat = [{"_1": 2}, "loaderData", {}]
    escaped = json.dumps(json.dumps(flat) + "\n")
    html = f"<html><script>streamController.enqueue({escaped})</script></html>"

    with pytest.raises(ParseError, match="no shared conversation"):
        parse(RawSource(url=URL, content=html))


def test_missing_linear_conversation_raises() -> None:
    with pytest.raises(ParseError, match="linear_conversation"):
        parse(snapshot({"title": "T"}))


def test_no_messages_raises_parse_error() -> None:
    with pytest.raises(ParseError, match="no messages"):
        parse(snapshot({"linear_conversation": [{"id": "root", "children": []}]}))


@pytest.mark.skipif(
    not (LOCAL / "minimal-2026-09-11.html").exists(),
    reason="local capture not present (see tests/fixtures/local/)",
)
def test_real_capture_parses_completely() -> None:
    html = (LOCAL / "minimal-2026-09-11.html").read_text(encoding="utf-8")
    result = parse(RawSource(url=URL, content=html))
    conversation = result.conversation

    assert len(conversation.messages) == 31
    assert sum(m.visible for m in conversation.messages) == 20
    assert sum(m.active for m in conversation.messages) == 27
    assert {m.role for m in conversation.messages} == {
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.SYSTEM,
        MessageRole.TOOL,
    }


@pytest.mark.skipif(
    not (LOCAL / "minimal-2026-09-12.html").exists(),
    reason="local capture not present (see tests/fixtures/local/)",
)
def test_later_capture_shows_the_provider_withholding_tool_calls() -> None:
    """The same share URL, fetched a day later, served less.

    Four assistant messages addressed to a tool came back with their
    content_type relabelled from 'code' to 'text' and their payload
    emptied. Every other field -- id, role, recipient, status, weight
    and the metadata keys -- is unchanged, so a differ comparing
    anything but content would call the two snapshots identical.

    A failure here does not necessarily mean the parser broke. It may
    mean the provider changed what it serves a third time.
    """
    html = (LOCAL / "minimal-2026-09-12.html").read_text(encoding="utf-8")
    conversation = parse(RawSource(url=URL, content=html)).conversation

    assert len(conversation.messages) == 31
    assert sum(len(m.content) for m in conversation.messages) == 15

    withheld = [
        message
        for message in conversation.messages
        if not message.content
        and message.role is MessageRole.ASSISTANT
        and message.recipient in {"web", "web.run"}
    ]

    assert len(withheld) == 4
    assert all(m.status == "finished_successfully" for m in withheld)


@pytest.mark.skipif(
    not (LOCAL / "minimal-2026-09-11.html").exists()
    or not (LOCAL / "minimal-2026-09-12.html").exists(),
    reason="local captures not present (see tests/fixtures/local/)",
)
def test_a_tool_recipient_marks_content_the_provider_withheld() -> None:
    """Empty is not one thing, and 'recipient' tells the kinds apart.

    Among empty messages the recipient is 'all', 'assistant', or a tool
    name. Only a tool name means the provider served a message whose
    content it declined to include: those four are empty in the later
    capture and populated in the earlier one, with every other field
    identical. The claim is narrow on purpose -- it rests on one
    conversation from one provider, so it says what a tool recipient
    implies, not that the other values form a tidy partition.
    """
    counts = {}
    for name in ("minimal-2026-09-11.html", "minimal-2026-09-12.html"):
        html = (LOCAL / name).read_text(encoding="utf-8")
        messages = parse(RawSource(url=URL, content=html)).conversation.messages
        empty = [m for m in messages if not m.content]
        counts[name] = sum(
            1
            for m in empty
            if m.role is MessageRole.ASSISTANT
            and m.recipient not in {"all", "assistant"}
        )

    assert counts["minimal-2026-09-11.html"] == 0
    assert counts["minimal-2026-09-12.html"] == 4
