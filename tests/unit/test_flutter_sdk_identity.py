"""Exercise SDK lookup with temporary installations and no tool execution."""

import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from config import Config
from flutter_sdk_identity import capture_flutter_sdk_identity
from logger import Logger
from rules.context import RuleContext, ToolPathResolver
from rules.dart_analyze import DartAnalyzeRule
from rules.dart_code_linter import DartCodeLinterRule
from tests.flutter_sdk_fixtures import (
    DART_BINARY,
    FLUTTER_LAUNCHER,
    FLUTTER_VERSION,
    FRAMEWORK_REVISION,
    FVM_BINARY,
    NATIVE_STUB,
)
from tests.flutter_sdk_fixtures import link_fixture as _link
from tests.flutter_sdk_fixtures import make_dart_sdk as _dart_sdk
from tests.flutter_sdk_fixtures import make_flutter_sdk as _flutter_sdk
from tests.flutter_sdk_fixtures import pin_flutter as _pin
from tests.flutter_sdk_fixtures import unlink_fixture_directory as _unlink_directory
from tests.flutter_sdk_fixtures import write_fixture as _write


def _package(directory: Path) -> Path:
    _write(directory / "pubspec.yaml", "name: example\ndependencies:\n  flutter:\n    sdk: flutter\n")
    return directory


def _capture(project: Path, settings: Mock, *enabled_rules: str) -> str | None:
    rules = _write(project / "rules.json", json.dumps({name: {"enabled": True} for name in enabled_rules}))
    logger = Logger(quiet=True)
    tools = ToolPathResolver(project, "flutter", logger, lambda: settings, project)
    return capture_flutter_sdk_identity(Config(str(rules), logger), tools)


def test_direct_flutter_and_separate_dart_are_stable(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    flutter = _flutter_sdk(tmp_path / "flutter")
    dart = _dart_sdk(tmp_path / "standalone-dart")
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (dart.parent, flutter / "bin"))))

    first = _capture(project, isolated_sdk_lookup, "flutter_analyze", "dart_analyze")
    assert first is not None
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze", "dart_analyze") == first
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") != first
    isolated_sdk_lookup.get_path.assert_not_called()


