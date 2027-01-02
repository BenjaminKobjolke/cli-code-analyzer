"""Check real CLI logging and the Watcher's retained Markdown timing excerpts."""

import json
import os
import re
import subprocess
import sys
from functools import partial
from pathlib import Path
from time import sleep
from unittest.mock import patch

import pytest

from git_changes import CHANGED_SINCE_ENV
from rules.dart_code_linter import DartCodeLinterRule
from tests.dart_code_linter_fixtures import (
    FIRST,
    GENERATED,
    LINTER_VERSION,
    prepare_native_package,
)
from tests.flutter_sdk_fixtures import make_dart_sdk, write_fixture
from tests.integration.conftest import GitCheckout
from tests.watcher_trace_fixtures import capture_watcher_trace
from tests.watcher_trace_fixtures import watcher_source as watcher_source

ANALYZER = Path(__file__).resolve().parents[2]
COMMAND_LIMIT_SECONDS = 45
STUB_PAUSE_SECONDS = 0.4
OTHER = "lib/other.dart"
LONG_TARGETS = tuple(f"lib/target_{index:02d}_{'x' * 36}" for index in range(8))


@pytest.fixture(autouse=True)
def clear_changed_since(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CHANGED_SINCE_ENV, raising=False)


@pytest.fixture
def cli_args(tmp_path: Path, git_checkout: GitCheckout) -> list[str]:
    rules = write_fixture(tmp_path / "rules.json", json.dumps({
        "dart_code_linter": {"enabled": True, "metrics": {"cyclomatic-complexity": {"error": 3}}},
    }))
    return [
        "--language", "flutter", "--path", str(git_checkout.root), "--rules", str(rules),
        "--output", str(tmp_path / "reports"),
    ]


@pytest.fixture
def stub_sdk(tmp_path: Path, git_checkout: GitCheckout) -> Path:
    write_fixture(
        git_checkout.root / "pubspec.yaml",
        f"name: trace_fixture\ndev_dependencies:\n  dart_code_linter: {LINTER_VERSION}\n",
    )
    write_fixture(git_checkout.root / FIRST, "int first(int x) => x;\n")
    write_fixture(git_checkout.root / OTHER, "int other(int x) => x;\n")
    return make_dart_sdk(tmp_path / "dart-sdk")


def _edit_files(checkout: GitCheckout, *paths: str) -> None:
    checkout.run("add", ".")
    checkout.run("commit", "-qm", "base")
    for path in paths:
        file = checkout.root / path
        before = file.read_text(encoding="utf-8") if file.is_file() else "int added = 0;\n"
        write_fixture(file, before + "// test change\n")


def _stub_linter(command: list[str], cwd: Path, *, fallback: bool = False) -> subprocess.CompletedProcess[str]:
    assert (cwd / "pubspec.yaml").is_file()
    assert "dart_code_linter:metrics" in command
    report_arg = next(part for part in command if part.startswith("--json-path="))
    report = Path(report_arg.removeprefix("--json-path=")).with_suffix(".json")
    if fallback:
        sleep(STUB_PAUSE_SECONDS)
    if fallback and command[-1] != "lib":
        report.touch()
    else:
        report.write_text(json.dumps({"records": [
            {"path": file, "fileMetrics": [{"metricsId": "cyclomatic-complexity", "value": 9}]}
            for file in (FIRST, OTHER)
        ]}), encoding="utf-8")
    return subprocess.CompletedProcess(command, 0, "", "")


def run_fallback_cli() -> None:
    """Child entry point that substitutes only the external metrics invocation."""
    from main import main

    with patch.object(DartCodeLinterRule, "_run_subprocess", new=staticmethod(partial(_stub_linter, fallback=True))):
        main()


def _path_with_sdk(dart: Path) -> str:
    return str(dart.parent) + os.pathsep + os.environ.get("PATH", "")


