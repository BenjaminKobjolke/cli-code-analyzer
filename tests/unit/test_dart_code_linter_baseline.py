"""Filtered Dart metrics keep exception observations inside the exact file scope."""

import json
import subprocess
from pathlib import Path

import pytest

from exception_baseline import ExceptionBaseline
from logger import Logger
from models import RuleStatus
from rules.context import RuleContext
from rules.dart_code_linter import DartCodeLinterRule


def _record(path: str, function: str, value: int) -> dict:
    return {"path": path, "fileMetrics": [], "classes": {},
            "functions": {function: {"metrics": [{"metricsId": "cyclomatic-complexity", "value": value}]}}}


def test_filtered_package_run_only_observes_selected_baseline_entry(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    selected = tmp_path / "lib" / "selected.dart"
    neighbor = tmp_path / "lib" / "neighbor.dart"
    selected.parent.mkdir()
    selected.touch()
    neighbor.touch()
    baseline = ExceptionBaseline(tmp_path / "baseline.json")
    config = {
        "metrics": {"cyclomatic-complexity": {"warning": 3, "error": 5}},
        "exceptions": [{"file": "lib/*.dart", "warning": 20, "error": 30}],
    }
    rule = DartCodeLinterRule(RuleContext(
        config=config,
        base_path=tmp_path,
        logger=Logger(),
        filter_files={"lib/selected.dart"},
        exception_baseline=baseline,
    ))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: ["dart"])
    monkeypatch.setattr(rule, "_check_dart_code_linter_installed", lambda: True)
    commands = []

    def run(command: list[str], _cwd: Path) -> subprocess.CompletedProcess:
        commands.append(command)
        report_prefix = next(part.split("=", 1)[1] for part in command if part.startswith("--json-path="))
        Path(f"{report_prefix}.json").write_text(json.dumps({"records": [
            _record("lib/selected.dart", "selected()", 10),
            _record("lib/neighbor.dart", "neighbor()", 15),
        ]}), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(rule, "_run_subprocess", run)
    result = rule.check(selected)

    assert result.status == RuleStatus.OK
    assert {key.file for key in baseline._observed} == {"lib/selected.dart"}
    assert commands[0][-1] == "lib"
    output = capsys.readouterr().out
    assert "start batch=1/1 selected=1 fallback=no package=. targets=1 [lib]" in output
    assert "exit=0 report_files=2 package=. targets=1 [lib]" in output
    assert "fallback=yes" not in output
    assert not (tmp_path / "code_analysis").exists()


def test_empty_filtered_scope_skips_tool_and_report_directory(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    rule = DartCodeLinterRule(RuleContext(
        config={"auto_install": True},
        base_path=tmp_path,
        output_folder=tmp_path / "out",
        logger=Logger(),
        filter_files={"lib/missing.dart"},
    ))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: (_ for _ in ()).throw(AssertionError("resolved tool")))
    monkeypatch.setattr(rule, "_check_dart_code_linter_installed", lambda: (_ for _ in ()).throw(AssertionError("checked dependency")))

    result = rule.check(tmp_path)

    assert result.status == RuleStatus.OK
    assert result.violations == []
    assert not (tmp_path / "out").exists()
    assert "batch=" not in capsys.readouterr().out


def test_missing_fresh_report_is_failure_even_if_an_old_report_exists(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    dart_file = tmp_path / "lib" / "a.dart"
    dart_file.parent.mkdir()
    dart_file.touch()
    monkeypatch.setattr(DartCodeLinterRule, "_get_dart_command", lambda self: ["dart"])
    monkeypatch.setattr(DartCodeLinterRule, "_check_dart_code_linter_installed", lambda self: True)
    monkeypatch.setattr(DartCodeLinterRule, "_run_subprocess", lambda self, command, cwd: subprocess.CompletedProcess(command, 0, "", ""))
    rule = DartCodeLinterRule(RuleContext(config={}, base_path=tmp_path, logger=Logger(quiet=True)))
    (tmp_path / "code_analysis").mkdir()
    (tmp_path / "code_analysis" / "report.json").write_text('{"records": []}', encoding="utf-8")

    result = rule.check(dart_file)

    assert result.status == RuleStatus.FAILED
    assert "fresh report" in result.message


def test_later_failed_batch_does_not_observe_partial_baseline(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    first = tmp_path / "lib" / "a" / "a.dart"
    second = tmp_path / "lib" / "b" / "b.dart"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.touch()
    second.touch()
    baseline = ExceptionBaseline(tmp_path / "baseline.json")
    rule = DartCodeLinterRule(RuleContext(
        config={"metrics": {"cyclomatic-complexity": {"warning": 3, "error": 5}}},
        base_path=tmp_path,
        logger=Logger(),
        filter_files={"lib/a/a.dart", "lib/b/b.dart"},
        exception_baseline=baseline,
    ))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: ["dart"])
    monkeypatch.setattr(rule, "_check_dart_code_linter_installed", lambda: True)
    monkeypatch.setattr(rule, "_file_commands", lambda command, paths: [[*command, path] for path in paths])
    call_count = 0

    def run(command: list[str], _cwd: Path) -> subprocess.CompletedProcess:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            prefix = next(part.split("=", 1)[1] for part in command if part.startswith("--json-path="))
            Path(f"{prefix}.json").write_text(json.dumps({"records": [
                _record("lib/a/a.dart", "a()", 9),
            ]}), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 4, "", "native failure")

    monkeypatch.setattr(rule, "_run_subprocess", run)

    result = rule.check(first)

    assert result.status == RuleStatus.FAILED
    assert call_count == 2
    assert baseline._observed == {}
    assert "failed (exit 4): native failure" in result.message
    assert not (tmp_path / "code_analysis").exists()
    output = capsys.readouterr().out
    completed = [line for line in output.splitlines() if "elapsed=" in line]
    assert len(completed) == 2
    assert "done batch=1/2 selected=2 fallback=no elapsed=" in completed[0]
    assert "exit=0 report_files=1 package=. targets=1 [lib/a]" in completed[0]
    assert "failed batch=2/2 selected=2 fallback=no elapsed=" in completed[1]
    assert "exit=4 report_files=unavailable package=. targets=1 [lib/b]" in completed[1]


@pytest.mark.parametrize(("exit_code", "folder_report", "full_records", "status", "targets"), [
    (0, "", [_record("lib/other.dart", "other()", 9)], RuleStatus.OK, ["lib/feature", "lib"]),
    (0, '{"records": []}', [_record("lib/feature/a.dart", "a()", 9)], RuleStatus.OK, ["lib/feature", "lib"]),
    (0, "", None, RuleStatus.FAILED, ["lib/feature", "lib"]),
    (3, "", None, RuleStatus.FAILED, ["lib/feature"]),
], ids=["excluded-in-full-run", "validated-empty-then-found", "full-run-blank", "diagnostics-exit"])
def test_file_missing_from_folder_report_is_checked_against_full_run(
    tmp_path: Path, monkeypatch, capsys, exit_code: int, folder_report: str, full_records: list[dict] | None,
    status: RuleStatus, targets: list[str],
) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    dart_file = tmp_path / "lib" / "feature" / "a.dart"
    dart_file.parent.mkdir(parents=True)
    dart_file.touch()
    rule = DartCodeLinterRule(RuleContext(
        config={"metrics": {"cyclomatic-complexity": {"warning": 3, "error": 5}}},
        base_path=tmp_path, logger=Logger(), filter_files={"lib/feature/a.dart"}))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: ["dart"])
    monkeypatch.setattr(rule, "_check_dart_code_linter_installed", lambda: True)
    scanned = []

    def run(command: list[str], _cwd: Path) -> subprocess.CompletedProcess:
        scanned.append(command[-1])
        prefix = next(part.split("=", 1)[1] for part in command if part.startswith("--json-path="))
        full_report = "" if full_records is None else json.dumps({"records": full_records})
        report = full_report if command[-1] == "lib" else folder_report
        Path(f"{prefix}.json").write_text(report, encoding="utf-8")
        return subprocess.CompletedProcess(command, exit_code, "", "")

    monkeypatch.setattr(rule, "_run_subprocess", run)

    result = rule.check(dart_file)

    assert result.status == status
    assert scanned == targets
    assert not (tmp_path / "code_analysis").exists()
    output = capsys.readouterr().out
    completed = [line for line in output.splitlines() if "elapsed=" in line]
    assert len(completed) == len(scanned)
    folder_count = "0" if folder_report else "unavailable"
    assert "done batch=1/1 selected=1 fallback=no elapsed=" in completed[0]
    assert f"exit={exit_code} report_files={folder_count} package=. targets=1 [lib/feature]" in completed[0]
    assert f"start batch=1/1 selected=1 fallback=no package=. targets=1 [{scanned[0]}]" in output
    if len(scanned) == 2:
        assert f"start batch=1/1 selected=1 fallback=yes package=. targets=1 [{scanned[1]}]" in output
        full_count = "unavailable" if full_records is None else str(len(full_records))
        assert "done batch=1/1 selected=1 fallback=yes elapsed=" in completed[1]
        assert f"exit=0 report_files={full_count} package=. targets=1 [lib]" in completed[1]
    if status == RuleStatus.FAILED:
        assert "Error running dart_code_linter:" in output
        assert "cannot read metrics report" in result.message
    expected = ["lib/feature/a.dart"] if full_records and full_records[0]["path"] == "lib/feature/a.dart" else []
    assert [item.file_path.replace("\\", "/") for item in result.violations] == expected
