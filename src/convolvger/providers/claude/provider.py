"""The Claude provider adapter."""

from convolvger.capture import helper
from convolvger.core.errors import ConvolvgerError
from convolvger.core.results import ParseError, ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates
from convolvger.providers.claude import _parse, _urls


class ClaudeProvider:
    """Archives Claude conversation share snapshots saved from a browser."""

    name = "claude"

    def matches(self, url: str) -> bool:
        return _urls.is_share_url(url)

    def fetch(self, url: str) -> RawSource:
        if not self.matches(url):
            raise ConvolvgerError(f"Not a {self.name} share URL.")
        return helper.snapshot(self.name, url, _urls.CAPTURE)

    def parse(self, source: RawSource) -> ParseResult:
        result = _parse.parse(source)
        expected = _urls.share_id(source.url)
        actual = result.conversation.id
        if expected and actual and expected.lower() != actual.lower():
            raise ParseError("The Claude snapshot does not match the share link.")
        return replace_unpaired_surrogates(result)
