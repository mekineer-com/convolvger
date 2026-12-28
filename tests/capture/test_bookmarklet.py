"""The bookmarklet: a link that must survive being pasted into a browser."""

import json
import re
import shutil
import subprocess
from unittest.mock import patch

import pytest

from convolvger.capture.bookmarklet import RULES, bookmarklet
from convolvger.capture.server import DEFAULT_PORT

AGENT = "https://elicit.com/agent/11111111-1111-4111-8111-111111111111"
SHARE = AGENT + "?share_ref=22222222-2222-4222-8222-222222222222"


def test_it_is_a_javascript_link() -> None:
    assert bookmarklet().startswith("javascript:")


def test_it_points_at_the_port_the_listener_waits_on() -> None:
    assert f"127.0.0.1:{DEFAULT_PORT}/" in bookmarklet()


def test_a_chosen_port_is_carried_instead() -> None:
    """A port collision means regenerating this, so it has to be settable."""
    link = bookmarklet(port=9999)

    assert "127.0.0.1:9999/" in link
    assert f"127.0.0.1:{DEFAULT_PORT}/" not in link


def test_it_is_one_line_and_free_of_percent_escapes() -> None:
    """A browser decodes a javascript: URL before running it."""
    link = bookmarklet()

    assert "\n" not in link
    assert "%" not in link


def test_it_declines_pages_that_are_not_share_pages() -> None:
    link = bookmarklet()

    assert '"h":["claude.ai"],"p":"^/share/([^/?#]+)"' in link
    assert '"h":["www.perplexity.ai"],"p":"^/(?:search|session)/([^/?#]+)"' in link
    assert "open a share page first" in link


def test_it_reads_each_snapshot_from_the_providers_own_endpoint() -> None:
    link = bookmarklet()
    assert "https://claude.ai/api/chat_snapshots/{share_id}" in link
    assert "https://www.perplexity.ai/rest/thread/{share_id}?" in link


def test_every_rule_carries_a_path_with_one_group_for_the_id() -> None:
    """The browser runs the pattern; Python checks it means one thing."""
    for rule in RULES:
        assert re.compile(rule.path).groups == 1
        assert rule.path.startswith("^/")
        assert "{share_id}" in rule.api
        assert rule.hosts


def test_it_says_what_to_do_when_nothing_is_listening() -> None:
    """The likeliest failure is clicking before starting the command."""
    assert "nothing is listening" in bookmarklet()


def _click(url: str, capture: str) -> list[str]:
    node = shutil.which("node")
    if not node:
        pytest.skip("Needs a JavaScript runtime")
    with patch("convolvger.capture.bookmarklet.ELICIT_CAPTURE") as script:
        script.read_text.return_value = capture
        link = bookmarklet(port=9999)

    browser = f"""
        const location = new URL({json.dumps(url)});
        const alert = console.log;
        const fetch = async (url, request) => {{
            console.log(url, request.method, request.body);
            return {{ok:true}};
        }};
        {link}
    """
    return subprocess.check_output([node, "-e", browser], text=True).splitlines()


@pytest.mark.parametrize("url", [SHARE, SHARE.replace("?", "/?")])
def test_elicit_posts_the_resolved_snapshot(url: str) -> None:
    snapshot = {
        "url": SHARE,
        "title": "Rain",
        "turns": [
            {
                "question": "What falls?",
                "answer": "Water drops.",
                "methods": "",
                "expected": 0,
                "sources": [],
            }
        ],
    }
    post, alert = _click(
        url,
        f"""async () => {{
            const snapshot = {json.dumps(snapshot)};
            return {{url:snapshot.url, content:JSON.stringify(snapshot)}};
        }}""",
    )
    target, method, body = post.split(" ", 2)
    assert (target, method) == ("http://127.0.0.1:9999/", "POST")
    assert json.loads(body) == {
        "url": SHARE,
        "content": json.dumps(snapshot, separators=(",", ":")),
    }
    assert "snapshot sent" in alert


@pytest.mark.parametrize(
    "url",
    [
        AGENT,
        AGENT + "?share_ref=bad",
        SHARE.replace(AGENT, "https://elicit.com/agent/bad"),
        SHARE.replace("elicit.com", "example.org"),
        SHARE + "&extra=1",
    ],
)
def test_only_public_elicit_shares_run_the_capture(url: str) -> None:
    (alert,) = _click(url, "() => {throw Error('unexpected capture')}")
    assert "open a share page first" in alert


def test_elicit_declines_and_errors_do_not_post() -> None:
    (alert,) = _click(SHARE, "async () => null")
    assert "open a share page first" in alert
    assert _click(SHARE, "async () => ({error:'Still loading.'})") == [
        "Convolvger: Still loading."
    ]
