"""Check real CLI logging and the Watcher's retained Markdown timing excerpts."""

import csv
import json
import os
import re
import subprocess
import sys
from functools import partial
from pathlib import Path
from time import sleep
from typing import Literal
from unittest.mock import patch

import pytest

from git_changes import CHANGED_SINCE_ENV
from rules.dart_code_linter import DartCodeLinterRule
from tests.dart_code_linter_fixtures import (
    FIRST,
    GENERATED,
    LINTER_VERSION,
    SECOND,
    prepare_native_package,
)
from tests.flutter_sdk_fixtures import make_dart_sdk, write_fixture
from tests.integration.conftest import HIT_MARKER, PACKAGE_MAP, GitCheckout
from tests.watcher_trace_fixtures import capture_watcher_trace
from tests.watcher_trace_fixtures import watcher_source as watcher_source

ANALYZER = Path(__file__).resolve().parents[2]
COMMAND_LIMIT_SECONDS = 45
STUB_PAUSE_SECONDS = 0.4
NEIGHBOR = "lib/one/neighbor.dart"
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
    write_fixture(git_checkout.root / NEIGHBOR, "int neighbor(int x, int y) => x > 0 && y > 0 ? x : y;\n")
    write_fixture(git_checkout.root / SECOND, "int second(int x) => x;\n")
    return make_dart_sdk(tmp_path / "dart-sdk")


def _edit_files(checkout: GitCheckout, *paths: str) -> None:
    checkout.run("add", ".")
    checkout.run("commit", "-qm", "base")
    for path in paths:
        file = checkout.root / path
        before = file.read_text(encoding="utf-8") if file.is_file() else "int added = 0;\n"
        write_fixture(file, before + "// test change\n")


def _stub_linter(
    command: list[str], cwd: Path, *, fallback: bool = False, pause: bool = False,
) -> subprocess.CompletedProcess[str]:
    assert (cwd / "pubspec.yaml").is_file()
    assert "dart_code_linter:metrics" in command
    report_arg = next(part for part in command if part.startswith("--json-path="))
    report = Path(report_arg.removeprefix("--json-path=")).with_suffix(".json")
    if pause:
        sleep(STUB_PAUSE_SECONDS)
    if fallback and command[-1] != "lib":
        report.touch()
    else:
        records = [{"path": SECOND}] if command[-1] == "lib/two/nested" else [
            {"path": file, "fileMetrics": [{"metricsId": "cyclomatic-complexity", "value": 9}]}
            for file in (FIRST, NEIGHBOR)
        ]
        report.write_text(json.dumps({"records": records}), encoding="utf-8")
    return subprocess.CompletedProcess(command, 0, "", "")


def run_stub_cli(*, fallback: bool) -> None:
    """Child entry point that substitutes only the external metrics invocation."""
    from main import main

    stub = partial(_stub_linter, fallback=fallback, pause=True)
    with patch.object(DartCodeLinterRule, "_run_subprocess", new=staticmethod(stub)):
        main()


def _path_with_sdk(dart: Path) -> str:
    return str(dart.parent) + os.pathsep + os.environ.get("PATH", "")


@pytest.mark.parametrize("mode", ["changed-text", "changed-json", "file-text", "file-json", "split-text"])
def test_cli_batch_logging_and_quiet_output(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], mode: str,
) -> None:
    from main import main

    scope, output_format = mode.split("-")
    edited = (FIRST, GENERATED, SECOND) if scope == "split" else (FIRST, GENERATED)
    _edit_files(git_checkout, *edited)
    if scope == "split":
        monkeypatch.setattr(DartCodeLinterRule, "_file_commands", staticmethod(
            lambda command, paths: [[*command, path] for path in paths],
        ))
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
    targets = ["lib/one", "lib/two/nested"] if scope == "split" else ["lib/one"]
    assert [call.args[0][-1] for call in linter.call_args_list] == targets
    output = capsys.readouterr()
    assert not output.err
    if mode == "changed-text":
        assert "start batch=1/1 selected=1 fallback=no package=. targets=1 [lib/one]" in output.out
        assert re.search(r"done batch=1/1 selected=1 fallback=no elapsed=[\d.]+s "
                         r"exit=0 report_files=2 package=\. targets=1 \[lib/one\]", output.out)
        assert "Dart Code Linter found 1 metric violation(s)" in output.out
    elif mode == "split-text":
        completion = [line for line in output.out.splitlines() if line.startswith("Dart Code Linter done batch=")]
        assert len(completion) == 2
        for index, (line, count, target) in enumerate(zip(completion, (2, 1), targets, strict=True), 1):
            assert f"done batch={index}/2 selected=2 fallback=no elapsed=" in line
            assert f"exit=0 report_files={count} package=. targets=1 [{target}]" in line
        assert "Dart Code Linter found 1 metric violation(s)" in output.out
    elif output_format == "json":
        findings = json.loads(output.out)["violations"]
        assert [(item["file_path"].replace("\\", "/"), item["severity"]) for item in findings] == [(FIRST, "ERROR")]
        assert findings[0]["message"] == "cyclomatic-complexity = 9.0 >= 3.0 (threshold) in file"
    else:
        assert output.out == ""


