from pathlib import Path

import pytest


@pytest.fixture
def browser_helpers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep automatic browser tests independent of installed helpers."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    directory = tmp_path / ".config" / "convolvger"
    directory.mkdir(parents=True)
    return directory
