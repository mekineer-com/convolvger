import json
import shutil
import subprocess
from html import unescape
from importlib.resources import files
from pathlib import Path

import pytest
from markdown_it import MarkdownIt

from convolvger.core.results import ParseError
from convolvger.core.source import RawSource
from convolvger.providers.base import FetchUnsupportedError
from convolvger.providers.default import build_registry
from convolvger.renderers.markdown import render_markdown

URL = "https://elicit.com/agent/11111111-2222-3333-4444-555555555555?share_ref=66666666-7777-8888-9999-aaaaaaaaaaaa"


def snapshot(*turns: object, url: str = URL) -> RawSource:
    data = {"url": url, "title": "Research", "turns": turns}
    return RawSource(url=URL, content=json.dumps(data))


def test_elicit_requires_a_public_share_and_matching_capture(
    browser_helpers: Path,
) -> None:
    provider = build_registry().detect(URL)
    assert provider.name == "elicit"
    assert not provider.matches(URL.split("?")[0])
    assert not provider.matches(URL + "&other=1")
    with pytest.raises(FetchUnsupportedError, match="Firefox") as error:
        provider.fetch(URL)
    assert "--capture" not in str(error.value)
    with pytest.raises(ParseError, match="does not match"):
        provider.parse(
            snapshot({"question": "Q", "answer": "A"}, url=URL.replace("aaaa", "bbbb"))
        )
    for source in [
        snapshot(),
        snapshot({"question": "Q", "answer": " "}),
        RawSource(url=URL, content="<html>Loading</html>"),
    ]:
        with pytest.raises(ParseError):
            provider.parse(source)


def test_missing_sources_warn_only_for_the_affected_answer() -> None:
    source = snapshot(
        {"question": "First?", "answer": "One", "expected": 1, "sources": ["A"]},
        {"question": "Second?", "answer": "Two", "expected": 2, "sources": ["B"]},
    )
    result = build_registry().detect(URL).parse(source)
    assert result.warned and len(result.findings) == 1
    doc = render_markdown(result.conversation, findings=result.findings)
    assert "Answer 2: captured 1 of 2 cited sources" in doc
    assert (
        doc.index("First?")
        < doc.index("1. A")
        < doc.index("Second?")
        < doc.index("1. B")
    )


@pytest.mark.parametrize("short", [False, True])
def test_rendered_share_without_a_download(tmp_path: Path, short: bool) -> None:
    browser = shutil.which("chromium")
    if not browser:
        pytest.skip("Offline DOM test needs Chromium")
    capture = files("convolvger.providers.elicit").joinpath("capture.js").read_text()
    page = tmp_path / "share.html"
    page.write_text(
        """
    <main><div data-testid="agent-page">
    <div data-testid="chat-session-header"><span class="truncate">Rain</span></div>
    <div data-chat-history-scroll-container>
    <div data-user-message><div class="whitespace-pre-wrap">How much?</div>10:05</div>
    <table><tr><td>Incomplete preview</td></tr></table>
    <div class="agent-markdown-prose"><p><strong>Rain</strong><button data-citation-button>River 2025</button></p>
    <p>Use <del>old</del> <span class="katex"><math><semantics><msup><mi>x</mi><mn>2</mn></msup>
    <annotation encoding="application/x-tex">x^2</annotation></semantics></math>
    <span class="katex-html" aria-hidden="true">x2</span></span>.</p><hr>
    <span class="katex-display"><span class="katex"><math><semantics><mi>y</mi>
    <annotation encoding="application/x-tex">y</annotation></semantics></math></span></span>
    <table><tr><th>Site</th><th>Total</th></tr><tr><td>A|B</td><td>12</td></tr></table></div>
    <div class="agent-markdown-prose"><h2>Later</h2><p><strong>A</strong>\n<em>B</em> <a href="https://a.test/">map</a></p>
    <ul><li>gauge<ul><li>depth</li></ul></li></ul>
    <p>Steps</p>
    <ol><li>run<pre>x\n```\ny</pre></li><li>finish</li></ol></div>
    <div class="agent-markdown-prose"><p>Use<strong> 10<sup>6</sup> </strong>and <code>`x`</code>
    <a href="https://a.test/a)b">paper [A]</a><img alt="Chart"></p></div>
    <button><span>Methods</span><span>Gauge readings</span></button>
    <button onclick="panel.hidden=false">View """
        + ("3" if short else "2")
        + """ cited sources</button>
    <button aria-label="Download as markdown" onclick="throw Error('Unexpected download')"></button>
    </div>
    <div id="panel" hidden><button aria-label="Close artifact panel" onclick="panel.hidden=true"></button>
    <div row-index="1"><div role="gridcell" col-id="name"><div data-interrogatable="table_cell">
    <div class="line-clamp-2">Second paper</div></div></div></div>
    <div row-index="0"><div role="gridcell" col-id="name"><div data-interrogatable="table_cell">
    <div class="line-clamp-2">Local data</div><div>River</div><div><div><div>Climate · 2025</div></div></div>
    </div></div></div></div></div></main>
    <script>
    const panel = document.querySelector("#panel");
    // Background tabs can make a 150 ms wait last a second.
    const later = window.setTimeout;
    window.setTimeout = (fn, ms) => later(fn, Math.max(1000, ms));
    const historyEl = document.querySelector("[data-chat-history-scroll-container]");
    historyEl.innerHTML = historyEl.innerHTML.repeat(8);
    ("""
        + capture
        + """)(Date.now()+25000).then(r => {document.body.textContent=r.content;});
    </script>""",
        encoding="utf-8",
    )
    html = subprocess.check_output(
        [
            browser,
            "--headless",
            "--disable-background-networking",
            f"--user-data-dir={tmp_path}/profile",
            "--virtual-time-budget=30000",
            "--dump-dom",
            page.as_uri(),
        ],
        text=True,
        timeout=25,
    )
    data = json.loads(unescape(html.split("<body>")[1].split("</body>")[0]))
    result = build_registry().detect(URL).parse(snapshot(*data["turns"]))
    assert len(data["turns"]) == 8
    if short:
        assert len(result.findings) == 8
        assert data["turns"][1]["sources"] and not data["turns"][-1]["sources"]
    else:
        assert not result.findings and data["turns"][-1]["sources"]
    doc = render_markdown(result.conversation)
    assert data["title"] == "Rain"
    assert "How much?" in doc and "10:05" not in doc and "preview" not in doc
    assert "**Rain** (River 2025)" in doc
    assert "Use ~~old~~ $x^2$." in doc
    assert "\n---\n" in doc and "$$y$$" in doc
    assert "x2" not in doc
    assert "| --- | --- |\n| A\\|B | 12 |" in doc
    assert "### Methods\n\nGauge readings" in doc
    assert "1. Local data · River · Climate · 2025\n2. Second paper" in doc
    assert "## Later\n\n**A** *B* [map](<https://a.test/>)" in doc
    assert "Use **10^6** and `` `x` ``" in doc
    assert r"[paper \[A\]](<https://a.test/a)b>)" in doc and "Chart" in doc
    rendered = MarkdownIt().render(doc)
    assert "<li>gauge\n<ul>\n<li>depth</li>" in rendered
    assert "<li>\n<p>run</p>\n<pre><code>x\n```\ny\n</code></pre>\n</li>" in rendered