def test_dart_launcher_in_flutter_uses_bundled_sdk(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    flutter = _flutter_sdk(tmp_path / "flutter")
    monkeypatch.setenv("PATH", str(flutter / "bin"))
    first = _capture(project, isolated_sdk_lookup, "dart_code_linter")
    assert first is not None

    (flutter / "bin/cache/dart-sdk/bin" / DART_BINARY).write_bytes(NATIVE_STUB + b" changed")
    assert _capture(project, isolated_sdk_lookup, "dart_code_linter") not in (first, None)


@pytest.mark.parametrize("filename", [".fvmrc", ".fvm/fvm_config.json"])
def test_pinned_fvm_resolves_inherited_selector(tmp_path, monkeypatch, isolated_sdk_lookup, filename):
    workspace = tmp_path / "workspace"
    project = _package(workspace / "packages/app")
    key = "flutter" if filename == ".fvmrc" else "flutterSdkVersion"
    _write(workspace / filename, json.dumps({key: FLUTTER_VERSION}))
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    _flutter_sdk(tmp_path / "fvm-cache/versions" / FLUTTER_VERSION)

    first = _capture(project, isolated_sdk_lookup, "flutter_analyze", "dart_analyze")
    assert first is not None
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze", "dart_analyze") == first
    isolated_sdk_lookup.get_path.assert_not_called()


def test_missing_fvm_falls_back_to_direct_and_records_selectors(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "workspace/app")
    dart = _dart_sdk(tmp_path / "dart")
    monkeypatch.setenv("PATH", str(dart.parent))
    initial = _capture(project, isolated_sdk_lookup, "dart_analyze")
    assert initial is not None

    selector = _pin(project.parent)
    fallback = _capture(project, isolated_sdk_lookup, "dart_analyze")
    assert fallback not in (initial, None)
    selector.unlink()
    assert _capture(project, isolated_sdk_lookup, "dart_analyze") == initial


def test_dart_rules_choose_selectors_from_their_actual_working_directory(tmp_path, monkeypatch, isolated_sdk_lookup):
    package = _package(tmp_path / "package")
    base = package / "lib/nested"
    base.mkdir(parents=True)
    dart = _dart_sdk(tmp_path / "dart")
    fvm = _write(dart.parent / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(dart.parent))
    _flutter_sdk(tmp_path / "fvm-cache/versions" / FLUTTER_VERSION)
    _pin(base)

    ctx = RuleContext({}, base_path=base, logger=Logger(quiet=True), language="flutter")
    dart_analyze_command = DartAnalyzeRule(ctx)._get_dart_command()
    assert [Path(dart_analyze_command[0]), *dart_analyze_command[1:]] == [fvm, "dart"]
    assert list(map(Path, DartCodeLinterRule(ctx)._get_dart_command())) == [dart]
    first = _capture(base, isolated_sdk_lookup, "dart_analyze", "dart_code_linter")
    assert first is not None
    dart.write_bytes(NATIVE_STUB + b" changed")
    assert _capture(base, isolated_sdk_lookup, "dart_analyze", "dart_code_linter") not in (None, first)


def test_fvm_cache_path_and_link_must_agree(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    cache = tmp_path / "project-sdk-cache"
    _pin(project, cachePath=str(cache))
    first_sdk = _flutter_sdk(cache / "versions" / FLUTTER_VERSION)
    second_sdk = _flutter_sdk(tmp_path / "alternate" / FLUTTER_VERSION)
    link = project / ".fvm/flutter_sdk"
    _link(link, first_sdk)
    first = _capture(project, isolated_sdk_lookup, "flutter_analyze")
    assert first is not None

    _unlink_directory(link)
    _link(link, second_sdk)
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is None

    second_cache = tmp_path / "new-cache"
    _link(second_cache / "versions" / FLUTTER_VERSION, second_sdk)
    _pin(project, cachePath=str(second_cache))
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") not in (first, None)


def test_fvm_detects_installation_retargeting_with_the_same_pin(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    pin = _pin(project)
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    before = _flutter_sdk(tmp_path / "first")
    after = _flutter_sdk(tmp_path / "second")
    installed = tmp_path / "fvm-cache/versions" / FLUTTER_VERSION
    _link(installed, before)
    _link(project / ".fvm/flutter_sdk", installed)
    original_pin = pin.read_bytes()
    first = _capture(project, isolated_sdk_lookup, "flutter_analyze")
    assert first is not None

    _unlink_directory(installed)
    _link(installed, after)
    assert pin.read_bytes() == original_pin
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") not in (first, None)


def test_fvm_resolves_each_package_in_a_rootless_workspace(tmp_path, monkeypatch, isolated_sdk_lookup):
    workspace = tmp_path / "workspace"
    first = _package(workspace / "packages/one")
    _package(workspace / "packages/two")
    _pin(workspace)
    local_pin = _pin(first, "3.46.0")
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    versions = tmp_path / "fvm-cache/versions"
    _flutter_sdk(versions / FLUTTER_VERSION)
    assert _capture(workspace, isolated_sdk_lookup, "flutter_analyze") is None

    _flutter_sdk(versions / "3.46.0", "3.46.0")
    multiple_packages = _capture(workspace, isolated_sdk_lookup, "flutter_analyze")
    assert multiple_packages is not None
    local_pin.unlink()
    inherited = _capture(workspace, isolated_sdk_lookup, "flutter_analyze")
    assert inherited not in (multiple_packages, None)
    fvm.write_bytes(NATIVE_STUB + b" new FVM")
    assert _capture(workspace, isolated_sdk_lookup, "flutter_analyze") not in (inherited, None)


def test_fvm_resolves_the_legacy_environment_cache_root(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    _pin(project)
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    monkeypatch.delenv("FVM_CACHE_PATH")
    legacy_home = tmp_path / "legacy-home"
    monkeypatch.setenv("FVM_HOME", str(legacy_home))
    _flutter_sdk(legacy_home / "versions" / FLUTTER_VERSION)
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is not None


def test_direct_path_order_changes_even_for_identical_sdk_bytes(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    one = _dart_sdk(tmp_path / "one").parent
    two = _dart_sdk(tmp_path / "two").parent
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (one, two))))
    first = _capture(project, isolated_sdk_lookup, "dart_analyze")
    assert first is not None

    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (two, one))))
    assert _capture(project, isolated_sdk_lookup, "dart_analyze") not in (first, None)


@pytest.mark.parametrize("relative", [
    f"bin/{FLUTTER_LAUNCHER}", "bin/cache/flutter_tools.snapshot",
    "bin/cache/flutter.version.json", f"bin/cache/dart-sdk/bin/{DART_BINARY}",
    "bin/cache/dart-sdk/revision",
])
def test_in_place_sdk_change_is_detected(tmp_path, monkeypatch, isolated_sdk_lookup, relative):
    project = _package(tmp_path / "project")
    flutter = _flutter_sdk(tmp_path / "flutter")
    monkeypatch.setenv("PATH", str(flutter / "bin"))
    first = _capture(project, isolated_sdk_lookup, "flutter_analyze")
    assert first is not None

    path = flutter / relative
    previous = path.stat()
    data = path.read_bytes()
    path.write_bytes(data.replace(b"1", b"3", 1) if relative.endswith(".json") else data + b"5")
    os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") not in (first, None)


