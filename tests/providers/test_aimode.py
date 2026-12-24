import os
from pathlib import Path

import pytest
from markdown_it import MarkdownIt
from typer.testing import CliRunner

from convolvger.cli.main import app
from convolvger.core.archive import ArchiveEnvelope
from convolvger.core.errors import ConvolvgerError, ProviderNotFoundError
from convolvger.core.models import CodeBlock, TextBlock
from convolvger.core.results import ParseError
from convolvger.core.source import RawSource
from convolvger.providers.aimode import provider as aimode
from convolvger.providers.default import build_registry

URL = "https://share.google/aimode/Example123"
CAPTURE = "https://www.google.com/search?smstk=Example_1%3D&smstidx=0&udm=50"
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
        CAPTURE.replace("www.google.com", "www.google.com.example"),
        CAPTURE.replace("smstk=Example_1%3D", "smstk="),
        CAPTURE.replace("smstidx=0", "smstidx=-1"),
        CAPTURE.replace("udm=50", "udm=2"),
        CAPTURE + "&q=unrelated",
    ],
)
def test_only_ai_mode_shares_are_claimed(url: str) -> None:
    with pytest.raises(ProviderNotFoundError):
        build_registry().detect(url)
    with pytest.raises(ConvolvgerError, match="Not a Google AI Mode"):
        build_registry().get("aimode").fetch(url)


def test_redirected_share_preserves_table_cells_without_export_controls() -> None:
    html = """<div class="VndcI">Compare?</div><div data-xid="VpUvz">
      <p>Results</p><table><tbody>
        <tr><th>Tool</th><th>OS</th><th>Notes</th></tr>
        <tr><td><a href="https://example.org">One</a></td><td></td>
          <td><div>Free | paid</div>Local<br>only</td></tr>
        <tr><td>Two</td><td>Linux</td><td></td></tr>
      </tbody></table>
      <span id="table-export-desc-aim-table-0-0">Results</span>
      <button>Export to Sheets</button><span>More</span></div>"""
    chat = (
        build_registry()
        .detect(CAPTURE)
        .parse(RawSource(url=CAPTURE, content=html))
        .conversation
    )
    assert chat.source_url == CAPTURE
    assert chat.messages[1].content == [
        TextBlock(
            text="Results\n\n"
            "| Tool | OS | Notes |\n"
            "| --- | --- | --- |\n"
            "| One[1] |  | Free \\| paid Local only |\n"
            "| Two | Linux |  |\n\nMore"
        )
    ]
    assert chat.messages[1].citations[0].url == "https://example.org"


def test_answer_headings_and_lists_ignore_empty_layout_items() -> None:
    html = """<div class="VndcI"><div role="heading">Q</div></div>
        <div class="mZJni"><div role="heading" aria-level="4">Options</div>
        <ul><li></li><li><span>One</span></li><li><p>Two</p>
          <ol start="3"><li>Nested</li><li>More</li></ol></li>
          <li><span hidden>Placeholder</span></li></ul>
        <h3>Next</h3><p>Done.</p></div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    prompt, answer = result.conversation.messages
    assert prompt.content == [TextBlock(text="Q")]
    assert answer.content == [
        TextBlock(
            text="#### Options\n\n- One\n- Two\n  3. Nested\n  4. More\n\n### Next\n\nDone."
        )
    ]


def test_code_block_does_not_join_two_steps() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">
        <ol><li>Run<pre><code>one  \n\n\n  two</code></pre>Now look</li>
        <li>Review<ul><li><pre>three</pre></li><li>Save</li></ul></li>
        <li>Finish</li></ol></div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    (block,) = result.conversation.messages[1].content
    assert isinstance(block, TextBlock)
    rendered = MarkdownIt().render(block.text)
    assert rendered.count("<li>") == 5
    assert "<code>one  \n\n\n  two\n</code>" in rendered
    assert "Now look</li>\n<li>Review" in rendered
    assert "<li>Save</li>\n</ul>" in rendered
    assert "<li>Finish</li>" in rendered


def test_inline_code_and_bold_survive_markdown_rendering() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">Use<strong> the
        <code>&lt;div&gt;</code> tag </strong>or <code>__init__</code>.</div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    (block,) = result.conversation.messages[1].content
    assert isinstance(block, TextBlock)
    assert MarkdownIt().render(block.text) == (
        "<p>Use <strong>the <code>&lt;div&gt;</code> tag</strong> "
        "or <code>__init__</code>.</p>\n"
    )


def test_table_without_headers_keeps_first_row_as_data() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">
        <table><tr><td>One</td></tr><tr><td>Two</td><td>Three</td></tr></table>
        <table><tr><th>Next</th></tr><tr><td>Four</td></tr></table></div>"""
    answer = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    assert answer.conversation.messages[1].content == [
        TextBlock(
            text="|  |  |\n| --- | --- |\n| One |  |\n| Two | Three |\n\n"
            "| Next |\n| --- |\n| Four |"
        )
    ]


@pytest.mark.parametrize("command", ["export", "inspect"])
def test_url_alone_explains_how_to_import(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aimode, "RENDERER", tmp_path / "not-installed")
    result = CliRunner().invoke(app, [command, URL])
    assert result.exit_code == 1
    assert "browser" in result.stderr
    assert "rendered page" in result.stderr
    assert "--from-file rendered.html" in result.stderr
    assert not result.stdout


