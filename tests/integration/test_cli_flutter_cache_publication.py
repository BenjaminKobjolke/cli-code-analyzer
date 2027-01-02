"""Verify cache metadata, scope and publication through the Flutter CLI."""

import json
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from analyzer_fingerprint import compute_analyzer_hash
from file_discovery import FileDiscovery
from git_changes import CHANGED_SINCE_ENV
from tests.flutter_sdk_fixtures import write_fixture
from tests.integration.conftest import (
    CACHE_NAME,
    CHANGED,
    CHANGED_DART,
    LONG_AGE,
    PACKAGE_MAP,
    FlutterCacheProject,
)
from violation_cache_metadata import CacheMetadata

EMPTY_BASELINE = '{"version": 1, "entries": []}\n'


@pytest.mark.parametrize(("key", "value"), [
    ("inputs_version", None), ("inputs_version", "99"), ("created_at", "invalid"),
    ("created_at", "2026-01-01T00:00:00"), ("source_hash", None), ("newest_mtime", "nan"),
    ("base_path", "somewhere else"), ("languages", "python"),
    ("flutter_package_hash", None), ("flutter_sdk_hash", None), ("baseline", None),
    ("scope", "{}"), ("scope", '"lib/changed file.dart"'),
    ("unknown_field", "1"), ("filter_mode", None), ("max_errors", None), ("result_sizes", None), ("row_counts", None),
])
def test_cli_rejects_bad_cache_metadata(
    flutter_cache_project: FlutterCacheProject, key: str, value: str | None,
) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    with closing(sqlite3.connect(output / CACHE_NAME)) as con, con:
        if value is None:
            con.execute("DELETE FROM cache_meta WHERE key = ?", (key,))
        else:
            con.execute("INSERT OR REPLACE INTO cache_meta VALUES (?, ?)", (key, value))
    project.assert_fresh(*CHANGED, *LONG_AGE, output=output)