def test_cached_cli_result_has_no_batch_output(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from main import main

    write_fixture(git_checkout.root / PACKAGE_MAP, '{"configVersion": 2, "packages": []}')
    _edit_files(git_checkout, FIRST)
    monkeypatch.setattr(sys, "argv", ["main.py", *cli_args, "--only-changed"])
    monkeypatch.setenv("PATH", _path_with_sdk(stub_sdk))
    with patch.object(DartCodeLinterRule, "_run_subprocess", side_effect=_stub_linter) as linter:
        with pytest.raises(SystemExit) as fresh_exit:
            main()
        assert fresh_exit.value.code == 1
        assert "report_files=2" in capsys.readouterr().out

        with pytest.raises(SystemExit) as cached_exit:
            main()
        assert cached_exit.value.code == 1
        linter.assert_called_once()

    output = capsys.readouterr()
    assert HIT_MARKER in output.err
    assert "batch=" not in output.out


def _capture_trace(
    checkout: GitCheckout, cli_args: list[str], dart: Path, *, stub_mode: Literal["scoped", "fallback"] | None = None,
) -> str:
    entry_point = [str(ANALYZER / "main.py")]
    if stub_mode is not None:
        entry_point = [
            "-c", "from tests.integration.test_dart_code_linter_trace import run_stub_cli; "
            f"run_stub_cli(fallback={stub_mode == 'fallback'})",
        ]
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
@pytest.mark.parametrize("native", [True, False], ids=["native", "stub"])
def test_watcher_trace_keeps_narrow_report_count(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path, tmp_path: Path, *, native: bool,
) -> None:
    dart = Path(prepare_native_package(git_checkout.root)) if native else stub_sdk
    _edit_files(git_checkout, FIRST, GENERATED)

    trace = _capture_trace(git_checkout, cli_args, dart, stub_mode=None if native else "scoped")

    assert re.search(r"done batch=1/1 selected=1 fallback=no elapsed=\d+\.\d+s exit=\d report_files=2 package=\. "
                     r"targets=1 \[lib/one\]`", trace)
    assert "fallback=yes" not in trace
    with (tmp_path / "reports" / "dart_code_linter.csv").open(encoding="utf-8", newline="") as report:
        assert [row["file_path"].replace("\\", "/") for row in csv.DictReader(report)] == [FIRST]


@pytest.mark.usefixtures("watcher_source")
def test_watcher_trace_keeps_long_target_preview_and_fallback(
    git_checkout: GitCheckout, cli_args: list[str], stub_sdk: Path,
) -> None:
    _edit_files(git_checkout, FIRST, GENERATED, *(f"{target}/part.dart" for target in LONG_TARGETS))

    trace = _capture_trace(git_checkout, cli_args, stub_sdk, stub_mode="fallback")

    selected_count = len(LONG_TARGETS) + 1
    for fallback, count, preview in [
        ("no", "unavailable", r"targets=9 \[lib/one, lib/target_00_.*\.\.\.\]"),
        ("yes", "2", r"targets=1 \[lib\]"),
    ]:
        fields = fr"batch=1/1 selected={selected_count} fallback={fallback}"
        wait = re.search(fr"before `Dart Code Linter done {fields} elapsed=(\d+\.\d+)s "
                         fr"exit=0 report_files={count} package=\. {preview}` "
                         fr"\(after `Dart Code Linter start {fields} package=\. {preview}`\)", trace)
        assert wait is not None, trace
        assert float(wait[1]) >= STUB_PAUSE_SECONDS
