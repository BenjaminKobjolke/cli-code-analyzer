"""Exercise the Dart Code Linter records against the actual subprocess batches."""

import json
import ntpath
import os
import subprocess
from pathlib import Path, PureWindowsPath

import pytest

from models import RuleStatus
from rules import dart_code_linter
from rules.context import RuleContext
from rules.dart_code_linter import DartCodeLinterRule
from rules.dart_code_linter_execution import DartLinterExecution


@pytest.mark.parametrize("split", [False, True])
def test_logs_exact_batches_and_filtered_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, split: bool,
) -> None:
    package = tmp_path / "packages/demo"
    selected = ("lib/a/first.dart", "lib/b/second.dart")
    for relative in (*selected, "lib/generated/model.g.dart", "test/outside.dart"):
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (package / "pubspec.yaml").write_text("dev_dependencies:\n  dart_code_linter: 4.4.5\n", encoding="utf-8")
    rule = DartCodeLinterRule(RuleContext(
        config={}, base_path=tmp_path, filter_files={
            path.relative_to(tmp_path).as_posix() for path in package.rglob("*.dart")
        },
    ))
    clock = iter((1.0, 1.25, 2.0, 2.5))
    monkeypatch.setattr(dart_code_linter, "perf_counter", lambda: next(clock))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: ["private-sdk-path"])
    if split:
        monkeypatch.setattr(rule, "_file_commands", lambda command, paths: [[*command, path] for path in paths])
    target_batches = []

    def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert cwd == package
        report_arg = next(part for part in command if part.startswith("--json-path="))
        targets = command[command.index(report_arg) + 1:]
        target_batches.append(targets)
        records = [{"path": path} for path in selected if Path(path).parent.as_posix() in targets]
        prefix = report_arg.removeprefix("--json-path=")
        Path(f"{prefix}.json").write_text(json.dumps({"records": records}), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(rule, "_run_subprocess", run)

    assert rule.check(package / selected[0]).status == RuleStatus.OK

    assert target_batches == ([["lib/a"], ["lib/b"]] if split else [["lib/a", "lib/b"]])
    output = capsys.readouterr().out
    entries = [line for line in output.splitlines() if "batch=" in line]
    assert "private-sdk-path" not in output
    assert "--json-path=" not in output
    assert len(entries) == 2 * len(target_batches)
    for index, (targets, elapsed) in enumerate(zip(target_batches, ("0.250s", "0.500s"), strict=False), 1):
        scope = f"batch={index}/{len(target_batches)} selected=2 fallback=no"
        preview = f"package=packages/demo targets={len(targets)} [{', '.join(targets)}]"
        assert entries[2 * index - 2] == f"Dart Code Linter start {scope} {preview}"
        assert entries[2 * index - 1] == f"Dart Code Linter done {scope} elapsed={elapsed} exit=0 {preview}"


def test_subprocess_exception_logs_completion_and_preserves_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "pubspec.yaml").write_text("dev_dependencies:\n  dart_code_linter: 4.4.5\n", encoding="utf-8")
    absolute_lib = (tmp_path / "lib").as_posix()
    rule = DartCodeLinterRule(RuleContext(config={"analyze_path": absolute_lib}, base_path=tmp_path))
    clock = iter((11.0, 12.5))
    monkeypatch.setattr(dart_code_linter, "perf_counter", lambda: next(clock))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: ["dart"])

    def fail(command: list[str], _cwd: Path) -> subprocess.CompletedProcess[str]:
        assert command[-1] == absolute_lib
        raise OSError("could not start metrics")

    monkeypatch.setattr(rule, "_run_subprocess", fail)

    result = rule.check(tmp_path)

    assert result.status == RuleStatus.FAILED
    assert "could not start metrics" in result.message
    assert not (tmp_path / "code_analysis").exists()
    output = capsys.readouterr().out
    assert "start batch=1/1 selected=all fallback=no package=. targets=1 [lib]" in output
    assert (
        "failed batch=1/1 selected=all fallback=no elapsed=1.500s exit=error package=. targets=1 [lib]" in output
    )
    assert absolute_lib not in output


def test_batch_line_keeps_timing_and_abbreviates_paths(tmp_path: Path) -> None:
    package = tmp_path / ("package\r\n\x1b" + "p" * 80)
    execution = DartLinterExecution(tmp_path, package, selected_count=80, fallback=True)
    targets = ["lib/first\u2028folder", *(f"lib/{index}-{'x' * 170}" for index in range(79))]

    line = execution.format_batch(2, 3, targets, elapsed=4.25, returncode=1)

    assert len(line) <= 200
    assert line.isprintable()
    assert "batch=2/3 selected=80 fallback=yes elapsed=4.250s exit=1" in line
    assert "package=package???" in line
    assert "targets=80 [lib/first?folder, lib/0-" in line
    assert line.endswith("...]")
    assert str(tmp_path) not in line


def test_batch_line_hides_paths_from_another_drive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os.path, "relpath", ntpath.relpath)
    execution = DartLinterExecution(PureWindowsPath("C:/workspace"), PureWindowsPath("D:/private"), None)

    line = execution.format_batch(1, 1, ["E:/machine-only/lib"])

    assert "package=<relative unavailable> targets=1 [<relative unavailable>]" in line
    assert "private" not in line
    assert "machine-only" not in line
