"""Google Search AI Mode shares, not Gemini or ordinary search results."""

import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryFile

from convolvger.core.errors import ConvolvgerError
from convolvger.core.results import ParseResult
from convolvger.core.source import RawSource
from convolvger.core.text import decode_text, replace_unpaired_surrogates
from convolvger.providers import _http
from convolvger.providers.aimode import _parse
from convolvger.providers.base import FetchUnsupportedError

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
        if not RENDERER.is_file():
            raise FetchUnsupportedError(f"No AI Mode renderer configured. {FALLBACK}")

        # Spool browser output to disk so the snapshot limit also bounds RAM.
        with TemporaryFile() as dom:
            try:
                subprocess.run(
                    [RENDERER, url],
                    stdin=subprocess.DEVNULL,
                    stdout=dom,
                    timeout=60,
                    check=True,
                )
            except subprocess.TimeoutExpired as exc:
                raise ConvolvgerError(f"The browser timed out. {FALLBACK}") from exc
            except (OSError, subprocess.CalledProcessError) as exc:
                raise ConvolvgerError(
                    f"Could not load the AI Mode share. {FALLBACK}"
                ) from exc
            dom.seek(0)
            data = dom.read(_http.MAX_BYTES + 1)
        if len(data) > _http.MAX_BYTES:
            raise ConvolvgerError(f"Rendered page exceeds {_http.MAX_BYTES} bytes.")
        if not data.strip():
            raise ConvolvgerError(
                f"AI Mode renderer returned an empty page. {FALLBACK}"
            )
        return RawSource(
            url=url,
            content=decode_text(data),
            content_type="text/html",
            fetched_at=datetime.now(UTC),
        )

    def parse(self, source: RawSource) -> ParseResult:
        return replace_unpaired_surrogates(_parse.parse(source))