def test_cli_rejects_future_timestamp(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    future = datetime.now(timezone.utc) + timedelta(days=1)
    with closing(sqlite3.connect(output / CACHE_NAME)) as con, con:
        con.execute("UPDATE cache_meta SET value = ? WHERE key = 'created_at'", (future.isoformat(),))
    project.assert_fresh(*CHANGED, *LONG_AGE, output=output)


@pytest.mark.parametrize("change", ["rules", "analyzer", "loglevel", "base", "languages"])
def test_common_cli_inputs_invalidate_aged_result(
    flutter_cache_project: FlutterCacheProject, change: str,
) -> None:
    project = flutter_cache_project
    test_analyzer = project.tmp_path / "test-analyzer"
    module = write_fixture(test_analyzer / "custom.py", "INITIAL = 1\n")
    if change == "analyzer":
        project.monkeypatch.setattr(
            "cache_inputs.compute_analyzer_hash", lambda _root: compute_analyzer_hash(test_analyzer),
        )
    output = project.proven_aged_hit()
    if change == "rules":
        project.rules.write_bytes(project.rules.read_bytes() + b"\n")
    elif change == "analyzer":
        module.write_text("INITIAL = 2\n", encoding="utf-8")
    args = ("--loglevel", "error") if change == "loglevel" else ()
    base = project.root / "lib" if change == "base" else None
    languages = "flutter,python" if change == "languages" else "flutter"
    project.assert_fresh(*CHANGED, *LONG_AGE, *args, output=output, base=base, languages=languages)


@pytest.mark.parametrize("query", ["changed", "file", "wider", "full", "build"])
def test_cache_coverage_across_cli_paths(flutter_cache_project: FlutterCacheProject, query: str) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    if query == "changed":
        project.assert_hit(*CHANGED, *LONG_AGE, output=output)
    elif query == "file":
        project.assert_hit("--file", str(project.root / CHANGED_DART), *LONG_AGE, output=output)
    elif query == "wider":
        project.monkeypatch.setenv(CHANGED_SINCE_ENV, project.base_commit)
        project.assert_fresh(*CHANGED, *LONG_AGE, output=output)
        project.monkeypatch.delenv(CHANGED_SINCE_ENV)
        project.assert_hit(*CHANGED, output=output)
    else:
        args = ("--build-cache",) if query == "build" else ()
        project.assert_fresh(*args, *LONG_AGE, output=output)
        project.assert_hit(*args, output=output)
        project.assert_hit(*CHANGED, output=output)


def test_bypasses_preserve_cache_and_empty_changed_selection(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    before = (output / CACHE_NAME).read_bytes()
    project.assert_fresh(*CHANGED, *LONG_AGE, "--only-analyzer", "flutter_analyze", output=output)
    project.checkout.run("add", CHANGED_DART)
    project.checkout.run("commit", "-qm", "leave no changed Dart")
    result = project.run(*CHANGED, *LONG_AGE, output=output)
    assert result.exit_code == 0 and not result.hit and not result.commands
    assert "No changed files for language(s) flutter" in result.stderr
    assert (output / CACHE_NAME).read_bytes() == before


def test_unavailable_discovery_cannot_reuse_cache(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    discover = FileDiscovery.discover
    attempts = 0

    def fail_initial_discovery(discovery: FileDiscovery) -> list[Path]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("discovery unavailable")
        return discover(discovery)

    project.monkeypatch.setattr(FileDiscovery, "discover", fail_initial_discovery)
    args = ("--file", str(project.root / CHANGED_DART))
    project.assert_fresh(*args, *LONG_AGE, output=output)
    assert attempts == 2


@pytest.mark.parametrize("operation", ["add", "edit", "remove", "disabled"])
def test_active_baseline_input_invalidates_but_disabled_baseline_is_ignored(
    flutter_cache_project: FlutterCacheProject, operation: str,
) -> None:
    project = flutter_cache_project
    if operation in {"edit", "remove"}:
        write_fixture(project.baseline, EMPTY_BASELINE)
    if operation == "disabled":
        rules = json.loads(project.rules.read_text(encoding="utf-8"))
        write_fixture(project.rules, json.dumps({**rules, "exception_growth": False}))
    output = project.proven_aged_hit()

    if operation == "remove":
        project.baseline.unlink()
    else:
        write_fixture(project.baseline, EMPTY_BASELINE + "\n")
    if operation == "disabled":
        project.assert_hit(*CHANGED, *LONG_AGE, output=output)
    else:
        project.assert_fresh(*CHANGED, *LONG_AGE, output=output)


@pytest.mark.parametrize("previous_value", [None, 8], ids=["create", "lower"])
def test_finalized_baseline_is_used_for_publication(
    flutter_cache_project: FlutterCacheProject, previous_value: int | None,
) -> None:
    project = flutter_cache_project
    rules = json.loads(project.rules.read_text(encoding="utf-8"))
    rules["max_lines_per_file"] = {
        "enabled": True, "warning": 1, "error": 4,
        "exceptions": [{"file": CHANGED_DART, "warning": 20, "error": 22}],
    }
    write_fixture(project.rules, json.dumps(rules))
    if previous_value is not None:
        write_fixture(project.baseline, json.dumps({"version": 1, "entries": [{
            "rule": "max_lines_per_file", "file": CHANGED_DART, "metric": "lines", "value": previous_value,
        }]}))
    project.assert_fresh(*CHANGED)
    baseline_bytes = project.baseline.read_bytes()
    assert json.loads(baseline_bytes)["entries"][0]["value"] == 1
    project.assert_hit(*CHANGED)
    assert project.baseline.read_bytes() == baseline_bytes


def test_external_baseline_edit_is_not_published_as_a_legitimate_update(
    flutter_cache_project: FlutterCacheProject,
) -> None:
    project = flutter_cache_project
    rules = json.loads(project.rules.read_text(encoding="utf-8"))
    rules["max_lines_per_file"] = {
        "enabled": True, "warning": 1, "error": 4,
        "exceptions": [{"file": CHANGED_DART, "warning": 20, "error": 22}],
    }
    write_fixture(project.rules, json.dumps(rules))
    entry = {"rule": "max_lines_per_file", "file": CHANGED_DART, "metric": "lines", "value": 8}
    write_fixture(project.baseline, json.dumps({"version": 1, "entries": [entry]}))
    updated = json.dumps({"version": 1, "entries": [{**entry, "value": 12}]})
    project.on_flutter_analyze = lambda: write_fixture(project.baseline, updated)

    run = project.run(*CHANGED, "--format", "text")
    assert run.exit_code == 0 and not run.hit and run.commands
    assert "Cache timing: publication skipped reason=inputs-changed lookup=miss" in run.stdout
    assert "Cache timing: sqlite-save" not in run.stdout
    assert project.baseline.read_text(encoding="utf-8") == updated
    assert not (project.output / CACHE_NAME).exists()


def test_build_cache_reports_success_after_storage_only(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    package_config = project.root / PACKAGE_MAP
    valid_map = package_config.read_bytes()
    package_config.unlink()

    skipped = project.run("--build-cache", "--format", "text")
    assert skipped.exit_code == 0 and skipped.commands
    assert "Cache timing: publication skipped reason=inputs-unavailable lookup=miss" in skipped.stdout
    assert "Cache timing: sqlite-save" not in skipped.stdout
    assert "Cache built successfully" not in skipped.stdout
    assert not (project.output / CACHE_NAME).exists()

    write_fixture(package_config, valid_map)
    stored = project.run("--build-cache", "--format", "text")
    assert stored.exit_code == 0 and stored.commands
    assert "Cache timing: sqlite-save done outcome=saved elapsed=" in stored.stdout
    assert "Cache built successfully" in stored.stdout
    assert (project.output / CACHE_NAME).exists()


def test_failed_cache_write_preserves_previous_population(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit()
    cache = output / CACHE_NAME
    before = cache.read_bytes()
    write_fixture(project.root / "pubspec.lock", "packages: {}\n# updated\n")

    def fail_write(_metadata: CacheMetadata, _connection: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("simulated write failure")

    project.monkeypatch.setattr(CacheMetadata, "write", fail_write)
    build = project.run(*CHANGED, "--build-cache", "--format", "text", *LONG_AGE, output=output)
    assert build.exit_code == 0 and not build.hit and build.commands
    assert "Cache timing: sqlite-save done outcome=failed elapsed=" in build.stdout
    assert "Cache timing: publication skipped reason=publication-failed lookup=miss" in build.stdout
    assert "outcome=saved" not in build.stdout
    assert "Skipping violation cache: simulated write failure" in build.stdout
    assert "Cache built successfully" not in build.stdout
    assert cache.read_bytes() == before


@pytest.mark.parametrize("input_change", ["lock", "baseline", "source-set", "rules", "sdk"])
@pytest.mark.parametrize("build", [False, True])
def test_mid_run_change_prevents_publication(
    flutter_cache_project: FlutterCacheProject, input_change: str, build: bool,
) -> None:
    project = flutter_cache_project
    targets = {
        "lock": (project.root / "pubspec.lock", "packages: {}\n# lock changed\n"),
        "baseline": (project.baseline, EMPTY_BASELINE),
        "source-set": (project.root / "lib/created_during_run.dart", "void main() {}\n"),
        "rules": (project.rules, project.rules.read_text(encoding="utf-8") + "\n"),
        "sdk": (project.sdk / "bin/cache/flutter_tools.snapshot", "updated SDK snapshot"),
    }
    project.on_flutter_analyze = lambda: write_fixture(*targets[input_change])
    args = (*CHANGED, "--build-cache") if build else CHANGED
    project.assert_fresh(*args)
    assert not (project.output / CACHE_NAME).exists()
    project.on_flutter_analyze = None
    project.assert_fresh(*args)
    project.assert_hit(*args)


@pytest.mark.parametrize("invalidated", [False, True], ids=["cold", "invalidated"])
@pytest.mark.parametrize("fault", ["crash", "timeout"])
@pytest.mark.parametrize("build", [False, True])
def test_failed_flutter_analysis_is_never_reused(
    flutter_cache_project: FlutterCacheProject, invalidated: bool, fault: str, build: bool,
) -> None:
    project = flutter_cache_project
    output = project.proven_aged_hit() if invalidated else project.output
    cache = output / CACHE_NAME
    prior = cache.read_bytes() if invalidated else None
    if invalidated:
        write_fixture(project.root / "pubspec.lock", "packages: {}\n# changed\n")
    if fault == "crash":
        project.flutter_exit = 2
        project.flutter_output = "flutter crashed"
    else:
        def timeout() -> None:
            raise subprocess.TimeoutExpired("flutter analyze", 30)

        project.on_flutter_analyze = timeout
    args = (*CHANGED, "--build-cache") if build else CHANGED

    text = project.run(*args, *LONG_AGE, "--format", "text", output=output)
    assert text.exit_code == 1 and not text.hit and text.commands
    assert "Cache timing: publication skipped reason=failed-tools lookup=miss" in text.stdout
    assert "Cache timing: post-run-" not in text.stdout and "Cache timing: sqlite-save" not in text.stdout
    assert (cache.read_bytes() if cache.exists() else None) == prior

    run = project.run(*args, *LONG_AGE, output=output)
    assert run.exit_code == 1 and not run.hit and run.commands
    assert not run.report["violations"]
    failure = run.report["failures"][0]
    assert failure["rule_name"] == "flutter_analyze"
    assert ("flutter crashed" if fault == "crash" else "timed out") in failure["message"]
    assert (cache.read_bytes() if cache.exists() else None) == prior
