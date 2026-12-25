"""The Claude provider adapter."""

from convolvger.capture import helper
from convolvger.core.errors import ConvolvgerError
from convolvger.core.results import ParseResult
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
        return replace_unpaired_surrogates(_parse.parse(source))
