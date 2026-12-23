import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from convolvger.cli.main import app
from convolvger.core.archive import ArchiveEnvelope
from convolvger.core.errors import ConvolvgerError, ProviderNotFoundError
from convolvger.core.models import CodeBlock, TextBlock
from convolvger.core.results import ParseError
from convolvger.core.source import RawSource
from convolvger.providers.default import build_registry

URL = "https://share.google/aimode/Example123"
PAGE = Path(__file__).parents[1] / "fixtures" / "aimode" / "share-minimal.html"


@pytest.mark.parametrize(
    "url",
    [
        URL.replace("https:", "http:"),
        URL.replace("share.google", "share.google.example"),
        URL.replace("share.google", "user@share.google"),
        URL.replace("share.google", "share.google:9000"),
        URL.replace("aimode", "other"),
        "https://share.google/aimode/",
        URL + "/extra",
        URL + "%2Fextra",
        URL + "?next=https://example.org",
        URL + "#fragment",
        "https://www.google.com/search?udm=50&q=owls",
    ],
)
def test_only_ai_mode_shares_are_claimed(url: str) -> None:
    with pytest.raises(ProviderNotFoundError):
        build_registry().detect(url)
    with pytest.raises(ConvolvgerError, match="Not a Google AI Mode"):
        build_registry().get("aimode").fetch(url)


def test_missing_browser_explains_how_to_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("shutil.which", lambda _: None)
    result = CliRunner().invoke(app, ["export", URL, "-o", "-"])
    assert result.exit_code == 1
    assert "Chromium" in result.stderr
    assert "--from-file" in result.stderr
    assert not result.stdout


