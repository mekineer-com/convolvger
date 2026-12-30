"""Optional local browser helpers. Saved files and bookmarklets don't need them."""

import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryFile
from urllib.parse import urlsplit

from convolvger.capture.rules import CaptureRule
from convolvger.core.errors import ConvolvgerError
from convolvger.core.source import RawSource
from convolvger.core.text import decode_text
from convolvger.providers import _http
from convolvger.providers.base import FetchUnsupportedError


def snapshot(provider: str, url: str, rule: CaptureRule) -> RawSource:
    fallback = (
        "Open the share in your browser and use 'convolvger export --capture' "
        "with the bookmarklet, or pass the saved snapshot with --from-file."
    )
    path = urlsplit(url).path.rstrip("/")
    match = re.fullmatch(rule.path, path)
    if not match or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", match[1]):
        raise ConvolvgerError(f"Unsupported share ID. {fallback}")
    # Use only the bookmarklet's origin and ID, not tracking parameters or fragments.
    api = rule.api.format(share_id=match[1])
    page = urlsplit(api)._replace(path=path, query="").geturl()
    return run(provider, page, fallback, api)


def run(provider: str, url: str, fallback: str, api: str | None = None) -> RawSource:
    helper = Path.home() / ".config/convolvger" / provider
    if not helper.is_file():
        raise FetchUnsupportedError(f"No {helper.name} helper configured. {fallback}")
    # Spool browser output to disk so the snapshot limit also bounds RAM.
    with TemporaryFile() as output:
        try:
            subprocess.run(
                [helper, url, api] if api else [helper, url],
                stdin=subprocess.DEVNULL,
                stdout=output,
                timeout=60,
                check=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConvolvgerError(f"The browser timed out. {fallback}") from exc
        except OSError as exc:
            raise ConvolvgerError(f"Could not start {helper}: {exc.strerror}") from exc
        except subprocess.CalledProcessError as exc:
            raise ConvolvgerError(f"Could not load the share. {fallback}") from exc
        output.seek(0)
        data = output.read(_http.MAX_BYTES + 1)
    if len(data) > _http.MAX_BYTES:
        raise ConvolvgerError(f"Browser snapshot exceeds {_http.MAX_BYTES} bytes.")
    if not data.strip():
        raise ConvolvgerError(f"The browser returned an empty share. {fallback}")
    return RawSource(
        url=url,
        content=decode_text(data),
        content_type="text/html" if provider == "aimode" else "application/json",
        fetched_at=datetime.now(UTC),
    )
