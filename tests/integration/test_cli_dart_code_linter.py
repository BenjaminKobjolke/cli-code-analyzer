"""CLI orchestration coverage for filtered Dart complexity findings."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from analyzer import AnalyzerConfig, CodeAnalyzer
from analyzer_registry import get_analyzers_for_language
from logger import Logger
from models import RuleStatus, Severity, Violation
from rules.context import RuleContext
from rules.dart_code_linter import DartCodeLinterRule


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


@pytest.mark.skipif(shutil.which("git") is None, reason="Git is required for --only-changed")
def test_only_changed_cli_reports_fresh_dart_finding_and_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Analyzer Test"], check=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True, timeout=30)
    (repo / "pubspec.yaml").write_text("name: sample\n", encoding="utf-8")
    dart_file = repo / "lib" / "complex.dart"
    dart_file.parent.mkdir()
    dart_file.write_text("void complex() {}\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "base"], check=True, capture_output=True, timeout=30)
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

    monkeypatch.setattr(DartCodeLinterRule, "_get_dart_command", lambda self: ["dart"])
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


LINTER_VERSION = "4.4.5"
FIRST = "lib/one/first.dart"
SECOND = "lib/two/nested/second.dart"
THIRD = "lib/three/third.dart"
METRICS_EXCLUDED = "lib/three/unmeasured.dart"
ANALYZER_EXCLUDED = "lib/excluded/excluded.dart"
GENERATED = "lib/generated/model.g.dart"
NATIVE_FILES = {
    "pubspec.yaml": "name: native_parity\nenvironment:\n  sdk: '>=3.0.0 <4.0.0'\n"
                    f"dev_dependencies:\n  dart_code_linter: {LINTER_VERSION}\n",
    "analysis_options.yaml": "analyzer:\n  exclude:\n    - lib/excluded/**\n"
                             "dart_code_linter:\n  metrics-exclude:\n    - lib/three/unmeasured.dart\n"
                             "  metrics:\n    technical-debt:\n      threshold: 1\n      todo-cost: 2\n",
    "lib/two/analysis_options.yaml": "dart_code_linter:\n  metrics:\n    technical-debt:\n"
                                     "      threshold: 1\n      todo-cost: 7\n",
    "lib/support.dart": "abstract class Shared {\n  int base = 1;\n  int helper(int x) => x + base;\n}\n",
    FIRST: "import '../support.dart';\n\n// TODO(test): counted as debt\n"
           "class First extends Shared {\n  int total = 0;\n  int get twice => total * 2;\n"
           "  int run(int x, int y) {\n    if (x > 0 && y > 0) {\n      return helper(x);\n    }\n"
           "    return 0;\n  }\n}\n",
    SECOND: "import '../../support.dart';\n\n// TODO(test): cost depends on the options file\n"
            "class Second extends Shared {\n  int loop(int x) {\n    for (var i = 0; i < x; i++) {\n"
            "      if (i.isEven) {\n        x += helper(i);\n      }\n    }\n    return x;\n  }\n}\n",
    THIRD: "int third(int x) => x > 1 ? x : 0;\n",
    METRICS_EXCLUDED: "int unmeasured(int x) => x > 1 ? x : 0;\n",
    ANALYZER_EXCLUDED: "int excluded(int x) => x > 1 ? x : 0;\n",
    GENERATED: "int generated(int x) => x > 1 ? x : 0;\n",
}
# A zero warning limit reports every measurement, so comparing findings compares all values.
ALL_METRICS = {
    "cyclomatic-complexity": {"warning": 0, "error": 3},
    "halstead-volume": {"warning": 0},
    "lines-of-code": {"warning": 0},
    "maintainability-index": {"warning": 1000, "error": 80},
    "maximum-nesting-level": {"warning": 0, "error": 2},
    "number-of-methods": {"warning": 0},
    "number-of-parameters": {"warning": 0},
    "source-lines-of-code": {"warning": 0},
    "technical-debt": {"warning": 0},
    "weight-of-class": {"warning": 1000},
}


def _dart_executables() -> list[str]:
    """The PATH SDK, then the newest FVM one: 4.4.5 does not resolve on older SDKs."""
    name = "dart.exe" if os.name == "nt" else "dart"
    versions = Path(os.environ.get("FVM_CACHE_PATH", Path.home() / "fvm")) / "versions"
    installed = [path for path in versions.glob(f"[0-9]*/bin/cache/dart-sdk/bin/{name}")
                 if re.fullmatch(r"\d+\.\d+\.\d+", path.relative_to(versions).parts[0])]
    newest = sorted(installed, key=lambda path: tuple(
        int(part) for part in path.relative_to(versions).parts[0].split(".")))[-1:]
    on_path = shutil.which("dart")
    return [*([on_path] if on_path else []), *map(str, newest)]


@pytest.fixture(scope="module")
def native_package(tmp_path_factory) -> tuple[Path, str]:
    """A package with the ticket's exact linter version and an SDK that can run it."""
    package = tmp_path_factory.mktemp("native")
    for relative, source in NATIVE_FILES.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    for dart in _dart_executables():
        setup = subprocess.run([dart, "pub", "get", "--offline"], cwd=package,
                               capture_output=True, text=True, timeout=40, check=False)
        if setup.returncode == 0:
            lock = yaml.safe_load((package / "pubspec.lock").read_text(encoding="utf-8"))
            assert lock["packages"]["dart_code_linter"]["version"] == LINTER_VERSION
            return package, dart
    pytest.skip(f"no installed Dart SDK resolves dart_code_linter {LINTER_VERSION} offline")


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
