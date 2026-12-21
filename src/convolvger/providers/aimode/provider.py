"""Google Search AI Mode shares, not Gemini or ordinary search results."""

from convolvger.core.results import ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates
from convolvger.providers.aimode import _fetch, _parse


class AIModeProvider:
    name = "aimode"

    def matches(self, url: str) -> bool:
        return _fetch.is_share_url(url)

    def fetch(self, url: str) -> RawSource:
        return _fetch.render(url)

    def parse(self, source: RawSource) -> ParseResult:
        return replace_unpaired_surrogates(_parse.parse(source))
