"""Public Elicit research conversations captured from the rendered share."""

import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from convolvger.capture import helper
from convolvger.core import jsonload
from convolvger.core.errors import ConvolvgerError
from convolvger.core.findings import finding
from convolvger.core.models import (
    Citation,
    Conversation,
    Message,
    MessageRole,
    TextBlock,
)
from convolvger.core.results import ParseError, ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates

_ID = r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})"
SHARE = re.compile(rf"^https://elicit\.com/agent/{_ID}/?\?share_ref={_ID}$")


class _Turn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    methods: str = ""
    expected: int = Field(default=0, ge=0)
    sources: list[str] = Field(default_factory=list)


class _Snapshot(BaseModel):
    url: str
    title: str
    turns: list[_Turn] = Field(min_length=1)


class ElicitProvider:
    name = "elicit"

    def matches(self, url: str) -> bool:
        return SHARE.fullmatch(url) is not None

    def fetch(self, url: str) -> RawSource:
        if not self.matches(url):
            raise ConvolvgerError("Expected a public Elicit agent share link.")
        raw = helper.run(
            Path.home() / ".config/convolvger/elicit",
            url,
            "Elicit needs the Firefox helper. See 'Automatic capture in Firefox' in the README.",
        )
        return raw.model_copy(update={"content_type": "application/json"})

    def parse(self, source: RawSource) -> ParseResult:
        try:
            data = _Snapshot.model_validate(jsonload.loads(source.content), strict=True)
        except ValueError as exc:
            raise ParseError(
                "Expected an Elicit snapshot with complete question and answer pairs."
            ) from exc
        share = SHARE.fullmatch(source.url)
        captured = SHARE.fullmatch(data.url)
        if (
            not share
            or not captured
            or any(captured[i].lower() != share[i].lower() for i in (1, 2))
        ):
            raise ParseError("The Elicit snapshot does not match the share link.")
        chat = Conversation(
            provider=self.name, source_url=source.url, id=share[1], title=data.title
        )
        result = ParseResult(conversation=chat)
        for number, turn in enumerate(data.turns, 1):
            chat.messages.append(
                Message(role=MessageRole.USER, content=[TextBlock(text=turn.question)])
            )
            reply = Message(
                role=MessageRole.ASSISTANT, content=[TextBlock(text=turn.answer)]
            )
            if turn.methods:
                reply.content.append(TextBlock(text=f"### Methods\n\n{turn.methods}"))
            reply.citations = [
                Citation(number=i, title=s) for i, s in enumerate(turn.sources, 1)
            ]
            if turn.expected > len(reply.citations):
                result.findings.append(
                    finding(
                        "message_content_withheld",
                        f"Answer {number}: captured {len(reply.citations)} of {turn.expected} cited sources.",
                    )
                )
            chat.messages.append(reply)
        return replace_unpaired_surrogates(result)
