"""Isolate unit tests from network and installed SDK tools."""

import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock

import pytest

from settings import Settings


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def reject(*_args, **_kwargs):
        raise urllib.error.URLError("network disabled in unit tests")

    monkeypatch.setattr(urllib.request, "urlopen", reject)


@pytest.fixture
def isolated_sdk_lookup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Mock:
    monkeypatch.setenv("PATH", str(tmp_path / "empty-path"))
    monkeypatch.setenv("FVM_CACHE_PATH", str(tmp_path / "fvm-cache"))
    monkeypatch.delenv("FVM_HOME", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr("rules.context.sysconfig.get_path", lambda _: None)
    monkeypatch.setattr(subprocess, "Popen", Mock(side_effect=AssertionError("SDK was started")))
    settings = Mock(spec=Settings)
    settings.get_path.return_value = None
    settings.prompt_and_save.side_effect = AssertionError("Settings prompt was used")
    settings.set_path.side_effect = AssertionError("Settings were written")
    return settings
