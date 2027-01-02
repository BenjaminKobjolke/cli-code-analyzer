"""Run analyzer fixtures through the Watcher's live, bounded trace capture."""

import os
import shlex
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import pytest

from analyzer_fingerprint import ANALYZER_ROOT


@pytest.fixture
def watcher_source(monkeypatch: pytest.MonkeyPatch) -> None:
    source = os.environ.get("DART_LINTER_WATCHER_SRC")
    if not source:
        pytest.skip("set DART_LINTER_WATCHER_SRC to the Tickets Watcher src directory to capture traces")
    assert (Path(source) / "tickets_watcher").is_dir(), source
    monkeypatch.syspath_prepend(source)


@dataclass(frozen=True)
class WatcherTrace:
    """Streams and the original Markdown from one live capture."""

    return_code: int
    stdout: str
    stderr: str
    path: Path
    excerpt_limit: int

    @property
    def markdown(self) -> str:
        return self.path.read_text(encoding="utf-8")


def capture_watcher_trace(
    argv: list[str], project: Path, limit: int, *, env: Mapping[str, str] | None = None, trace_id: int = 1,
) -> WatcherTrace:
    """Retain the actual timed stdout chunks with the Watcher's pass writer."""
    from tickets_watcher.analysis_command_kind import AnalysisCommand, CommandKind
    from tickets_watcher.analysis_command_run import AnalysisCommandRun
    from tickets_watcher.clock import SystemClock
    from tickets_watcher.code_quality_timing import write_pass_trace
    from tickets_watcher.constants import (
        CHECK_CODE_QUALITY_TIMING,
        TIMING_LINE_MAX_CHARS,
    )
    from tickets_watcher.output_timeline import OutputTimeline, render_timings
    from tickets_watcher.process_runner import SubprocessCommandClient
    from tickets_watcher.ticket_files import TicketFolder

    command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
    timeline = OutputTimeline(perf_counter)
    runner = AnalysisCommandRun(SubprocessCommandClient(limit), SystemClock())
    python_path = str(ANALYZER_ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")
    result = runner.run(
        AnalysisCommand(command, CommandKind.CODE_QUALITY), project, limit, lambda: False, timeline.feed,
        env={"PYTHONPATH": python_path, **(env or {})},
    )
    output = result.output
    assert not output.timed_out, (output.stdout, output.stderr)
    timing = timeline.finish(command, result.seconds, limit, output.timed_out)
    folder = TicketFolder(project.parent, trace_id)
    write_pass_trace(folder, trace_id, render_timings([timing]))
    return WatcherTrace(
        output.return_code, output.stdout, output.stderr, folder.check_file(CHECK_CODE_QUALITY_TIMING),
        TIMING_LINE_MAX_CHARS,
    )
