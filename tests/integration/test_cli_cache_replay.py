"""Compare saved Flutter diagnostics with independent fresh CLI runs."""

import json
import sqlite3
import subprocess
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

from tests.flutter_sdk_fixtures import write_fixture
from tests.integration.conftest import (
    CACHE_NAME,
    CHANGED,
    CHANGED_DART,
    HIT_MARKER,
    LONG_AGE,
    CliRun,
    FlutterCacheProject,
)
from violation_cache_metadata import CacheMetadata

TARGET = "lib/target_name%.dart"
DECOY = "nested/lib/targetXname_extra.dart"
SEMGREP_METADATA = {
    "function_name": "readName",
    "confidence": "high",
    "evidence": "Two calls read the same name",
    "recommendation": "Reuse the first result",
}


def _assert_same_report(hit: CliRun, fresh: CliRun, exit_code: int) -> None:
    assert hit.exit_code == fresh.exit_code == exit_code
    assert hit.stderr.splitlines() == [HIT_MARKER] and not hit.commands
    assert not fresh.hit and fresh.commands
    assert _diagnostics(hit) == _diagnostics(fresh)
    assert hit.report["summary"] == fresh.report["summary"]
    assert hit.report["failures"] == fresh.report["failures"] == []


def _diagnostics(run: CliRun) -> Counter[str]:
    return Counter(json.dumps(violation, sort_keys=True) for violation in run.report["violations"])


