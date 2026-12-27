"""Exercise the optional Linux launcher without opening a browser or display."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux launcher")
LAUNCHER = Path(__file__).parents[2] / "examples/firefox-xvfb.sh"


def test_firefox_routes_and_cleanup(tmp_path: Path) -> None:
    def tool(name: str, body: str, interpreter: str = "/bin/sh") -> None:
        path = tmp_path / name
        path.write_text(f"#!{interpreter}\n{body}\n")
        path.chmod(0o700)

    def capture(**env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/sh", str(LAUNCHER), str(tmp_path), "exec"],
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
    echo "$BROWSE_FIREFOX_SOCKET"
    exit 1
else
    echo "${BROWSE_FIREFOX_NO_LAUNCH:-visible}"
fi
""",
    )
    assert capture().stdout.strip() == "visible"
    for name in [
        "sh",
        "grep",
        "flock",
        "timeout",
        "date",
        "seq",
        "sleep",
        "mktemp",
        "unlink",
        "rmdir",
    ]:
        exe = shutil.which(name)
        assert exe
        (tmp_path / name).symlink_to(exe)
    tool("Xvfb", "exit 1")
    tool("xauth", "exit 1")
    tool("xvfb-run", 'shift; exec "$@"')
    tool("xdotool", "exit 1")
    tool(
        "firefox",
        """
import os, signal, socket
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
    failed = capture()
    assert failed.returncode == 1
    assert "regular Firefox" in failed.stderr
    assert not Path(failed.stdout.strip()).parent.exists()
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)