def test_url_uses_disposable_chromium(monkeypatch: pytest.MonkeyPatch) -> None:
    profiles: list[Path] = []
    monkeypatch.setattr("shutil.which", lambda _: "/bin/chromium")
    monkeypatch.setenv("CHROMIUM_USER_FLAGS", "--no-sandbox")

    def render(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        assert args[0] == "/bin/chromium"
        assert args[-1] == URL
        assert "--headless" in args and "--dump-dom" in args
        assert "--no-sandbox" not in args
        assert "CHROMIUM_USER_FLAGS" not in kwargs["env"]
        assert 0 < kwargs["timeout"] <= 60
        profile = next(
            arg.split("=", 1)[1] for arg in args if arg.startswith("--user-data-dir=")
        )
        profiles.append(Path(profile))
        assert profiles[-1].is_dir()
        kwargs["stdout"].write(PAGE.read_bytes())
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", render)
    result = CliRunner().invoke(app, ["export", URL, "-f", "json", "-o", "-"])
    assert result.exit_code == 0, result.output
    archive = ArchiveEnvelope.model_validate_json(result.stdout)
    assert archive.retrieved_at is not None
    assert archive.conversation.source_url == URL
    assert len(archive.conversation.messages) == 4
    assert len(profiles) == 1 and not profiles[0].exists()


@pytest.mark.parametrize("reason", ["timed out", "empty", "failed", "CAPTCHA", "limit"])
def test_browser_failures(monkeypatch: pytest.MonkeyPatch, reason: str) -> None:
    monkeypatch.setattr("shutil.which", lambda _: "/bin/chromium")
    monkeypatch.setattr("convolvger.providers._http.MAX_BYTES", 128)

    def render(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if reason == "timed out":
            raise subprocess.TimeoutExpired(args, 30)
        if reason == "CAPTCHA":
            kwargs["stdout"].write(b'<form id="captcha-form"></form>')
        if reason == "limit":
            kwargs["stdout"].write(b"x" * 129)
        return subprocess.CompletedProcess(args, 1 if reason == "failed" else 0)

    monkeypatch.setattr(subprocess, "run", render)
    result = CliRunner().invoke(app, ["export", URL, "-o", "-"])
    assert result.exit_code == 1
    assert reason in result.stderr
    if reason != "limit":
        assert "--from-file" in result.stderr
    assert not result.stdout


def test_rendered_share_exports_in_document_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "subprocess.run", lambda *a, **kw: pytest.fail("browser launched")
    )
    args = ["export", URL, "--from-file", str(PAGE), "-o", "-"]
    result = CliRunner().invoke(app, [*args, "-f", "json"])
    assert result.exit_code == 0, result.output
    archive = ArchiveEnvelope.model_validate_json(result.stdout)
    assert archive.retrieved_at is None
    chat = archive.conversation
    assert chat.provider == "aimode"
    assert chat.source_url == URL
    assert chat.title == "What do owls eat?"
    assert [(msg.role, msg.content) for msg in chat.messages] == [
        ("user", [TextBlock(text="What do owls eat?")]),
        ("assistant", [TextBlock(text="Mice & insects.\n\nIt varies by species[1].")]),
        ("user", [TextBlock(text="When?")]),
        ("assistant", [TextBlock(text="At dusk.\nSometimes earlier.")]),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0
    assert "https://example.org/owls" in result.stdout
    assert result.stdout.count("## Assistant") == 2


def test_shared_thread_keeps_repeated_questions_but_not_search_ui() -> None:
    turn = """
        <div class="CKgc1d">
          <div class="ilZyRc R7mRQb">
            <h2 class="iMqumd">Dijiste: When?</h2>
            <span class="VndcI veK2kb"><span>When?</span></span>
            <div class="kwdzO">8:00 a.m.</div>
          </div>
          <h3 class="iMqumd">Respuesta del Modo IA para When?</h3>
          <div class="mZJni" data-xid="VpUvz">
            <div><mark><span class="iMqumd lrmywc">[Inicio]</span>{time}<span
              class="iMqumd lrmywc">[Fin]</span></mark>.</div>
            <div class="AHmQrc"><div>Watch the sky.</div></div>
            <div style="display: none;">Feedback <a href="https://example.org">Terms</a></div>
          </div>
        </div>"""
    html = f"""
        <div class="tonYlb"><div class="ilZyRc hzIy R7mRQb">
          <div aria-hidden="true">Placeholder</div>
        </div></div>
        <div class="tonYlb Uphzyf">
          {turn.format(time="At dawn")}
          {turn.format(time="At dusk")}
        </div>"""
    provider = build_registry().detect(URL)
    messages = provider.parse(RawSource(url=URL, content=html)).conversation.messages
    assert [message.content for message in messages] == [
        [TextBlock(text="When?")],
        [TextBlock(text="At dawn.\n\nWatch the sky.")],
        [TextBlock(text="When?")],
        [TextBlock(text="At dusk.\n\nWatch the sky.")],
    ]
    assert not any(message.citations for message in messages)


def test_code_links_and_omitted_image() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">
        <section>A</section><section>B</section><img alt="chart">
        <pre>x = <a href="https://example.org/">y</a></pre></div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    answer = result.conversation.messages[1]
    assert answer.content == [TextBlock(text="A\n\nB"), CodeBlock(text="x = y")]
    assert not answer.citations
    assert [f.code for f in result.findings] == ["unmodelled_content_type"]


def test_heading_prompt_and_preformatted_answer() -> None:
    html = """
        <h3 class="MheKwc">AI Mode response for "Example?"</h3>
        <div class="mZJni">
          <p>Try this:</p>
          <pre><code>if a &lt; b:\n    <span>print(a)</span></code></pre>
          <p>That's it.</p>
        </div>"""
    chat = (
        build_registry()
        .detect(URL)
        .parse(RawSource(url=URL, content=html))
        .conversation
    )
    assert chat.messages[0].content == [TextBlock(text="Example?")]
    assert chat.messages[1].content == [
        TextBlock(text="Try this:"),
        CodeBlock(text="if a < b:\n    print(a)"),
        TextBlock(text="That's it."),
    ]


@pytest.mark.parametrize(
    ("html", "reason"),
    [
        ('<form id="captcha-form"></form>', "challenge"),
        ("Our systems have detected unusual traffic", "challenge"),
        ("<title>Google Search</title><main>Preview</main>", "rendered"),
        ('<div class="VndcI">Only a question</div>', "incomplete"),
        ('<div class="mZJni">Orphan answer</div>', "incomplete"),
        (
            '<div class="VndcI">Q</div><div class="mZJni">A<div class="VndcI">Q2</div></div>',
            "incomplete",
        ),
        ('<div class="VndcI">Q</div><div class="mZJni">Partial', "incomplete"),
        (
            '<div class="VndcI">Q</div><div class="mZJni"><button>Share</button></div>',
            "incomplete",
        ),
    ],
)
def test_not_a_conversation(html: str, reason: str) -> None:
    provider = build_registry().detect(URL)
    with pytest.raises(ParseError, match=reason):
        provider.parse(RawSource(url=URL, content=html))
