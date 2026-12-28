"""Verify cache age and Flutter input invalidation through the CLI."""

import os
from pathlib import Path

import pytest

from tests.flutter_sdk_fixtures import (
    DART_BINARY,
    FLUTTER_LAUNCHER,
    FLUTTER_VERSION,
    NATIVE_STUB,
    link_fixture,
    make_dart_sdk,
    make_flutter_sdk,
    pin_flutter,
    unlink_fixture_directory,
    write_fixture,
)
from tests.integration.conftest import (
    CACHE_NAME,
    CHANGED,
    CHANGED_DART,
    CLEAN_DART,
    LONG_AGE,
    PACKAGE_MAP,
    FlutterCacheProject,
)


@pytest.mark.parametrize("flutter_cache_project", ["direct", "fvm"], indirect=True)
def test_cache_age_trials_use_independent_seed_copies(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    prime = project.run(*CHANGED)
    assert prime.exit_code == 0 and not prime.hit
    if (project.root / ".fvmrc").exists():
        assert [command[1] for command in prime.commands] == ["dart", "flutter"]
    else:
        assert all(Path(command[0]).parent == project.sdk / "bin" for command in prime.commands)

    project.assert_hit(*CHANGED, output=project.clone_at_age("recent", 5))
    project.assert_fresh(*CHANGED, output=project.clone_at_age("480-default", 480))
    project.assert_hit(*CHANGED, *LONG_AGE, output=project.clone_at_age("480-long", 480))
    project.assert_fresh(*CHANGED, output=project.clone_at_age("721-default", 721))
    project.assert_fresh(*CHANGED, *LONG_AGE, output=project.clone_at_age("721-long", 721))


@pytest.mark.parametrize("change", [
    "flutter-switch", "dart-switch", "flutter-update", "dart-update", "missing-launcher", "unknown-sdk",
])
def test_direct_sdk_changes_invalidate_aged_hit(flutter_cache_project: FlutterCacheProject, change: str) -> None:
    project = flutter_cache_project
    if change == "flutter-switch":
        dart = make_dart_sdk(project.tmp_path / "standalone-dart")
        project.monkeypatch.setenv("PATH", str(dart.parent), prepend=os.pathsep)
    output = project.proven_aged_hit()
    if change == "flutter-switch":
        replacement = make_flutter_sdk(project.tmp_path / "another-sdk")
        project.monkeypatch.setenv("PATH", os.pathsep.join(map(str, (
            dart.parent, replacement / "bin", project.checkout.git.parent,
        ))))
    elif change == "dart-switch":
        dart = make_dart_sdk(project.tmp_path / "standalone-dart")
        project.monkeypatch.setenv("PATH", str(dart.parent), prepend=os.pathsep)
    elif change == "flutter-update":
        write_fixture(project.sdk / "bin/cache/flutter_tools.snapshot", "updated analysis snapshot")
    elif change == "dart-update":
        write_fixture(project.sdk / "bin/cache/dart-sdk/bin" / DART_BINARY, NATIVE_STUB + b" updated", executable=True)
    elif change == "missing-launcher":
        (project.sdk / "bin" / FLUTTER_LAUNCHER).unlink()
        for _ in range(2):
            run = project.run(*CHANGED, *LONG_AGE, output=output)
            assert run.exit_code == 1 and not run.hit and run.commands
            assert "Flutter executable not found" in run.report["failures"][0]["message"]
        return
    else:
        write_fixture(project.sdk / "bin" / FLUTTER_LAUNCHER, "unresolved wrapper", executable=True)

    project.assert_fresh(*CHANGED, *LONG_AGE, output=output)
    if change == "unknown-sdk":
        project.assert_fresh(*CHANGED, *LONG_AGE, output=output)


@pytest.mark.parametrize("flutter_cache_project", ["fvm"], indirect=True)
@pytest.mark.parametrize("change", ["edit", "remove", "retarget", "conflict"])
def test_fvm_selector_and_sdk_link_invalidate_aged_hit(
    flutter_cache_project: FlutterCacheProject, change: str,
) -> None:
    project = flutter_cache_project
    link = project.root / ".fvm/flutter_sdk"
    if change == "retarget":
        original_sdk = project.tmp_path / "original-sdk"
        project.sdk.rename(original_sdk)
        link_fixture(project.sdk, original_sdk)
    if change in {"retarget", "conflict"}:
        link_fixture(link, project.sdk)
    output = project.proven_aged_hit()
    if change == "edit":
        pin_flutter(project.root, FLUTTER_VERSION, cachePath=str(project.sdk.parent.parent), runPubGet="false")
    elif change == "remove":
        (project.root / ".fvmrc").unlink()
    elif change in {"retarget", "conflict"}:
        replacement = make_flutter_sdk(project.tmp_path / "another-sdk")
        replaced_link = project.sdk if change == "retarget" else link
        unlink_fixture_directory(replaced_link)
        link_fixture(replaced_link, replacement)
    project.assert_fresh(*CHANGED, *LONG_AGE, output=output)
    if change == "retarget":
        project.assert_hit(*CHANGED, output=output)


@pytest.mark.parametrize("layout", ["child-of-package", "rootless-packages"])
def test_package_configuration_outside_requested_dart_path_invalidates(
    flutter_cache_project: FlutterCacheProject, layout: str,
) -> None:
    project = flutter_cache_project
    if layout == "child-of-package":
        base = project.root / "lib"
        lock = project.root / "pubspec.lock"
    else:
        package = project.root / "first"
        package.mkdir()
        for name in ("lib", "config", ".dart_tool", "pubspec.yaml", "pubspec.lock", "analysis_options.yaml"):
            (project.root / name).rename(package / name)
        other = project.root / "second"
        write_fixture(other / "pubspec.yaml", "name: second\n")
        write_fixture(other / PACKAGE_MAP, '{"configVersion": 2, "packages": []}')
        write_fixture(other / "lib/unchanged.dart", "void main() {}\n")
        lock = write_fixture(other / "pubspec.lock", "packages: {}\n")
        project.checkout.run("add", ".")
        project.checkout.run("commit", "-qm", "set up packages")
        write_fixture(package / CHANGED_DART, "void main() {}\n")
        base = project.root

    project.assert_fresh(*CHANGED, base=base)
    output = project.clone_at_age("480-minute-trial", 480)
    project.assert_hit(*CHANGED, *LONG_AGE, output=output, base=base)
    write_fixture(lock, "packages: {}\n# lock updated\n")
    project.assert_fresh(*CHANGED, *LONG_AGE, output=output, base=base)


@pytest.mark.parametrize("required", [PACKAGE_MAP, "config/relative.yaml", "lib/shared_options.yaml"])
def test_missing_required_flutter_inputs_cannot_seed_a_cache(
    flutter_cache_project: FlutterCacheProject, required: str,
) -> None:
    project = flutter_cache_project
    target = project.root / required
    original = target.read_bytes()
    target.unlink()
    for _ in range(2):
        project.assert_fresh(*CHANGED, *LONG_AGE)
        assert not (project.output / CACHE_NAME).exists()
    write_fixture(target, original)
    project.assert_fresh(*CHANGED)
    project.assert_hit(*CHANGED)


@pytest.mark.parametrize(("path", "replacement", "absent_first"), [
    ("pubspec.yaml", "description: changed\n", False),
    ("pubspec.yaml", None, False),
    ("pubspec.lock", "packages: {}\n# new lock\n", False),
    ("pubspec.lock", None, False),
    ("pubspec.lock", "packages: {}\n", True),
    ("pubspec_overrides.yaml", "dependency_overrides: {}\n# override\n", False),
    ("pubspec_overrides.yaml", None, False),
    ("pubspec_overrides.yaml", "dependency_overrides: {}\n", True),
    (PACKAGE_MAP, '{"configVersion":2,"packages":[{"name":"example","rootUri":"../","packageUri":"lib/",'
     '"languageVersion":"3.9"}]}', False),
    (PACKAGE_MAP, None, False),
    (PACKAGE_MAP, '{"configVersion":99,"packages":[]}', False),
    ("analysis_options.yaml", "analyzer: {}\n", False),
    ("analysis_options.yaml", None, False),
    ("analysis_options.yaml", "include: config/relative.yaml\n", True),
    ("lib/nested/analysis_options.yaml", "analyzer: {}\n", True),
    ("lib/nested/.dart_tool/package_config.json",
     '{"configVersion":2,"packages":[{"name":"example","rootUri":"../../../","packageUri":"lib/"}]}', True),
    ("config/relative.yaml", "include: package:example/shared_options.yaml\n# relative include changed\n", False),
    ("config/relative.yaml", None, False),
    ("lib/shared_options.yaml", "analyzer:\n  errors:\n    unused_local_variable: warning\n", False),
    ("lib/shared_options.yaml", None, False),
    ("lib/shared_options.yaml", "include: ../analysis_options.yaml\n", False),
    (".fvmrc", '{"flutter":"stable"}', True),
], ids=[
    "manifest-edit", "manifest-remove", "lock-edit", "lock-remove", "lock-add",
    "overrides-edit", "overrides-remove", "overrides-add", "map-edit", "map-remove", "map-malformed",
    "options-edit", "options-remove", "options-add", "nested-options-add", "nested-map-add",
    "relative-include-edit", "relative-include-remove", "package-include-edit", "package-include-remove",
    "include-cycle", "selector-add",
])
def test_flutter_configuration_invalidates_aged_result(
    flutter_cache_project: FlutterCacheProject, path: str, replacement: str | None, absent_first: bool,
) -> None:
    project = flutter_cache_project
    target = project.root / path
    if absent_first:
        target.unlink(missing_ok=True)
    output = project.proven_aged_hit()

    if replacement is None:
        target.unlink()
    else:
        write_fixture(target, replacement)
    project.assert_fresh(*CHANGED, *LONG_AGE, output=output)


@pytest.mark.parametrize("operation", ["edit", "touch", "restored-time", "backdated-add", "delete"])
def test_source_outside_cache_scope_still_invalidates(
    flutter_cache_project: FlutterCacheProject, operation: str,
) -> None:
    project = flutter_cache_project
    source = project.root / CLEAN_DART
    previous = source.stat()
    assert previous.st_mtime_ns < (project.root / CHANGED_DART).stat().st_mtime_ns
    output = project.proven_aged_hit()

    if operation in {"edit", "restored-time"}:
        source.write_bytes(source.read_bytes().replace(b"main", b"test"))
    if operation in {"edit", "touch", "restored-time"}:
        delta = 0 if operation == "restored-time" else 10_000_000_000
        os.utime(source, ns=(previous.st_atime_ns, previous.st_mtime_ns + delta))
    elif operation == "backdated-add":
        added = write_fixture(project.root / "lib/backdated.dart", "void main() {}\n")
        os.utime(added, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    elif operation == "delete":
        source.unlink()
    project.assert_fresh("--file", str(project.root / CHANGED_DART), *LONG_AGE, output=output)
