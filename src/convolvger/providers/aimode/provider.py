"""Google Search AI Mode shares, not Gemini or ordinary search results."""

import re
from pathlib import Path

from convolvger.capture import helper
from convolvger.core.errors import ConvolvgerError
from convolvger.core.results import ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import replace_unpaired_surrogates
from convolvger.providers.aimode import _parse

SHARE = re.compile(
    r"https://share\.google/aimode/[A-Za-z0-9_-]+/?"
    r"|https://www\.google\.com/search\?smstk=(?:[A-Za-z0-9_-]|%2[BF])+(?:%3D){0,2}"
    r"&smstidx=[0-9]+&udm=50"
)
RENDERER = Path.home() / ".config/convolvger/aimode"
FALLBACK = (
    "Use 'convolvger export --capture' with the bookmarklet, or save the rendered page "
    "in your browser and retry with --from-file rendered.html."
)


class AIModeProvider:
    name = "aimode"

    def matches(self, url: str) -> bool:
        return SHARE.fullmatch(url) is not None

    def fetch(self, url: str) -> RawSource:
        if not self.matches(url):
            raise ConvolvgerError("Not a Google AI Mode share URL.")
        return helper.run(RENDERER, url, FALLBACK)

    def parse(self, source: RawSource) -> ParseResult:
        return replace_unpaired_surrogates(_parse.parse(source))
