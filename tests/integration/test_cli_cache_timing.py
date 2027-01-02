"""Verify cache stage records through the CLI and the real result cache."""

import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

import cache_stage_timing
import cli_analysis_cache
from analyzer import CodeAnalyzer
from cache_inputs import CacheInputs
from config import Config
from file_discovery import FileDiscovery
from models import LogLevel
from tests.integration.conftest import (
    CACHE_NAME,
    CHANGED,
    CHANGED_PYTHON,
    HIT_MARKER,
    CliRun,
    PythonCacheProject,
)
from violation_cache import ViolationCache
from violation_cache_helpers import CachedResults
from violation_cache_metadata import CacheQuery

TIMING_PREFIX = "Cache timing:"
CliCall = Callable[..., CliRun]


@pytest.fixture
def run_cli(
    python_cache_project: PythonCacheProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> CliCall:
    from main import main

    def run(*flags: str) -> CliRun:
        monkeypatch.setattr(sys, "argv", ["main.py", *python_cache_project.args, *flags])
        with pytest.raises(SystemExit) as result:
            main()
        assert isinstance(result.value.code, int)
        captured = capsys.readouterr()
        return CliRun(result.value.code, captured.out, captured.err, ())

    return run


def _completed(output: str) -> list[str]:
    records = [line for line in output.splitlines() if line.startswith(TIMING_PREFIX)]
    assert all(len(line) <= 200 and line.isprintable() for line in records)
    return [line for line in records if " done " in line]


@dataclass
class CacheClock:
    """Track synthetic time spent in real cache operations."""

    now: float = 0.0

    def tick(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def cache_clock(monkeypatch: pytest.MonkeyPatch) -> CacheClock:
    clock = CacheClock()
    monkeypatch.setattr(cache_stage_timing, "perf_counter", lambda: clock.now)
    capture = cli_analysis_cache.capture_cache_inputs
    lookup = ViolationCache.load_analysis
    connect = sqlite3.connect

    def capture_inputs(
        config: Config, base: Path, languages: list[str], files: list[Path], level: LogLevel | None,
    ) -> CacheInputs | None:
        clock.tick(2.0)
        return capture(config, base, languages, files, level)

    def load(cache: ViolationCache, inputs: CacheInputs | None, age: int, query: CacheQuery) -> CachedResults | None:
        clock.tick(3.0)
        return lookup(cache, inputs, age, query)

    class TimedWriteConnection(sqlite3.Connection):
        def close(self) -> None:
            super().close()
            clock.tick(5.0)

    def connect_sqlite(database: str | Path, *, uri: bool = False, timeout: float = 5) -> sqlite3.Connection:
        if uri:
            return connect(database, uri=uri, timeout=timeout)
        clock.tick(4.0)
        return connect(database, timeout=timeout, factory=TimedWriteConnection)

    monkeypatch.setattr(cli_analysis_cache, "capture_cache_inputs", capture_inputs)
    monkeypatch.setattr(ViolationCache, "load_analysis", load)
    monkeypatch.setattr(sqlite3, "connect", connect_sqlite)
    return clock


def test_minimal_changed_run_times_reused_discovery_and_real_cache(
    python_cache_project: PythonCacheProject, run_cli: CliCall, cache_clock: CacheClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    discover = FileDiscovery.discover
    discoveries = []

    def record_discovery(discovery: FileDiscovery) -> list[Path]:
        discoveries.append(discovery.path)
        cache_clock.tick(1.0)
        return discover(discovery)

    monkeypatch.setattr(FileDiscovery, "discover", record_discovery)
    miss = run_cli(*CHANGED, "--fail-on-warnings")
    assert discoveries == [python_cache_project.root] * 2
    assert miss.stderr == ""
    assert (python_cache_project.output / CACHE_NAME).is_file()
    report = (python_cache_project.output / "line_count_report.csv").read_bytes()

    def unexpected_analysis(_analyzer: CodeAnalyzer) -> None:
        pytest.fail("a cache hit must not run fresh analysis")

    monkeypatch.setattr(CodeAnalyzer, "analyze", unexpected_analysis)
    discoveries.clear()
    hit = run_cli(*CHANGED, "--fail-on-warnings")
    assert discoveries == [python_cache_project.root]
    assert hit.stderr.splitlines() == [HIT_MARKER]
    assert miss.exit_code == hit.exit_code == 1
    assert (python_cache_project.output / "line_count_report.csv").read_bytes() == report
    assert "Stage timing:" in miss.stdout
    assert "Stage timing:" not in hit.stdout

    initial = [
        "Cache timing: initial-discovery done outcome=available elapsed=1.000s",
        "Cache timing: initial-input-capture done outcome=available elapsed=2.000s",
    ]
    assert _completed(miss.stdout) == [
        *initial,
        "Cache timing: lookup done outcome=miss elapsed=3.000s",
        "Cache timing: post-run-discovery done outcome=available elapsed=1.000s lookup=miss",
        "Cache timing: post-run-input-capture done outcome=available elapsed=2.000s lookup=miss",
        "Cache timing: sqlite-save done outcome=saved elapsed=9.000s lookup=miss",
    ]
    assert _completed(hit.stdout) == [
        *initial, "Cache timing: lookup done outcome=hit elapsed=3.000s",
    ]


@pytest.mark.parametrize(("warning", "error", "policy", "severity", "exit_code"), [
    (4, 5, (), None, 0),
    (2, 5, (), "WARNING", 0),
    (2, 5, ("--fail-on-warnings",), "WARNING", 1),
    (2, 5, ("--fail-on-findings",), "WARNING", 1),
    (1, 2, (), "ERROR", 1),
], ids=["clean", "warning", "fail-on-warnings", "fail-on-findings", "error"])
def test_json_hit_preserves_findings_and_exit_policy(
    python_cache_project: PythonCacheProject, run_cli: CliCall,
    warning: int, error: int, policy: tuple[str, ...], severity: str | None, exit_code: int,
) -> None:
    python_cache_project.thresholds(warning, error)
    flags = (*CHANGED, "--format", "json", *policy)
    cold = run_cli(*flags)
    hit = run_cli(*flags)

    assert cold.exit_code == hit.exit_code == exit_code
    assert cold.stderr == ""
    assert hit.stderr.splitlines() == [HIT_MARKER]
    assert TIMING_PREFIX not in cold.stdout and TIMING_PREFIX not in hit.stdout
    report = cold.report
    assert hit.report == report
    expected = [(CHANGED_PYTHON, severity)] if severity else []
    assert [(item["file_path"], item["severity"]) for item in report["violations"]] == expected


def test_single_file_text_remains_quiet(python_cache_project: PythonCacheProject, run_cli: CliCall) -> None:
    args = ("--file", str(python_cache_project.root / CHANGED_PYTHON))
    cold = run_cli(*args)
    hit = run_cli(*args)

    assert cold.exit_code == hit.exit_code == 0
    assert TIMING_PREFIX not in cold.stdout and cold.stdout == hit.stdout
    assert cold.stderr == ""
    assert hit.stderr.splitlines() == [HIT_MARKER]


@pytest.mark.parametrize("flags", [(), ("--build-cache",)], ids=["full", "build-cache"])
def test_full_scope_and_build_cache_show_stage_records(run_cli: CliCall, flags: tuple[str, ...]) -> None:
    cold = run_cli(*flags)
    hit = run_cli(*flags)

    assert cold.exit_code == hit.exit_code == 0
    assert cold.stderr == ""
    assert hit.stderr.splitlines() == [HIT_MARKER]
    assert _completed(cold.stdout)[0].startswith("Cache timing: initial-discovery done outcome=available")
    assert _completed(cold.stdout)[-1].startswith("Cache timing: sqlite-save done outcome=saved")
    assert _completed(hit.stdout)[-1].startswith("Cache timing: lookup done outcome=hit")
    assert len(_completed(hit.stdout)) == 3


def test_only_analyzer_bypasses_cache_timing(python_cache_project: PythonCacheProject, run_cli: CliCall) -> None:
    run = run_cli(*CHANGED, "--only-analyzer", "max_lines_per_file")

    assert run.exit_code == 0
    assert TIMING_PREFIX not in run.stdout and run.stderr == ""
    assert not (python_cache_project.output / CACHE_NAME).exists()


def test_discovery_failure_keeps_fallback_and_skips_publication(
    python_cache_project: PythonCacheProject, run_cli: CliCall, monkeypatch: pytest.MonkeyPatch,
) -> None:
    discover = FileDiscovery.discover
    attempts = 0

    def fail_first_attempt(discovery: FileDiscovery) -> list[Path]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("discovery unavailable")
        return discover(discovery)

    monkeypatch.setattr(FileDiscovery, "discover", fail_first_attempt)
    run = run_cli()

    assert run.exit_code == 0
    assert attempts == 2
    assert not (python_cache_project.output / CACHE_NAME).exists()
    assert [line.split(" elapsed=")[0] for line in _completed(run.stdout)] == [
        "Cache timing: initial-discovery done outcome=failed",
        "Cache timing: initial-input-capture done outcome=unavailable",
        "Cache timing: lookup done outcome=miss",
    ]
    assert "Cache timing: publication skipped reason=inputs-unavailable lookup=miss" in run.stdout