@pytest.mark.parametrize("bad_input", [
    "pin", "legacy", "ignored_legacy", "missing_sdk", "fvm_shim", "shim_sidecar", "version",
])
def test_uncertain_fvm_selection_is_unavailable(tmp_path, monkeypatch, isolated_sdk_lookup, bad_input):
    project = _package(tmp_path / "project")
    pin = _pin(project)
    fvm = _write(tmp_path / "launchers" / FVM_BINARY, NATIVE_STUB, executable=True)
    monkeypatch.setenv("PATH", str(fvm.parent))
    if bad_input != "missing_sdk":
        _flutter_sdk(tmp_path / "fvm-cache/versions" / FLUTTER_VERSION,
                     "3.21.7" if bad_input == "version" else FLUTTER_VERSION)
    if bad_input == "pin":
        pin.write_text('{"flutter":"3.47.4","flutter":"3.21.7"}', encoding="utf-8")
    if bad_input == "legacy":
        _write(project / ".fvm/fvm_config.json", '{"flutterSdkVersion":"3.21.7"}')
    if bad_input == "ignored_legacy":
        pin.write_text("{}", encoding="utf-8")
        _write(project / ".fvm/fvm_config.json", json.dumps({"flutterSdkVersion": FLUTTER_VERSION}))
    if bad_input == "fvm_shim":
        fvm.write_text("redirect to an unknown FVM executable", encoding="utf-8")
    if bad_input == "shim_sidecar":
        _write(fvm.with_suffix(".shim"), "redirect to another file")

    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is None


def test_missing_direct_tool_never_prompts(tmp_path, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    assert _capture(project, isolated_sdk_lookup, "dart_code_linter") is None
    assert _capture(project, isolated_sdk_lookup, "max_lines_per_file") is not None
    isolated_sdk_lookup.prompt_and_save.assert_not_called()


def test_configured_dart_sdk_is_resolved_without_prompting(tmp_path, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    dart = _dart_sdk(project / "configured-sdk")
    isolated_sdk_lookup.get_path.return_value = str(dart.relative_to(project))
    assert _capture(project, isolated_sdk_lookup, "dart_analyze") is not None
    isolated_sdk_lookup.prompt_and_save.assert_not_called()


@pytest.mark.parametrize("missing", ["version", f"bin/{DART_BINARY}"])
def test_incomplete_dart_sdk_cannot_be_identified(tmp_path, monkeypatch, isolated_sdk_lookup, missing):
    project = _package(tmp_path / "project")
    dart = _dart_sdk(tmp_path / "dart")
    monkeypatch.setenv("PATH", str(dart.parent))
    (dart.parent.parent / missing).unlink()
    assert _capture(project, isolated_sdk_lookup, "dart_analyze") is None


def test_stale_flutter_version_metadata_cannot_identify_updated_checkout(tmp_path, monkeypatch, isolated_sdk_lookup):
    project = _package(tmp_path / "project")
    flutter = _flutter_sdk(tmp_path / "flutter")
    monkeypatch.setenv("PATH", str(flutter / "bin"))
    _write(flutter / ".git/HEAD", "ref: refs/heads/stable\n")
    refs = _write(flutter / ".git/packed-refs", f"{FRAMEWORK_REVISION} refs/heads/stable\n")
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is not None

    refs.write_text(f"{'3' * 40} refs/heads/stable\n", encoding="utf-8")
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is None


@pytest.mark.parametrize("invalid", ["wrapper", "missing_metadata", "bundled_dart_version"])
def test_unresolved_direct_flutter_is_unavailable(tmp_path, monkeypatch, isolated_sdk_lookup, invalid):
    project = _package(tmp_path / "project")
    flutter = _flutter_sdk(tmp_path / "flutter")
    monkeypatch.setenv("PATH", str(flutter / "bin"))
    if invalid == "wrapper":
        (flutter / "bin" / FLUTTER_LAUNCHER).write_text("unknown wrapper", encoding="utf-8")
    if invalid == "missing_metadata":
        (flutter / "bin/cache/flutter.version.json").unlink()
    if invalid == "bundled_dart_version":
        (flutter / "bin/cache/dart-sdk/version").write_text("3.13.4", encoding="utf-8")
    assert _capture(project, isolated_sdk_lookup, "flutter_analyze") is None
