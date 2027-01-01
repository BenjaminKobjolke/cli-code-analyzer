"""CLI orchestration coverage for filtered Dart complexity findings."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from analyzer import AnalyzerConfig, CodeAnalyzer
from analyzer_registry import get_analyzers_for_language
from logger import Logger
from models import RuleStatus, Severity, Violation
from rules.context import RuleContext
from rules.dart_code_linter import DartCodeLinterRule
from tests.dart_code_linter_fixtures import (
    ALL_METRICS,
    ANALYZER_EXCLUDED,
    FIRST,
    GENERATED,
    METRICS_EXCLUDED,
    SECOND,
    THIRD,
    prepare_native_package,
)
from tests.flutter_sdk_fixtures import make_dart_sdk
from tests.integration.conftest import GitCheckout


@pytest.mark.parametrize("filter_mode", ["only_changed", "file"])
def test_fresh_filtered_dart_complexity_finding_is_not_skipped(
    tmp_path: Path, monkeypatch, filter_mode: str,
) -> None:
    (tmp_path / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    dart_file = tmp_path / "lib" / "complex.dart"
    dart_file.parent.mkdir()
    dart_file.write_text("void complex() {}\n", encoding="utf-8")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"dart_code_linter": {"enabled": True}}), encoding="utf-8")
    called = []

    def fake_run(self, _dart_cmd, _scope):
        called.append(True)
        return self._ok([Violation("lib/complex.dart", "dart_code_linter", Severity.ERROR,
                                  "cyclomatic-complexity = 9 >= 5 (threshold)")])

    monkeypatch.setattr(DartCodeLinterRule, "_get_dart_command", lambda self: ["dart"])
    monkeypatch.setattr(DartCodeLinterRule, "_check_dart_code_linter_installed", lambda self: True)
    monkeypatch.setattr(DartCodeLinterRule, "_run_dart_code_linter", fake_run)
    analyzer = CodeAnalyzer(AnalyzerConfig(
        languages="flutter",
        path=str(tmp_path),
        rules_file=str(rules),
        filter_files={"lib/complex.dart"},
        filter_mode=filter_mode,
        discovered_files=[dart_file],
        logger=Logger(quiet=True),
        only_analyzers={"dart_code_linter"},
    ))

    analyzer.analyze()

    assert called == [True]
    assert [violation.file_path for violation in analyzer.violations] == ["lib/complex.dart"]


def _provide_fake_dart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dart = make_dart_sdk(tmp_path / "dart-sdk")
    monkeypatch.setenv("PATH", str(dart.parent) + os.pathsep + os.environ.get("PATH", ""))


def test_only_changed_cli_reports_fresh_dart_finding_and_fails(
    tmp_path: Path, git_checkout: GitCheckout, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    repo = git_checkout.root
    (repo / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    package_map = repo / ".dart_tool/package_config.json"
    package_map.parent.mkdir()
    package_map.write_text('{"configVersion":2,"packages":[]}', encoding="utf-8")
    _provide_fake_dart(tmp_path, monkeypatch)
    dart_file = repo / "lib" / "complex.dart"
    dart_file.parent.mkdir()
    dart_file.write_text("void complex() {}\n", encoding="utf-8")
    git_checkout.run("add", ".")
    git_checkout.run("commit", "-qm", "base")
    dart_file.write_text("void complex() { if (true) {} }\n", encoding="utf-8")
    rules = tmp_path / "rules.json"
    disabled_rules = {name: {"enabled": False} for name, _description, _requirements
                      in get_analyzers_for_language("flutter")}
    disabled_rules["dart_code_linter"] = {
        "enabled": True,
        "metrics": {"cyclomatic-complexity": {"warning": 3, "error": 5}},
    }
    rules.write_text(json.dumps(disabled_rules), encoding="utf-8")
    called = []

    def fake_run(self, _dart_cmd, _scope):
        called.append(True)
        return self._ok([Violation("lib/complex.dart", "dart_code_linter", Severity.ERROR,
                                  "cyclomatic-complexity = 9 >= 5 (threshold)")])

    monkeypatch.setattr(DartCodeLinterRule, "_check_dart_code_linter_installed", lambda self: True)
    monkeypatch.setattr(DartCodeLinterRule, "_run_dart_code_linter", fake_run)
    from cli_analysis import run_analysis

    args = SimpleNamespace(
        rules=str(rules), path=str(repo), file=None, only_changed=True, maxamountoferrors=5,
        verbosity="normal", output=str(tmp_path / "reports"), cache_max_age=60,
        build_cache=False, format="json", fail_on_findings=False, fail_on_warnings=False,
        loglevel="all", list_files=False,
    )
    monkeypatch.setattr(sys, "argv", ["main.py"])
    with pytest.raises(SystemExit) as exit_info:
        run_analysis(args, ["flutter"], Logger(quiet=True), None)

    output = capsys.readouterr().out
    assert exit_info.value.code == 1
    assert called == [True]
    assert "lib/complex.dart" in output
    assert (tmp_path / "reports" / "_violations_cache.db").exists()


@pytest.fixture(scope="module")
def native_package(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    package = tmp_path_factory.mktemp("native")
    return package, prepare_native_package(package)


def _native_findings(
    native_package: tuple[Path, str], monkeypatch, selected: set[str] | None, *, one_folder_per_command: bool = False,
) -> tuple[list[tuple[str, str, str]], int]:
    """Run the real rule and linter; return sorted findings and the command count."""
    package, dart = native_package
    rule = DartCodeLinterRule(RuleContext(
        config={"metrics": ALL_METRICS, "exceptions": [
            {"file": FIRST, "metric": "cyclomatic-complexity", "warning": 0, "error": 50}]},
        base_path=package, logger=Logger(quiet=True), filter_files=selected,
    ))
    monkeypatch.setattr(rule, "_get_dart_command", lambda: [dart])
    if one_folder_per_command:
        monkeypatch.setattr(rule, "_file_commands", lambda command, paths: [[*command, path] for path in paths])
    commands = []
    run_subprocess = rule._run_subprocess

    def counted(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
        commands.append(command)
        return run_subprocess(command, cwd)

    monkeypatch.setattr(rule, "_run_subprocess", counted)
    result = rule.check(package)
    assert result.status == RuleStatus.OK, result.message
    return sorted((item.file_path.replace("\\", "/"), item.severity.value, item.message)
                  for item in result.violations), len(commands)


@pytest.fixture(scope="module")
def full_findings(native_package) -> list[tuple[str, str, str]]:
    with pytest.MonkeyPatch.context() as patch:
        return _native_findings(native_package, patch, None)[0]


def test_native_full_run_measures_every_metric_family(full_findings) -> None:
    for path in (FIRST, SECOND):
        assert {message.split(" = ")[0] for file, _, message in full_findings if file == path} == set(ALL_METRICS)
    assert {file for file, _, _ in full_findings} == {"lib/support.dart", FIRST, SECOND, THIRD}
    assert {severity for _, severity, _ in full_findings} == {"ERROR", "WARNING"}


@pytest.mark.parametrize(("selected", "one_folder_per_command", "command_count"), [
    ({FIRST}, False, 1),
    ({SECOND}, False, 1),
    ({FIRST, THIRD}, False, 1),
    ({FIRST, THIRD}, True, 2),
    ({FIRST, SECOND, METRICS_EXCLUDED}, False, 1),
], ids=["narrow", "nested-options", "multi-folder", "batched", "metrics-excluded"])
def test_native_folder_scope_matches_full_run(
    native_package, full_findings, monkeypatch, selected: set[str], one_folder_per_command: bool, command_count: int,
) -> None:
    findings, commands = _native_findings(
        native_package, monkeypatch, selected, one_folder_per_command=one_folder_per_command)

    assert commands == command_count
    assert {file for file, _, _ in findings} == selected - {METRICS_EXCLUDED}
    assert findings == [finding for finding in full_findings if finding[0] in selected]


@pytest.mark.parametrize(("selected", "command_count"), [({ANALYZER_EXCLUDED}, 2), ({GENERATED}, 0)],
                         ids=["analyzer-excluded-confirmed-by-full-run", "generated-needs-no-run"])
def test_native_files_the_linter_never_measures_are_clean(
    native_package, monkeypatch, selected: set[str], command_count: int,
) -> None:
    assert _native_findings(native_package, monkeypatch, selected) == ([], command_count)
