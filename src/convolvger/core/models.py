from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"
    UNKNOWN = "unknown"


class TextBlock(BaseModel):
    """Plain prose or Markdown authored by a participant."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["text"] = "text"
    text: str


class CodeBlock(BaseModel):
    """Source code, a command, or a tool invocation payload."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["code"] = "code"
    text: str
    language: str | None = None


class ReasoningBlock(BaseModel):
    """A reasoning summary exposed by the provider's public snapshot.

    This is not hidden chain-of-thought. It holds only what the snapshot
    itself discloses, kept separate from assistant output so renderers
    never present the two as equivalent.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["reasoning"] = "reasoning"
    text: str
    label: str | None = None


class UnknownBlock(BaseModel):
    """A block whose type this version does not model.

    Unrecognised content is preserved verbatim in ``raw`` rather than
    dropped, so an archive never loses recoverable content to a provider
    format that changed after this release.
    """

    model_config = ConfigDict(extra="forbid")

    type: str
    text: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class ToolUseBlock(BaseModel):
    """A tool the assistant invoked, as the snapshot recorded it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["tool_use"] = "tool_use"
    name: str
    id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict)


class ToolResultBlock(BaseModel):
    """What a tool returned, as the snapshot carried it.

    ``content`` is empty when the snapshot carried no payload. That is
    not the same as a tool that returned nothing, and the distinction
    is not recoverable from the data, so it is recorded as a finding
    rather than decided here.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str | None = None
    name: str | None = None
    is_error: bool = False
    content: list["ContentBlock"] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


KnownBlock = Annotated[
    TextBlock | CodeBlock | ReasoningBlock | ToolUseBlock | ToolResultBlock,
    Field(discriminator="type"),
]

ContentBlock = Annotated[
    KnownBlock | UnknownBlock,
    Field(union_mode="left_to_right"),
]

ToolResultBlock.model_rebuild()


class Citation(BaseModel):
    """A source a message cites, as the provider served it.

    ``number`` is the one shown in the message's text, counted from 1 in
    the order the message first cites each source. ``ref`` is the
    provider's own name for the source -- an index, an id or a link -- so
    a citation can be traced back to the result it was read from, which
    the archive keeps whole in ``provider_metadata``. Only cited sources
    are listed: a search's other results stay in the metadata alone.
    """

    model_config = ConfigDict(extra="forbid")

    number: int
    url: str | None = None
    title: str | None = None
    ref: str | None = None


CONVERSATION_RECIPIENTS = (None, "all", "assistant")
"""Recipients inside the conversation, as opposed to an external tool."""


class Message(BaseModel):
    """A single turn in a conversation.

    ``provider_metadata`` holds source fields this version does not model
    canonically, so nothing recoverable is lost. Renderers must not read
    it; it exists for validation and lossless export only.
    """

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    role: MessageRole
    author: str | None = None
    timestamp: datetime | None = None
    content: list[ContentBlock] = Field(default_factory=list)
    visible: bool = True
    active: bool = True
    status: str | None = None
    recipient: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    provider_metadata: dict[str, Any] = Field(default_factory=dict)


class Conversation(BaseModel):
    """A whole conversation as one provider's snapshot described it.

    ``provider_metadata`` holds envelope fields this version does not
    model canonically -- a second identity for the underlying
    conversation, a flag saying whether the snapshot still matches it,
    the account that shared it. Renderers must not read it, so none of
    it reaches the Markdown export; it exists so the JSON archive
    remains a faithful record of the file it was made from.
    """

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    provider: str
    source_url: str
    title: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    messages: list[Message] = Field(default_factory=list)
    provider_metadata: dict[str, Any] = Field(default_factory=dict)
