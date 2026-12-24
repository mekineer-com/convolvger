"""The Claude provider adapter."""

from convolvger.core.results import ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates
from convolvger.providers.base import FetchUnsupportedError
from convolvger.providers.claude import _parse, _urls


class ClaudeProvider:
    """Archives Claude conversation share snapshots saved from a browser."""

    name = "claude"

    def matches(self, url: str) -> bool:
        return _urls.is_share_url(url)

    def fetch(self, url: str) -> RawSource:
        raise FetchUnsupportedError(
            "Open the Claude share in your browser. Run 'convolvger export --capture' "
            "and click the bookmarklet, or supply the share URL and a saved "
            "snapshot with --from-file."
        )

    def parse(self, source: RawSource) -> ParseResult:
        return replace_unpaired_surrogates(_parse.parse(source))
