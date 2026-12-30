"""Exercise the optional Linux launcher without opening a browser or display."""

import os
import shutil
import signal
import subprocess
import sys
from functools import partial
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux launcher")
LAUNCHER = Path(__file__).parents[2] / "examples/firefox-xvfb.sh"


def test_firefox_routes_and_cleanup(tmp_path: Path) -> None:
    def tool(name: str, body: str, interpreter: str = "/bin/sh") -> None:
        path = tmp_path / name
        path.write_text(f"#!{interpreter}\n{body}\n")
        path.chmod(0o700)

    command = ["/bin/sh", str(LAUNCHER), str(tmp_path), "exec"]

    def capture(**env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command,
            cwd=tmp_path,
            env={"PATH": str(tmp_path), **env},
            capture_output=True,
            text=True,
            timeout=10,
        )

    tool(
        "browse-firefox",
        """
if [ "$1" = status ]; then
    if [ -S "$BROWSE_FIREFOX_SOCKET" ] || [ "$OPEN" = yes ]; then
        echo '{"connected":true}'
    fi
elif [ -S "$BROWSE_FIREFOX_SOCKET" ]; then
    echo $$ > capture-pid
    echo "$BROWSE_FIREFOX_SOCKET"
    if [ "$STALL" = yes ]; then exec sleep 30; fi
    exit 1
else
    echo "${BROWSE_FIREFOX_NO_LAUNCH:-visible}"
fi
""",
    )
    assert capture().stdout.strip() == "visible"
    for name in [
        "grep",
        "flock",
        "timeout",
        "date",
        "seq",
        "sleep",
        "mktemp",
        "rm",
    ]:
        exe = shutil.which(name)
        assert exe
        (tmp_path / name).symlink_to(exe)
    tool("Xvfb", "echo $$ > display-pid; echo 37 >&3; exec sleep 30")
    tool("xauth", "read -r line")
    tool("mcookie", "echo test")
    tool("xdotool", "exit 1")
    tool(
        "firefox",
        """
import os, signal, socket
assert os.environ["DISPLAY"] == ":37"
if "STALL" not in os.environ:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open("pid", "w") as f:
    print(os.getpid(), file=f)
s = socket.socket(socket.AF_UNIX)
s.bind(os.environ["BROWSE_FIREFOX_SOCKET"])
signal.pause()
""",
        sys.executable,
    )

    assert capture(OPEN="yes").stdout.strip() == "1"
    assert not (tmp_path / "pid").exists()

    def assert_cleaned(socket_path: str) -> None:
        assert not Path(socket_path.strip()).parent.exists()
        for name in ("pid", "display-pid", "capture-pid"):
            with pytest.raises(ProcessLookupError):
                os.kill(int((tmp_path / name).read_text()), 0)

    # A terminal signals the whole group; the helper's own timeout only the launcher.
    for send, interrupt in (
        (os.killpg, signal.SIGINT),
        (os.killpg, signal.SIGHUP),
        (os.kill, signal.SIGTERM),
    ):
        with subprocess.Popen(
            command,
            cwd=tmp_path,
            env={"PATH": str(tmp_path), "STALL": "yes"},
            start_new_session=True,
            preexec_fn=partial(signal.signal, interrupt, signal.SIG_DFL),
            stdout=subprocess.PIPE,
            text=True,
        ) as process:
            assert process.stdout
            relay = process.stdout.readline()
            assert relay
            send(process.pid, interrupt)
            assert process.wait(timeout=5) != 0
            assert_cleaned(relay)

    failed = capture()
    assert failed.returncode == 1
    assert "regular Firefox" in failed.stderr
    assert_cleaned(failed.stdout)