def _semgrep_findings(project: FlutterCacheProject, paths: list[str]) -> None:
    rules = json.loads(project.rules.read_text(encoding="utf-8"))
    rules["semgrep_analyze"] = {"enabled": True}
    write_fixture(project.rules, json.dumps(rules))
    write_fixture(project.sdk / "bin" / "semgrep", "fixture", executable=True)
    write_fixture(project.sdk / "bin" / "semgrep.exe", "fixture", executable=True)
    analyze = project.analyze

    def run(command: list[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
        if "scan" not in command:
            return analyze(command, cwd)
        project.commands.append(tuple(command))
        targets = {Path(value) for value in command[command.index("--config") + 2:]}
        matches = [
            {
                "path": str(project.root / path),
                "check_id": "read-name-once",
                "start": {"line": 2, "col": 7},
                "extra": {"severity": "WARNING", "message": "Duplicate read", "metadata": SEMGREP_METADATA},
            }
            for path in paths
            if project.root in targets or project.root / path in targets
        ]
        return subprocess.CompletedProcess(command, 0, json.dumps({"results": matches, "errors": []}), "")

    project.monkeypatch.setattr(project, "analyze", run)


@pytest.mark.parametrize(("severity", "policy", "exit_code"), [
    (None, (), 0),
    ("warning", (), 0),
    ("warning", ("--fail-on-warnings",), 1),
    ("warning", ("--fail-on-findings",), 1),
    ("error", (), 1),
], ids=["clean", "warning", "fail-on-warnings", "fail-on-findings", "error"])
def test_scoped_replay_matches_fresh_findings_and_exit(
    flutter_cache_project: FlutterCacheProject, severity: str | None, policy: tuple[str, ...], exit_code: int,
) -> None:
    project = flutter_cache_project
    write_fixture(project.root / TARGET, "void main() {}\n")
    write_fixture(project.root / DECOY, "void main() {}\n")
    write_fixture(project.root / "lib/main.dart", "void main() {}\n")
    if severity:
        _semgrep_findings(project, [TARGET, TARGET, DECOY])
        project.flutter_output = (
            f"{severity} - Check name - {TARGET}:2:7 - fixture_code\n"
            f"{severity} - Different file - {DECOY}:3:9 - fixture_code\n"
        )
    rules = json.loads(project.rules.read_text(encoding="utf-8"))
    rules["dart_unused_files"] = {"enabled": True}
    write_fixture(project.rules, json.dumps(rules))
    seed = project.run()
    assert seed.commands and not seed.hit
    assert any(v["rule_name"] == "dart_unused_files" and v["file_path"].replace("\\", "/") == TARGET
               for v in seed.report["violations"])

    output = project.clone_at_age("480-minute-replay", 480)
    args = ("--file", str(project.root / TARGET), *policy)
    fresh = project.run(*args, output=project.tmp_path / "independent-fresh")
    hit = project.run(*args, *LONG_AGE, output=output)
    _assert_same_report(hit, fresh, exit_code)
    findings = fresh.report["violations"]
    if severity is None:
        assert findings == []
    else:
        assert len(findings) == 3
        assert "Check name (fixture_code) at line 2, column 7" in [v["message"] for v in findings]
        rich = [v for v in findings if v["rule_name"] == "semgrep_analyze"]
        assert len(rich) == 2 and rich[0] == rich[1]
        assert {field: rich[0][field] for field in SEMGREP_METADATA} == SEMGREP_METADATA


def test_scoped_replay_omits_growth_from_full_only_rules(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    rules = json.loads(project.rules.read_text(encoding="utf-8"))
    rules["graphify_fanout"] = {
        "enabled": True,
        "warning": 1,
        "error": 2,
        "exceptions": [{"file": CHANGED_DART, "warning": 8, "error": 9}],
    }
    write_fixture(project.rules, json.dumps(rules))
    write_fixture(project.root / "graphify-out/graph.json", json.dumps({
        "nodes": [{"id": "consumer", "label": "Consumer", "source_file": CHANGED_DART}],
        "links": [{"source": "consumer", "target": "one"}, {"source": "consumer", "target": "two"}],
    }))
    write_fixture(project.baseline, json.dumps({"version": 1, "entries": [
        {"rule": "graphify_fanout", "file": CHANGED_DART, "metric": "fan_out", "value": 1},
    ]}))
    full = project.run()
    assert full.exit_code == 0 and full.commands
    assert [violation["rule_name"] for violation in full.report["violations"]] == ["exception_growth"]

    hit = project.run(*CHANGED)
    fresh = project.run(*CHANGED, output=project.tmp_path / "scoped-without-growth")
    _assert_same_report(hit, fresh, 0)
    assert hit.report["violations"] == []


def test_full_replay_preserves_rich_findings(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    _semgrep_findings(project, [CHANGED_DART, CHANGED_DART])
    fresh = project.run()
    hit = project.run("--fail-on-warnings")
    independent = project.run("--fail-on-warnings", output=project.tmp_path / "fresh-full")
    assert fresh.exit_code == 0 and len(fresh.report["violations"]) == 2
    _assert_same_report(hit, independent, 1)


@pytest.mark.parametrize("fault", [
    "DROP TABLE violations",
    "DROP TABLE file_paths",
    "UPDATE violations SET severity = 'UNKNOWN'",
    "UPDATE violations SET message = CAST(x'FF' AS TEXT)",
    "UPDATE violations SET line = 'not a number'",
    "DELETE FROM violations",
    "DELETE FROM file_paths",
])
@pytest.mark.parametrize("mode", [(), CHANGED, ("--build-cache",)], ids=["full", "changed", "build"])
def test_unreadable_cache_runs_fresh_before_claiming_a_hit(
    flutter_cache_project: FlutterCacheProject, fault: str, mode: tuple[str, ...],
) -> None:
    project = flutter_cache_project
    project.flutter_output = f"error - Check name - {CHANGED_DART}:2:7 - fixture_code\n"
    fresh = project.run(*mode, output=project.tmp_path / "fresh-after-unreadable")
    initial = project.run(*mode)
    assert initial.exit_code == fresh.exit_code and initial.commands
    with closing(sqlite3.connect(project.output / CACHE_NAME)) as connection, connection:
        connection.execute(fault)

    recovered = project.run(*mode)
    assert recovered.exit_code == fresh.exit_code
    assert not recovered.hit and recovered.commands
    assert recovered.stdout == fresh.stdout
    assert project.run(*mode).hit


def test_hit_reads_metadata_and_rows_in_one_snapshot(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    project.flutter_output = f"warning - Original finding - {CHANGED_DART}:2:7 - fixture_code\n"
    fresh = project.run(*CHANGED)
    read = CacheMetadata.read
    replaced = False

    def replace_after_read(connection: sqlite3.Connection) -> CacheMetadata:
        nonlocal replaced
        metadata = read(connection)
        if not replaced:
            with closing(sqlite3.connect(project.output / CACHE_NAME, timeout=1)) as writer, writer:
                writer.execute("UPDATE cache_meta SET value = 'incompatible' WHERE key = 'inputs_version'")
                writer.execute("UPDATE violations SET message = 'Different cache population'")
            replaced = True
        return metadata

    project.monkeypatch.setattr(CacheMetadata, "read", staticmethod(replace_after_read))
    hit = project.run(*CHANGED)
    assert replaced
    _assert_same_report(hit, fresh, 0)
    project.assert_fresh(*CHANGED)


def test_scoped_cache_with_full_scope_metadata_runs_fresh(flutter_cache_project: FlutterCacheProject) -> None:
    project = flutter_cache_project
    project.assert_fresh(*CHANGED)
    with closing(sqlite3.connect(project.output / CACHE_NAME)) as connection, connection:
        connection.execute("UPDATE cache_meta SET value = 'null' WHERE key = 'scope'")

    project.assert_fresh()


@pytest.mark.parametrize(("seed_limit", "request_limit"), [(1, 2), (2, 1), (0, 1)])
def test_changed_rule_limit_runs_fresh_when_it_could_change_findings(
    flutter_cache_project: FlutterCacheProject, seed_limit: int, request_limit: int,
) -> None:
    project = flutter_cache_project
    _semgrep_findings(project, [CHANGED_DART, CHANGED_DART])
    project.assert_fresh(*CHANGED, "-m", str(seed_limit))
    args = (*CHANGED, "-m", str(request_limit))
    fresh = project.run(*args, output=project.tmp_path / "fresh-with-limit")
    replay = project.run(*args)
    assert not replay.hit and replay.commands
    assert replay.report == fresh.report
    project.assert_hit(*args)


def test_narrow_scope_runs_fresh_when_wider_scope_could_hide_a_finding(
    flutter_cache_project: FlutterCacheProject,
) -> None:
    project = flutter_cache_project
    write_fixture(project.root / TARGET, "void main() {}\n")
    _semgrep_findings(project, [TARGET, CHANGED_DART])
    project.assert_fresh(*CHANGED, "-m", "1")
    args = ("--file", str(project.root / CHANGED_DART), "-m", "1")
    fresh = project.run(*args, output=project.tmp_path / "fresh-with-narrow-scope")
    replay = project.run(*args)
    assert not replay.hit and replay.commands
    assert replay.report == fresh.report
    assert len(fresh.report["violations"]) == 1