@pytest.mark.parametrize("mode", ["changed-text", "changed-json", "file-text", "file-json"])
def test_cli_batch_logging_and_quiet_output(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], mode: str,
) -> None:
    from main import main

    _edit_files(git_checkout, FIRST, GENERATED)
    scope, output_format = mode.split("-")
    flags = ["--file", str(git_checkout.root / FIRST)] if scope == "file" else ["--only-changed"]
    args = ["main.py", *cli_args, *flags, "--format", output_format]
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setenv("PATH", _path_with_sdk(stub_sdk))
    with (
        patch.object(DartCodeLinterRule, "_run_subprocess", side_effect=_stub_linter) as linter,
        pytest.raises(SystemExit) as exit_info,
    ):
        main()

    assert exit_info.value.code == 1
    linter.assert_called_once()
    assert linter.call_args.args[0][-1] == "lib/one"
    output = capsys.readouterr()
    assert not output.err
    if mode == "changed-text":
        assert "start batch=1/1 selected=1 fallback=no package=. targets=1 [lib/one]" in output.out
        assert "done batch=1/1 selected=1 fallback=no elapsed=" in output.out
        assert "Dart Code Linter found 1 metric violation(s)" in output.out
    elif output_format == "json":
        findings = json.loads(output.out)["violations"]
        assert [(item["file_path"].replace("\\", "/"), item["severity"]) for item in findings] == [(FIRST, "ERROR")]
        assert findings[0]["message"] == "cyclomatic-complexity = 9.0 >= 3.0 (threshold) in file"
    else:
        assert output.out == ""


def _capture_trace(checkout: GitCheckout, cli_args: list[str], dart: Path, *, fallback: bool = False) -> str:
    entry_point = [str(ANALYZER / "main.py")]
    if fallback:
        entry_point = ["-c", "from tests.integration.test_dart_code_linter_trace import run_fallback_cli; run_fallback_cli()"]
    argv = [sys.executable, "-u", *entry_point, *cli_args, "--only-changed"]
    result = capture_watcher_trace(
        argv, checkout.root, COMMAND_LIMIT_SECONDS, env={"PATH": _path_with_sdk(dart)},
    )
    assert result.return_code == 1, (result.stdout, result.stderr)
    assert "Dart Code Linter found 1 metric violation(s)" in result.stdout, result.stdout
    assert "Tool execution failures" not in result.stdout
    trace = result.markdown
    for line in result.stdout.splitlines():
        if line.startswith("Dart Code Linter ") and " batch=" in line:
            assert len(line) <= result.excerpt_limit
            assert f"`{line}`" in trace
    return trace


@pytest.mark.usefixtures("watcher_source")
def test_watcher_trace_keeps_narrow_native_batch(git_checkout: GitCheckout, cli_args: list[str]) -> None:
    dart = prepare_native_package(git_checkout.root)
    _edit_files(git_checkout, FIRST, GENERATED)

    trace = _capture_trace(git_checkout, cli_args, Path(dart))

    assert re.search(r"done batch=1/1 selected=1 fallback=no elapsed=\d+\.\d+s exit=\d package=\. "
                     r"targets=1 \[lib/one\]`", trace)
    assert "fallback=yes" not in trace


@pytest.mark.usefixtures("watcher_source")
def test_watcher_trace_keeps_long_target_preview_and_fallback(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path,
) -> None:
    _edit_files(git_checkout, FIRST, GENERATED, *(f"{target}/part.dart" for target in LONG_TARGETS))

    trace = _capture_trace(git_checkout, cli_args, stub_sdk, fallback=True)

    selected_count = len(LONG_TARGETS) + 1
    for fallback, preview in [("no", r"targets=9 \[lib/one, lib/target_00_.*\.\.\.\]"), ("yes", r"targets=1 \[lib\]")]:
        fields = fr"batch=1/1 selected={selected_count} fallback={fallback}"
        wait = re.search(fr"before `Dart Code Linter done {fields} elapsed=(\d+\.\d+)s exit=0 package=\. {preview}` "
                         fr"\(after `Dart Code Linter start {fields} package=\. {preview}`\)", trace)
        assert wait is not None, trace
        assert float(wait[1]) >= STUB_PAUSE_SECONDS
