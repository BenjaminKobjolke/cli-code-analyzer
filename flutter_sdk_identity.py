"""Capture the Flutter and Dart SDKs selected by enabled analyzers."""

import hashlib
import json
from collections.abc import Iterator
from configparser import Error as SettingsError
from pathlib import Path

import yaml

from config import Config
from rules.context import ToolPathResolver
from rules.dart_analyze import DartAnalyzeRule
from rules.dart_code_linter import DartCodeLinterRule
from rules.dart_crap_score import DartCrapScoreRule
from rules.dart_sdk_files import (
    capture_direct_sdk,
    capture_flutter_sdk,
    flutter_launcher_name,
)
from rules.dart_sdk_selection import SdkCommand, SdkTool, resolve_sdk_command
from rules.dart_test_coverage import DartTestCoverageRule
from rules.dart_utils import dart_analysis_package_roots, has_flutter_dependency
from rules.flutter_analyze import FlutterAnalyzeRule
from rules.fvm_sdk import capture_fvm_selection
from rules.sdk_fingerprint import SdkFingerprint


def capture_flutter_sdk_identity(config: Config, tools: ToolPathResolver) -> str | None:
    """Fingerprint resolved SDK inputs, or withhold reuse when identity is uncertain."""
    if tools.base_path is None:
        return None
    evidence = SdkFingerprint()
    selections = []
    try:
        base = tools.base_path.resolve(strict=True)
        for working_dir, tool in _sdk_requests(base, config):
            command = resolve_sdk_command(tool, working_dir, tools, allow_prompt=False)
            if command is None:
                return None
            _capture_installation(working_dir, command, evidence)
            selections.append((working_dir.as_posix(), tool.value, command.launcher.as_posix(), command.uses_fvm))
    except (OSError, RuntimeError, TypeError, ValueError, SettingsError, yaml.YAMLError):
        return None
    encoded = json.dumps((selections, evidence.digest()), separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _sdk_requests(base: Path, config: Config) -> Iterator[tuple[Path, SdkTool]]:
    requests: set[tuple[Path, SdkTool]] = set()
    if config.is_rule_enabled(DartAnalyzeRule.rule_name):
        requests.add((base, SdkTool.DART))
    linter = config.is_rule_enabled(DartCodeLinterRule.rule_name)
    flutter = config.is_rule_enabled(FlutterAnalyzeRule.rule_name)
    crap_score = config.is_rule_enabled(DartCrapScoreRule.rule_name)
    runs_tests = any(
        config.is_rule_enabled(name) and config.get_rule(name).get("run_tests", True)
        for name in (DartTestCoverageRule.rule_name, DartCrapScoreRule.rule_name)
    )
    if linter or flutter or crap_score or runs_tests:
        packages = dart_analysis_package_roots(base)
        if linter:
            requests.update((directory, SdkTool.DART) for directory in packages or [base])
        if crap_score:
            requests.update((directory, SdkTool.DART) for directory in packages)
        for directory in packages:
            if runs_tests or (flutter and has_flutter_dependency(directory)):
                requests.add((directory, SdkTool.FLUTTER))
    yield from sorted(requests)


def _capture_installation(working_dir: Path, command: SdkCommand, evidence: SdkFingerprint) -> None:
    fvm = capture_fvm_selection(working_dir, evidence, command.launcher if command.uses_fvm else None)
    if fvm is None:
        capture_direct_sdk(command.tool, command.launcher, evidence)
        return
    launcher = fvm.root / "bin" / flutter_launcher_name(command.tool)
    installed = capture_flutter_sdk(command.tool, launcher, evidence, expected_root=fvm.root)
    if not fvm.matches(installed.version, installed.revision):
        raise ValueError("Installed Flutter SDK does not match the FVM pin")
