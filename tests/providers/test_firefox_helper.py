"""Run the Firefox helper's generated script without Firefox or a network."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

AGENT = "aBcD1234-5678-90ab-cdef-123456789abc"
REF = "01234567-89ab-cdef-0123-456789abcdef"
SHARE = f"https://elicit.com/agent/{AGENT}?share_ref={REF}"


@pytest.mark.skipif(os.name != "posix", reason="uses a fake executable")
def test_firefox_helper(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("optional Firefox helper requires Node")
    helper = tmp_path / "examples/aimode-firefox.mjs"
    helper.parent.mkdir()
    shutil.copyfile(Path(__file__).parents[2] / "examples" / helper.name, helper)
    capture = tmp_path / "src/convolvger/providers/elicit/capture.js"
    capture.parent.mkdir(parents=True)
    capture.write_text("""
async deadline => {
  if (Date.now() < 25000) return null;
  if (Date.now() < 41000) return {error: "Loading"};
  if (!(deadline > Date.now() && deadline < 45000)) throw Error("Bad source deadline");
  if (globalThis.captured) throw Error("Citation panels opened twice");
  globalThis.captured = true;
  return {url: location.href, content: '{"ready":true}'};
}
""")
    browser = tmp_path / "browse-firefox"
    browser.write_text(
        f"#!{node}\n"
        + """
let now = 0;
Date.now = () => now;
const page = {
  goto(url, {timeout}) {
    now += timeout > 20000 ? 22000 : 1;
    if (now > timeout) throw Error("Navigation timed out");
    global.location = new URL(process.env.REDIRECT || url);
  },
  evaluate(read, arg) { return read(arg); },
  waitForFunction(read, arg) { if (!read(arg)) throw Error("Wrong site"); },
  tabId: 1,
  async close() { console.error("tab closed"); },
};
global.fetch = async () => new Response(process.env.BODY, {status: Number(process.env.STATUS)});
const AsyncFunction = (async () => {}).constructor;
const run = new AsyncFunction("page", "sleep", process.argv.at(-1));
run(page, ms => now += ms).then(console.log);
"""
    )
    browser.chmod(0o700)

    def run(
        *args: str, redirect: str = "", status: int = 200, body: str = "{}"
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [node, helper, *args],
            env={
                "PATH": str(tmp_path),
                "HOME": str(tmp_path),
                "REDIRECT": redirect,
                "STATUS": str(status),
                "BODY": body,
            },
            capture_output=True,
            text=True,
            timeout=5,
        )

    for result in (run(SHARE), run(SHARE.replace("?", "/?"), redirect=SHARE.lower())):
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == '{"ready":true}'
        assert "tab closed" in result.stderr

    for other in (SHARE.replace(AGENT, REF), SHARE.replace(REF, AGENT)):
        result = run(SHARE, redirect=other)
        assert result.returncode != 0
        assert not result.stdout
        assert "tab closed" in result.stderr

    claude = ("https://claude.ai/share/x", "https://claude.ai/api/x")
    assert run(*claude).stdout.strip() == "{}"
    for result in (run(*claude, status=403), run(*claude, body="<html>")):
        assert result.returncode != 0 and not result.stdout
        assert "tab closed" in result.stderr

    capture.write_text('() => ({error: "Close the open panel"})')
    assert "Close the open panel" in run(SHARE).stderr

    for args in (
        (SHARE + "&extra=1",),
        (SHARE + "&share_ref=" + REF,),
        (SHARE + "#fragment",),
        (SHARE.replace(AGENT, AGENT.replace("-", "")),),
        (SHARE.replace(REF, "g" + REF[1:]),),
        (SHARE, "https://elicit.com/api"),
        (SHARE, ""),
    ):
        assert "Expected a supported share URL" in run(*args).stderr
