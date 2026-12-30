import os
from pathlib import Path

import pytest

from convolvger.core.errors import ConvolvgerError
from convolvger.providers.claude._urls import SNAPSHOT_API
from convolvger.providers.default import build_registry
from convolvger.providers.perplexity._urls import THREAD_API


@pytest.mark.skipif(os.name != "posix", reason="uses a shell fixture")
@pytest.mark.parametrize(
    ("provider", "page", "api"),
    [
        (
            "claude",
            "https://claude.ai/share/00000000-0000-0000-0000-000000000000",
            SNAPSHOT_API,
        ),
        ("perplexity", "https://www.perplexity.ai/search/example", THREAD_API),
        ("perplexity", "https://www.perplexity.ai/session/example", THREAD_API),
    ],
)
def test_browser_reads_the_same_snapshot_as_the_bookmarklet(
    provider: str,
    page: str,
    api: str,
    browser_helpers: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    helper = browser_helpers / provider
    fixture = Path(__file__).parents[1] / "fixtures" / provider / "share-minimal.json"
    monkeypatch.chdir(browser_helpers)
    helper.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> calls\ncat data.json\n')
    helper.chmod(0o700)
    (browser_helpers / "data.json").write_bytes(fixture.read_bytes())
    adapter = build_registry().get(provider)
    source = adapter.fetch(page.replace("www.", "") + "/?s=c#top")
    assert source.content_type == "application/json"
    assert adapter.parse(source).conversation.provider == provider
    identifier = page.rsplit("/", 1)[1]
    for bad in ("..", "%2Fother", "example/other", "a\\b"):
        with pytest.raises(ConvolvgerError):
            adapter.fetch(page.replace(identifier, bad))
    assert (browser_helpers / "calls").read_text().splitlines() == [
        page,
        api.format(share_id=identifier),
    ]
