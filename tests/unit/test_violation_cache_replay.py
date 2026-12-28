"""Verify that SQLite replays complete findings and matches paths literally."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from models import Severity, Violation
from violation_cache import ViolationCache


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
@pytest.mark.parametrize("measurement", [34, 34.0, 34.5], ids=["int", "integral-float", "fraction"])
def test_cache_round_trips_rich_findings_and_preserves_duplicates(
    tmp_path: Path, scoped: bool, measurement: int | float,
) -> None:
    cache = ViolationCache(tmp_path / "cache.db")
    target = r"lib\a_b%.py"
    finding = Violation(
        file_path=target,
        rule_name="semgrep_analyze",
        severity=Severity.INFO,
        message="Consider a simpler call",
        line_count=measurement,
        line=5,
        column=8,
        function_name="parse",
        confidence="high",
        evidence="A repeated call",
        recommendation="Use the result already computed",
        origin_rule="semgrep_analyze",
    )
    cache.save([finding, finding], "rules", ["python"], str(tmp_path), [target])

    if scoped:
        loaded = cache.load_for_files(["lib/a_b%.py"])
    else:
        loaded, paths = cache.load_all_with_paths()
        assert paths == [target]
    assert loaded == [finding, finding]
    assert type(loaded[0].line_count) is type(measurement)


def test_cache_scoped_read_matches_the_same_paths_as_fresh_filtering(tmp_path: Path) -> None:
    cache = ViolationCache(tmp_path / "cache.db")
    paths = ["lib/a_b%.py", "src/lib/a_b%.py", "a_b%.py", "src/lib/axb_extra.py", "other.py"]
    findings = [Violation(path, "example", Severity.WARNING, path) for path in paths]
    cache.save(findings, "rules", ["python"], str(tmp_path), paths)

    assert cache.load_for_files([r"lib\a_b%.py"]) == findings[:3]


@pytest.mark.parametrize("scoped", [False, True], ids=["all", "scoped"])
def test_invalid_severity_does_not_decode_as_a_finding(tmp_path: Path, scoped: bool) -> None:
    db_path = tmp_path / "cache.db"
    cache = ViolationCache(db_path)
    cache.save([Violation("a.py", "example", Severity.WARNING, "warning")], "rules", ["python"], str(tmp_path))
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("UPDATE violations SET severity = 'UNKNOWN'")

    if scoped:
        assert cache.load_for_files(["a.py"]) == []
    else:
        assert cache.load_all_with_paths() == ([], [])
