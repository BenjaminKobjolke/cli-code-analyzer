"""Keep dependency audit unit tests offline by default."""

import urllib.error
import urllib.request

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def reject(*_args, **_kwargs):
        raise urllib.error.URLError("network disabled in unit tests")

    monkeypatch.setattr(urllib.request, "urlopen", reject)
