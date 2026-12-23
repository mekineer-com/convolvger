"""A plain GET returns a Search shell. Render once, without an existing profile."""

import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from tempfile import TemporaryDirectory, TemporaryFile

from convolvger.core.errors import ConvolvgerError
from convolvger.core.source import RawSource
from convolvger.core.text import decode_text
from convolvger.providers import _http
from convolvger.providers.base import FetchUnsupportedError

FALLBACK = "Use --from-file rendered.html with the fully rendered conversation."
SHARE = re.compile(r"https://share\.google/aimode/[A-Za-z0-9_-]+/?")


def is_share_url(url: str) -> bool:
    return SHARE.fullmatch(url) is not None


def render(url: str) -> RawSource:
    if not is_share_url(url):
        raise ConvolvgerError("Not a Google AI Mode share URL.")
    browser = shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise FetchUnsupportedError(
            f"Google AI Mode needs Chromium on PATH. {FALLBACK}"
        )

    # Spool stdout so a large DOM cannot make subprocess buffer it all in RAM.
    with (
        TemporaryDirectory(
            prefix="convolvger-aimode-", ignore_cleanup_errors=True
        ) as profile,
        TemporaryFile() as dom,
    ):
        env = os.environ.copy()
        for key in ("CHROMIUM_FLAGS", "CHROMIUM_USER_FLAGS", "CHROME_USER_DATA_DIR"):
            env.pop(key, None)
        env.update(HOME=profile, XDG_CONFIG_HOME=profile, XDG_CACHE_HOME=profile)
        try:
            result = subprocess.run(
                [
                    browser,
                    "--headless",
                    f"--user-data-dir={profile}",
                    "--disable-background-networking",
                    "--disable-extensions",
                    "--no-first-run",
                    "--virtual-time-budget=15000",
                    "--dump-dom",
                    url,
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=dom,
                stderr=subprocess.DEVNULL,
                timeout=45,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConvolvgerError(
                f"Chromium timed out rendering Google AI Mode. {FALLBACK}"
            ) from exc
        if result.returncode:
            raise ConvolvgerError(
                f"Chromium failed (exit {result.returncode}). {FALLBACK}"
            )
        dom.seek(0)
        data = dom.read(_http.MAX_BYTES + 1)
    if len(data) > _http.MAX_BYTES:
        raise ConvolvgerError(
            f"Rendered page exceeds the limit of {_http.MAX_BYTES} bytes."
        )
    if not data.strip():
        raise ConvolvgerError(f"Chromium returned an empty page. {FALLBACK}")
    return RawSource(
        url=url,
        content=decode_text(data),
        content_type="text/html",
        fetched_at=datetime.now(UTC),
    )
