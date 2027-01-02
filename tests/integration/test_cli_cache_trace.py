"""Verify that slow cache stages survive the Watcher's live-output limits."""

import re
import runpy
import sys
from collections.abc import Callable
from time import sleep
from typing import ParamSpec, TypeVar
from unittest.mock import patch

import pytest

import cli_analysis_cache
from analyzer import CodeAnalyzer
from analyzer_fingerprint import ANALYZER_ROOT
from file_discovery import FileDiscovery
from tests.integration.conftest import (
    CACHE_NAME,
    CHANGED,
    HIT_MARKER,
    PythonCacheProject,
)
from tests.watcher_trace_fixtures import WatcherTrace, capture_watcher_trace
from tests.watcher_trace_fixtures import watcher_source as watcher_source
from violation_cache import ViolationCache

COMMAND_LIMIT_SECONDS = 45
DELAY_SECONDS = 0.4
ENTRY_POINT = "from tests.integration.test_cli_cache_trace import run_cache_trace_cli; run_cache_trace_cli()"
P = ParamSpec("P")
R = TypeVar("R")


def _slowed(operation: Callable[P, R]) -> Callable[P, R]:
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        result = operation(*args, **kwargs)
        sleep(DELAY_SECONDS)
        return result

    return run


def run_cache_trace_cli() -> None:
    """Run the candidate entry point with delays at real operation boundaries."""
    script, expected_lookup, *args = sys.argv[1:]
    sys.argv = [script, *args]
    analyze = CodeAnalyzer.analyze

    def require_miss(analyzer: CodeAnalyzer) -> None:
        assert expected_lookup == "miss", "cache hit unexpectedly ran fresh analysis"
        analyze(analyzer)

    with (
        patch.object(FileDiscovery, "discover", _slowed(FileDiscovery.discover)),
        patch.object(cli_analysis_cache, "capture_cache_inputs", _slowed(cli_analysis_cache.capture_cache_inputs)),
        patch.object(ViolationCache, "load_analysis", _slowed(ViolationCache.load_analysis)),
        patch.object(ViolationCache, "_connect", _slowed(ViolationCache._connect)),
        patch.object(CodeAnalyzer, "analyze", require_miss),
    ):
        runpy.run_path(script, run_name="__main__")


def _run_trace(project: PythonCacheProject, expected_lookup: str, trace_id: int) -> WatcherTrace:
    argv = [sys.executable, "-c", ENTRY_POINT, str(ANALYZER_ROOT / "main.py"), expected_lookup, *project.args, *CHANGED]
    result = capture_watcher_trace(argv, project.root, COMMAND_LIMIT_SECONDS, trace_id=trace_id)
    assert result.return_code == 0, (result.stdout, result.stderr)
    assert "--verbosity minimal" in result.markdown and "--only-changed" in result.markdown
    return result


def _assert_retained(trace: WatcherTrace, phase: str, outcome: str, *, lookup: str = "", before: str = "") -> None:
    start = f"Cache timing: {phase} start{lookup}"
    completion = re.search(
        rf"^Cache timing: {phase} done outcome={outcome} elapsed=(\d+\.\d+)s{lookup}$",
        trace.stdout.replace("\r\n", "\n"), re.MULTILINE,
    )
    assert completion is not None, trace.stdout
    assert len(completion[0]) <= trace.excerpt_limit
    assert float(completion[1]) >= DELAY_SECONDS
    assert f"before `{completion[0]}` (after `{before or start}`)" in trace.markdown


@pytest.mark.usefixtures("watcher_source")
def test_watcher_trace_retains_minimal_cache_miss_save_and_hit(python_cache_project: PythonCacheProject) -> None:
    cold = _run_trace(python_cache_project, "miss", 1)
    assert cold.stderr == ""
    assert (python_cache_project.output / CACHE_NAME).is_file()
    _assert_retained(cold, "lookup", "miss", before="Cache not found, will run full analysis")
    _assert_retained(cold, "post-run-discovery", "available", lookup=" lookup=miss")
    _assert_retained(cold, "post-run-input-capture", "available", lookup=" lookup=miss")
    _assert_retained(cold, "sqlite-save", "saved", lookup=" lookup=miss")

    hit = _run_trace(python_cache_project, "hit", 2)
    assert hit.stderr.splitlines() == [HIT_MARKER]
    assert "Stage timing:" not in hit.stdout
    assert "post-run-" not in hit.stdout and "sqlite-save" not in hit.stdout
    _assert_retained(hit, "lookup", "hit")

    for trace in (cold, hit):
        _assert_retained(trace, "initial-discovery", "available")
        _assert_retained(trace, "initial-input-capture", "available")
