"""CLI-level Flutter behavior tests using a deterministic in-process tool stub."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import main
from git_changes import CHANGED_SINCE_ENV
from rules.flutter_analyze import FlutterAnalyzeRule


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=30)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required for --only-changed")
@pytest.mark.parametrize("only_changed", [False, True], ids=["file", "only-changed"])
@pytest.mark.parametrize(
    ("tool_output", "tool_exit", "strict", "expected_cli_exit", "expected_failures", "expected_findings"),
    [
        ("No issues found!", 0, False, 0, 0, 0),
        ("warning - unused value - {path}:4:2 - unused_local_variable", 1, False, 0, 0, 1),
        ("warning - unused value - {path}:4:2 - unused_local_variable", 1, True, 1, 0, 1),
        ("flutter crashed", 2, False, 1, 1, 0),
    ],
)
def test_flutter_cli_preserves_clean_findings_and_failure_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_output: str,
    tool_exit: int,
    strict: bool,
    expected_cli_exit: int,
    expected_failures: int,
    expected_findings: int,
    only_changed: bool,
) -> None:
    source = tmp_path / "lib" / "changed file.dart"
    source.parent.mkdir(parents=True)
    source.write_text("void main() {}\n", encoding="utf-8")
    unchanged = tmp_path / "lib" / "unchanged.dart"
    unchanged.write_text("void main() {}\n", encoding="utf-8")
    (tmp_path / "pubspec.yaml").write_text(
        "name: flutter_fixture\ndependencies:\n  flutter:\n    sdk: flutter\n",
        encoding="utf-8",
    )
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"flutter_analyze": {"enabled": True}}), encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "analyzer-test@example.com")
    _git(tmp_path, "config", "user.name", "Analyzer Test")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    source.write_text("void main() { final unused = 1; }\n", encoding="utf-8")
    monkeypatch.delenv(CHANGED_SINCE_ENV, raising=False)
    calls: list[list[str]] = []

    def run_stub(_rule: FlutterAnalyzeRule, command: list[str], _cwd: Path | None = None, **_kwargs):
        calls.append(command)
        return SimpleNamespace(
            returncode=tool_exit,
            stdout=tool_output.format(path=source),
            stderr="",
        )

    monkeypatch.setattr(FlutterAnalyzeRule, "_is_flutter_project", lambda _self: True)
    monkeypatch.setattr(FlutterAnalyzeRule, "_get_flutter_command", lambda _self: ["stub-flutter"])
    monkeypatch.setattr(FlutterAnalyzeRule, "_run_subprocess", run_stub)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py", "--language", "flutter", "--path", str(tmp_path),
            "--rules", str(rules), "--format", "json",
            *(["--only-changed"] if only_changed else ["--file", str(source)]),
            *( ["--fail-on-findings"] if strict else [] ),
        ],
    )

    with pytest.raises(SystemExit) as exit_info:
        main.main()

    data = json.loads(capsys.readouterr().out)
    assert exit_info.value.code == expected_cli_exit
    assert calls == [["stub-flutter", "analyze", str(source.relative_to(tmp_path))]]
    assert len(data["failures"]) == expected_failures
    assert len(data["violations"]) == expected_findings
    if expected_findings:
        assert data["violations"][0]["file_path"].replace("\\", "/") == "lib/changed file.dart"
        assert "unused_local_variable" in data["violations"][0]["message"]


def test_flutter_tool_failure_is_not_cached_as_clean(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "lib" / "changed.dart"
    source.parent.mkdir(parents=True)
    source.write_text("void main() {}\n", encoding="utf-8")
    (tmp_path / "pubspec.yaml").write_text("name: flutter_fixture\n", encoding="utf-8")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"flutter_analyze": {"enabled": True}}), encoding="utf-8")
    output = tmp_path / "reports"
    calls = []

    def failed_stub(_rule: FlutterAnalyzeRule, command: list[str], _cwd: Path | None = None, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1, stdout="tool failed", stderr="")

    monkeypatch.setattr(FlutterAnalyzeRule, "_is_flutter_project", lambda _self: True)
    monkeypatch.setattr(FlutterAnalyzeRule, "_get_flutter_command", lambda _self: ["stub-flutter"])
    monkeypatch.setattr(FlutterAnalyzeRule, "_run_subprocess", failed_stub)
    argv = [
        "main.py", "--language", "flutter", "--path", str(tmp_path),
        "--rules", str(rules), "--format", "json", "--file", str(source),
        "--output", str(output),
    ]

    for _ in range(2):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exit_info:
            main.main()
        assert exit_info.value.code == 1
        data = json.loads(capsys.readouterr().out)
        assert len(data["failures"]) == 1
        assert not data["violations"]

    assert len(calls) == 2
    assert not (output / "_violations_cache.db").exists()
