import subprocess
from pathlib import Path
from types import SimpleNamespace

from logger import Logger
from models import LogLevel, RuleStatus
from rules.context import RuleContext
from rules.flutter_analyze import FlutterAnalyzeRule


def _rule(tmp_path: Path, count: int = 1) -> FlutterAnalyzeRule:
    names = {f'deep/{i:03d}_long_name.dart' for i in range(count)}
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    return FlutterAnalyzeRule(RuleContext(config={}, base_path=tmp_path, filter_files=names, logger=Logger(quiet=True)))


def test_flutter_merges_batches(tmp_path: Path, monkeypatch):
    monkeypatch.setattr('rules.filter_scope.MAX_COMMAND_CHARS', 60)
    rule = _rule(tmp_path, 4)
    calls = []

    def run(cmd, _cwd):
        calls.append(cmd)
        path = cmd[-1]
        output = f'warning - unused - {path}:1:1 - unused_local_variable\n'
        return SimpleNamespace(returncode=1, stdout=output, stderr='')

    rule._run_subprocess = run
    result = rule._run_flutter_analyze(['flutter'])
    assert result.status == RuleStatus.OK
    assert len(calls) > 1
    assert len(result.violations) == len(calls)


def test_flutter_distinguishes_errors_from_issues(tmp_path: Path):
    rule = _rule(tmp_path)
    for code, output, status in [(1, 'The command line is too long.', RuleStatus.FAILED),
                                 (0, 'No issues found!', RuleStatus.OK),
                                 (1, 'warning - unused - foo.dart:1:1 - unused_local_variable', RuleStatus.OK)]:
        rule._run_subprocess = lambda *_args, code=code, output=output: SimpleNamespace(
            returncode=code, stdout=output, stderr='')
        assert rule._run_flutter_analyze(['flutter']).status == status


def test_flutter_filters_exact_changed_targets_and_configured_excludes(tmp_path: Path):
    included = "lib/changed file.dart"
    excluded = "generated/output.g.dart"
    unchanged = "lib/unchanged.dart"
    for name in (included, excluded, unchanged):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("void main() {}\n", encoding="utf-8")
    rule = FlutterAnalyzeRule(RuleContext(
        config={"exclude_patterns": ["**/*.g.dart"]},
        base_path=tmp_path,
        filter_files={included, excluded},
        logger=Logger(quiet=True),
    ))
    calls = []
    rule._run_subprocess = lambda cmd, _cwd: (
        calls.append(cmd) or SimpleNamespace(returncode=0, stdout="No issues found!", stderr="")
    )

    result = rule._run_flutter_analyze(["flutter"])

    assert result.status == RuleStatus.OK
    assert len(calls) == 1
    assert calls[0][-1] == str(Path(included))
    assert str(Path(excluded)) not in calls[0]
    assert str(Path(unchanged)) not in calls[0]


def test_flutter_empty_effective_scope_skips_subprocess(tmp_path: Path):
    rule = _rule(tmp_path)
    rule.filter_files = {"deleted.dart"}
    rule._run_subprocess = lambda *_args: (_ for _ in ()).throw(AssertionError("unexpected subprocess"))

    result = rule._run_flutter_analyze(["flutter"])

    assert result.status == RuleStatus.OK
    assert result.violations == []


def test_flutter_parses_relative_diagnostic_details_and_applies_log_level(tmp_path: Path):
    rule = _rule(tmp_path)
    rule.project_root = tmp_path
    rule.log_level = LogLevel.WARNING
    rule._run_subprocess = lambda *_args: SimpleNamespace(
        returncode=1,
        stdout=(
            f"warning - unused value - {tmp_path / 'deep/001_long_name.dart'}:7:3 - unused_local_variable\n"
            f"info - informational - {tmp_path / 'deep/001_long_name.dart'}:8:4 - info_code\n"
        ),
        stderr="",
    )

    result = rule._run_flutter_analyze(["flutter"])

    assert result.status == RuleStatus.OK
    assert len(result.violations) == 1
    violation = result.violations[0]
    assert violation.file_path.replace("\\", "/") == "deep/001_long_name.dart"
    assert "unused value" in violation.message
    assert "unused_local_variable" in violation.message
    assert "line 7, column 3" in violation.message


def test_flutter_surfaces_spawn_failure(tmp_path: Path):
    rule = _rule(tmp_path)
    rule._run_subprocess = lambda *_args: (_ for _ in ()).throw(FileNotFoundError("flutter"))

    result = rule._run_flutter_analyze(["flutter"])

    assert result.status == RuleStatus.FAILED
    assert "Flutter executable not found" in (result.message or "")


def test_flutter_surfaces_timeout_without_waiting(tmp_path: Path):
    rule = _rule(tmp_path)
    rule._run_subprocess = lambda *_args: (_ for _ in ()).throw(
        subprocess.TimeoutExpired("flutter analyze", 300)
    )

    result = rule._run_flutter_analyze(["flutter"])

    assert result.status == RuleStatus.FAILED
    assert "timed out" in (result.message or "")


def test_flutter_surfaces_failure_in_later_batch(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("rules.filter_scope.MAX_COMMAND_CHARS", 55)
    rule = _rule(tmp_path, 4)
    calls = []

    def run(_cmd, _cwd):
        calls.append(1)
        if len(calls) == 2:
            return SimpleNamespace(returncode=2, stdout="fatal tool error", stderr="")
        return SimpleNamespace(returncode=0, stdout="No issues found!", stderr="")

    rule._run_subprocess = run
    result = rule._run_flutter_analyze(["flutter"])

    assert len(calls) == 2
    assert result.status == RuleStatus.FAILED
    assert "exit 2" in (result.message or "")


def test_flutter_rootless_workspace_scopes_each_package_to_its_own_targets(tmp_path: Path):
    package_files = {}
    for package in ("alpha", "beta"):
        root = tmp_path / "packages" / package
        (root / "lib").mkdir(parents=True)
        (root / "pubspec.yaml").write_text(
            f"name: {package}\ndependencies:\n  flutter:\n    sdk: flutter\n", encoding="utf-8")
        source = root / "lib" / "main.dart"
        source.write_text("void main() {}\n", encoding="utf-8")
        package_files[package] = source
    rule = FlutterAnalyzeRule(RuleContext(
        config={}, base_path=tmp_path,
        filter_files={"packages/alpha/lib/main.dart", "packages/beta/lib/main.dart"},
        logger=Logger(quiet=True),
    ))
    calls = []

    def run(cmd, cwd):
        calls.append((cmd, cwd))
        return SimpleNamespace(returncode=0, stdout="No issues found!", stderr="")

    rule._run_subprocess = run
    rule._get_flutter_command = lambda: ["flutter"]
    result = rule.check(next(iter(package_files.values())))

    assert result.status == RuleStatus.OK
    assert len(calls) == 2
    assert {cwd for _cmd, cwd in calls} == {path.parent.parent for path in package_files.values()}
    for cmd, cwd in calls:
        targets = set(cmd[2:])
        expected = {
            str(path.relative_to(cwd)) for path in package_files.values() if cwd in path.parents
        }
        assert targets == expected
