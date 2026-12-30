"""Capturing from the CLI: the third way a conversation gets in."""

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from typer.testing import CliRunner

from convolvger.cli.main import app

runner = CliRunner()

with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
SHARE = "https://claude.ai/share/00000000-0000-0000-0000-000000000000"
SNAPSHOT = Path(__file__).parent.parent / "fixtures" / "claude" / "share-minimal.json"


def _post_when_ready(
    url: str = SHARE, snapshot: Path = SNAPSHOT, origin: str = "https://claude.ai"
) -> threading.Thread:
    """Play the bookmarklet: post the snapshot once the CLI is listening."""

    def run() -> None:
        body = json.dumps(
            {"url": url, "content": snapshot.read_text(encoding="utf-8")}
        ).encode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/",
            data=body,
            headers={"Content-Type": "application/json", "Origin": origin},
            method="POST",
        )
        for _ in range(60):
            try:
                urllib.request.urlopen(request, timeout=5).close()
                return
            except urllib.error.URLError:
                time.sleep(0.05)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def test_a_captured_snapshot_is_exported_without_a_url_argument(tmp_path: Path) -> None:
    """The URL arrives with the snapshot, from the page that was clicked."""
    written = tmp_path / "out.md"
    poster = _post_when_ready()

    result = runner.invoke(
        app,
        ["export", "--capture", "--port", str(PORT), "-f", "md", "-o", str(written)],
    )
    poster.join(timeout=5)

    assert result.exit_code == 2
    body = written.read_text(encoding="utf-8")
    assert "Provider: claude" in body
    assert "A minimal shared conversation" in body


def test_bad_port_is_a_usage_error_not_a_bind_failure() -> None:
    result = runner.invoke(app, ["inspect", "--capture", "--port", "70000"])
    assert result.exit_code == 2
    assert "65535" in result.output


def test_google_capture_uses_the_origin_after_the_redirect() -> None:
    url = "https://www.google.com/search?smstk=Example%3D&smstidx=1&udm=50"
    snapshot = SNAPSHOT.parent.parent / "aimode" / "share-minimal.html"
    poster = _post_when_ready(url, snapshot, "https://www.google.com")
    result = runner.invoke(app, ["export", "--capture", "--port", str(PORT), "-o", "-"])
    poster.join(timeout=5)
    assert result.exit_code == 0, result.output
    assert url in result.stdout
    assert "Mice & **insects**" in result.stdout
    assert "At dusk." in result.stdout


def test_a_captured_snapshot_can_be_inspected(tmp_path: Path) -> None:
    poster = _post_when_ready()

    result = runner.invoke(app, ["inspect", "--capture", "--port", str(PORT)])
    poster.join(timeout=5)

    assert result.exit_code == 2
    assert "Provider:  claude" in result.output


def test_a_page_no_provider_handles_cannot_end_the_capture(tmp_path: Path) -> None:
    """Any site's page passes the origin check for its own URL."""
    statuses: list[int] = []

    def post(url: str, origin: str, content: str) -> None:
        request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/",
            data=json.dumps({"url": url, "content": content}).encode(),
            headers={"Content-Type": "application/json", "Origin": origin},
            method="POST",
        )
        for _ in range(60):
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    statuses.append(response.status)
                return
            except urllib.error.HTTPError as error:
                statuses.append(error.code)
                return
            except urllib.error.URLError:
                time.sleep(0.05)

    def run() -> None:
        post("https://elsewhere.example/page", "https://elsewhere.example", "x")
        post(SHARE, "https://claude.ai", SNAPSHOT.read_text(encoding="utf-8"))

    poster = threading.Thread(target=run)
    poster.start()
    result = runner.invoke(app, ["inspect", "--capture", "--port", str(PORT)])
    poster.join(timeout=5)

    assert statuses == [400, 200]
    assert result.exit_code == 2
    assert "Provider:  claude" in result.output


def test_a_captured_perplexity_thread_is_exported(tmp_path: Path) -> None:
    """The second provider captured rather than fetched, through the same listener."""
    thread = (
        Path(__file__).parent.parent / "fixtures" / "perplexity" / "share-minimal.json"
    )
    url = "https://www.perplexity.ai/search/00000000-0000-4000-8000-000000000001"
    body = json.dumps(
        {"url": url, "content": thread.read_text(encoding="utf-8")}
    ).encode()

    def run() -> None:
        request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Origin": "https://www.perplexity.ai",
            },
            method="POST",
        )
        for _ in range(60):
            try:
                urllib.request.urlopen(request, timeout=5).close()
                return
            except urllib.error.URLError:
                time.sleep(0.05)

    poster = threading.Thread(target=run)
    poster.start()
    written = tmp_path / "out.md"
    result = runner.invoke(
        app,
        ["export", "--capture", "--port", str(PORT), "-f", "md", "-o", str(written)],
    )
    poster.join(timeout=5)

    assert result.exit_code == 0, result.output
    document = written.read_text(encoding="utf-8")
    assert "Provider: perplexity" in document
    assert "# Example Perplexity thread" in document
    assert "**Sources**" in document


def test_capturing_and_a_url_together_are_refused() -> None:
    result = runner.invoke(app, ["export", SHARE, "--capture"])

    assert result.exit_code == 1
    assert "takes no URL" in result.output


def test_capturing_and_a_saved_file_together_are_refused() -> None:
    result = runner.invoke(app, ["export", "--capture", "--from-file", str(SNAPSHOT)])

    assert result.exit_code == 1
    assert "two different sources" in result.output


def test_neither_a_url_nor_capture_is_refused_with_advice() -> None:
    result = runner.invoke(app, ["export"])

    assert result.exit_code == 1
    assert "--capture" in result.output


def test_waiting_says_what_to_do_when_there_is_no_bookmark_yet() -> None:
    """A first run would otherwise be three minutes of silence."""
    poster = _post_when_ready()

    result = runner.invoke(app, ["inspect", "--capture", "--port", str(PORT)])
    poster.join(timeout=5)

    assert "convolvger bookmarklet" in result.output
    assert "one-time setup" in result.output.lower()


def test_waiting_says_where_the_archive_will_land() -> None:
    """No URL was typed, so nothing else on screen hints at the filename."""
    poster = _post_when_ready()

    result = runner.invoke(app, ["inspect", "--capture", "--port", str(PORT)])
    poster.join(timeout=5)

    assert "title" in result.output.lower()
