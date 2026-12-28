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
def test_elicit_firefox_helper(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("optional Firefox helper requires Node")
    helper = tmp_path / "examples/aimode-firefox.mjs"
    helper.parent.mkdir()
    shutil.copyfile(Path(__file__).parents[2] / "examples" / helper.name, helper)
    capture = tmp_path / "src/convolvger/providers/elicit/capture.js"
    capture.parent.mkdir(parents=True)
    capture.write_text("""
async () => {
  if (Date.now() < 25000) return null;
  if (Date.now() < 41000) return {error: "Loading"};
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
    now += 22000;
    if (now > timeout) throw Error("Navigation timed out");
    global.location = {href: process.env.REDIRECT || url};
  },
  evaluate(read) { return read(); },
};
const AsyncFunction = (async () => {}).constructor;
const run = new AsyncFunction("page", "sleep", process.argv.at(-1));
run(page, ms => now += ms).then(console.log);
"""
    )
    browser.chmod(0o700)

    def run(*args: str, redirect: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [node, helper, *args],
            env={"PATH": str(tmp_path), "HOME": str(tmp_path), "REDIRECT": redirect},
            capture_output=True,
            text=True,
            timeout=5,
        )

    for result in (run(SHARE), run(SHARE.replace("?", "/?"), redirect=SHARE.lower())):
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == '{"ready":true}'

    for other in (SHARE.replace(AGENT, REF), SHARE.replace(REF, AGENT)):
        result = run(SHARE, redirect=other)
        assert result.returncode != 0
        assert not result.stdout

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
