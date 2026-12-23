"""Google Search AI Mode shares, not Gemini or ordinary search results."""

import re

from convolvger.core.errors import ConvolvgerError
from convolvger.core.results import ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates
from convolvger.providers.aimode import _parse
from convolvger.providers.base import FetchUnsupportedError

SHARE = re.compile(r"https://share\.google/aimode/[A-Za-z0-9_-]+/?")


class AIModeProvider:
    name = "aimode"

    def matches(self, url: str) -> bool:
        return SHARE.fullmatch(url) is not None

    def fetch(self, url: str) -> RawSource:
        if not self.matches(url):
            raise ConvolvgerError("Not a Google AI Mode share URL.")
        raise FetchUnsupportedError(
            "Google AI Mode requires saved HTML. Open the share in your browser, "
            "wait for all answers to appear, and save the rendered page as "
            "rendered.html (not View Source). Rerun the command with the "
            "original share URL and --from-file rendered.html."
        )

    def parse(self, source: RawSource) -> ParseResult:
        return replace_unpaired_surrogates(_parse.parse(source))