@pytest.mark.skipif(os.name != "posix", reason="uses a shell fixture")
def test_local_renderer_gets_only_valid_urls_and_is_skipped_for_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    renderer = tmp_path / "render"
    monkeypatch.setattr(aimode, "RENDERER", renderer)
    monkeypatch.chdir(tmp_path)
    renderer.write_text('#!/bin/sh\necho "$1" >> calls\ncat page.html\n')
    renderer.chmod(0o700)
    (tmp_path / "page.html").write_bytes(PAGE.read_bytes())
    args = ["export", URL, "-o", "-"]
    auto = CliRunner().invoke(app, args)
    assert auto.exit_code == 0, auto.stderr
    assert "Mice & **insects**" in auto.output
    saved = CliRunner().invoke(app, [*args, "--from-file", str(PAGE)])
    assert saved.exit_code == 0
    with pytest.raises(ConvolvgerError):
        aimode.AIModeProvider().fetch(URL + "/extra")
    assert (tmp_path / "calls").read_text().splitlines() == [URL]
    renderer.write_text("#!/bin/sh\ncat page.html\nexit 1\n")
    failed = CliRunner().invoke(app, args)
    assert failed.exit_code == 1
    assert "--from-file" in failed.stderr
    assert not failed.stdout


def test_rendered_share_exports_in_document_order() -> None:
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
        (
            "assistant",
            [TextBlock(text="Mice & **insects**.\n\nIt varies by species[1].")],
        ),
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


def test_answer_response_reassembles_only_the_matching_fragments() -> None:
    html = """
        <div class="VndcI">When?</div>
        <div data-xid="VpUvz"><div data-container-id="5"></div></div>
        <div data-sn-op="2" data-target-container-id="5"><p>At dawn.</p></div>
        <div data-sn-op="2" data-target-container-id="14">Sidebar</div>
        <div data-sn-op="2" data-target-container-id="5"><p>At dusk.</p></div>
        <div class="VndcI">When?</div>
        <div data-xid="VpUvz"><div data-container-id="8"></div></div>
        <div data-sn-op="2" data-target-container-id="8">At noon.</div>"""
    messages = (
        build_registry()
        .detect(URL)
        .parse(RawSource(url=URL, content=html))
        .conversation.messages
    )
    assert [message.content for message in messages] == [
        [TextBlock(text="When?")],
        [TextBlock(text="At dawn.\n\nAt dusk.")],
        [TextBlock(text="When?")],
        [TextBlock(text="At noon.")],
    ]
    for truncated in (
        "<div>" + html.split('data-target-container-id="14"')[0],
        html.split('data-container-id="8"></div>')[0],
        html.rsplit("<div ", 1)[0],
        html[:-6],
    ):
        with pytest.raises(ParseError, match="incomplete"):
            build_registry().detect(URL).parse(RawSource(url=URL, content=truncated))


def test_citation_groups_follow_the_claim_not_the_order_of_hidden_cards() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">
        <p>One.<span data-suuid="nCd0md|a-|"><a href="https://one.test"></a><button>+1</button></span></p>
        <p>Two.<span data-suuid="nCd0md|b-|"><button>Sources</button></span></p>
        <div style="display:none" data-crb-el="sfX1rc"><!--TgQPHd|||kB0Yic|[["b",["2"],null,0,"https://two.test","https://icon.test"]]--></div>
        <div style="display:none" data-crb-el="Hrp5ac"><!--TgQPHd|||kB0Yic|[["a",["Title",null,null,null,null,"https://one.test"],0]]--></div>
        <div style="display:none" data-crb-el="sfX1rc"><!--TgQPHd|||kB0Yic|[[&quot;a&quot;,[&quot;2&quot;],null,0,&quot;https://two.test&quot;]]--></div>
        <p>Three.<span data-suuid="nCd0md|c-|"><a href="https://three.test"></a></span></p>
        <div style="display:none" data-crb-el="sfX1rc"><!--TgQPHd|||kB0Yic|[["c",broken]]--></div>
        </div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    answer = result.conversation.messages[1]
    assert answer.content == [TextBlock(text="One.[1][2]\n\nTwo.[2]\n\nThree.[3]")]
    assert [c.url for c in answer.citations] == [
        "https://one.test",
        "https://two.test",
        "https://three.test",
    ]
    assert [f.message for f in result.findings] == ["AI Mode source card unreadable"]
    assert answer.citations[0].title == "Title"


def test_sidebar_cards_are_not_unreadable_references() -> None:
    html = PAGE.read_text() + '<div data-crb-el="kXllB"><a>Sidebar</a></div>'
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    assert not result.findings


def test_redirect_cards_keep_titles_without_publishing_redirects() -> None:
    html = """<div class="VndcI">Q</div><div class="mZJni">
        <p>One<span data-suuid="nCd0md|a-|"></span></p>
        <p>Two<span data-suuid="nCd0md|b-|"></span></p>
        <div hidden data-crb-el="Hrp5ac"><!--TgQPHd|||kB0Yic|[["a",["Paper",null,null,null,null,"/goto?url=example"],0]]--></div>
        <div hidden data-crb-el="sfX1rc"><!--TgQPHd|||kB0Yic|[["b",["1"],null,0,"/goto?url=example"]]--></div>
        </div>"""
    result = build_registry().detect(URL).parse(RawSource(url=URL, content=html))
    answer = result.conversation.messages[1]
    assert answer.content == [TextBlock(text="One[1]\n\nTwo[1]")]
    assert [(c.title, c.url) for c in answer.citations] == [("Paper", None)]
    assert [f.message for f in result.findings] == [
        "AI Mode source URL hidden by Google"
    ]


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
        ('<form id="captcha-form"></form>', "challenge.*--from-file"),
        ("Our systems have detected unusual traffic", "challenge.*--from-file"),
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
