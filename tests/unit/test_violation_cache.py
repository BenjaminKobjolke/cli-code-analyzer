"""Unit tests for ViolationCache validity (age, rules hash, file set, mtimes)."""

import os
import sqlite3
from pathlib import Path

import pytest

from analyzer_fingerprint import compute_analyzer_hash
from cache_inputs import CacheInputs, capture_cache_inputs
from config import Config
from exception_baseline import baseline_path_for
from models import LogLevel, Severity, Violation
from violation_cache import ViolationCache

RULES_HASH = "hash-1"


def _make_project(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "a.py").write_text("print('a')\n")
    (proj / "b.py").write_text("print('b')\n")
    return proj


def _current_files(proj):
    return sorted(proj.glob("*.py"))


def _save_cache(tmp_path, proj, scope_files=None):
    cache = ViolationCache(tmp_path / "cache.db")
    violation = Violation(
        file_path="a.py",
        rule_name="rule",
        severity=Severity.WARNING,
        message="msg",
        line=1,
        column=1,
    )
    cache.save(
        [violation], RULES_HASH, ["python"], str(proj), ["a.py", "b.py"],
        scope_files=scope_files,
    )
    return cache


def _make_analyzer_source(tmp_path):
    source_root = tmp_path / "analyzer"
    rules_dir = source_root / "rules"
    rules_dir.mkdir(parents=True)
    (source_root / "main.py").write_text("MAIN = 1\n")
    (source_root / "conftest.py").write_text("TEST_CONFIG = 1\n")
    (rules_dir / "sample.py").write_text("RULE = 1\n")
    for excluded_dir in ("tests", "example", "venv", ".venv", "__pycache__"):
        directory = source_root / excluded_dir
        directory.mkdir()
        (directory / "ignored.py").write_text("IGNORED = 1\n")
    return source_root


def _touch_future(path, seconds_ahead=10):
    future = os.stat(path).st_mtime + seconds_ahead
    os.utime(path, (future, future))


def test_valid_when_unchanged(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)

    assert cache.is_valid(60, RULES_HASH,
                          current_files=_current_files(proj),
                          base_path=str(proj))


def test_invalid_when_file_modified(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    _touch_future(proj / "a.py")

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


@pytest.mark.parametrize("change", ["edit", "touch", "restored_mtime"])
def test_invalid_when_covered_subset_omits_modified_source(tmp_path: Path, change: str) -> None:
    proj = _make_project(tmp_path)
    older = proj / "b.py"
    newer = proj / "a.py"
    _touch_future(newer, seconds_ahead=120)
    previous_mtime = older.stat().st_mtime_ns
    cache = _save_cache(tmp_path, proj, scope_files={"a.py"})

    if change != "touch":
        older.write_text("print('c')\n")
    timestamp = previous_mtime if change == "restored_mtime" else previous_mtime + 1_000_000_000
    os.utime(older, ns=(timestamp, timestamp))

    assert older.stat().st_mtime_ns < newer.stat().st_mtime_ns
    assert cache.covers({"a.py"})
    assert not cache.is_valid(720, RULES_HASH, _current_files(proj), str(proj))


def test_invalid_when_file_added(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    new_file = proj / "c.py"
    new_file.write_text("print('c')\n")
    # Backdate so only the set check (not the mtime check) can catch it.
    past = os.stat(proj / "a.py").st_mtime - 100
    os.utime(new_file, (past, past))

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_when_file_deleted(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    (proj / "b.py").unlink()

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_on_rules_hash_mismatch(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)

    assert not cache.is_valid(60, "other-hash",
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_on_analyzer_hash_mismatch(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    with sqlite3.connect(str(tmp_path / "cache.db")) as con:
        con.execute(
            "INSERT OR REPLACE INTO cache_meta VALUES ('analyzer_hash', 'stale-hash')"
        )

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_when_analyzer_hash_missing(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    with sqlite3.connect(str(tmp_path / "cache.db")) as con:
        con.execute("DELETE FROM cache_meta WHERE key = 'analyzer_hash'")

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_when_expired(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    con = sqlite3.connect(str(tmp_path / "cache.db"))
    con.execute(
        "UPDATE cache_meta SET value = '2000-01-01T00:00:00+00:00' WHERE key = 'created_at'"
    )
    con.commit()
    con.close()

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_invalid_when_newest_mtime_missing(tmp_path):
    """Old cache dbs (pre newest_mtime) must be treated as stale once."""
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    con = sqlite3.connect(str(tmp_path / "cache.db"))
    con.execute("DELETE FROM cache_meta WHERE key = 'newest_mtime'")
    con.commit()
    con.close()

    assert not cache.is_valid(60, RULES_HASH,
                              current_files=_current_files(proj),
                              base_path=str(proj))


def test_valid_without_current_files_keeps_old_behavior(tmp_path):
    """Low-level callers can still check age, rules and analyzer code without discovery."""
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)
    _touch_future(proj / "a.py")

    assert cache.is_valid(60, RULES_HASH)


def test_unknown_file_paths_do_not_match_empty_discovery(tmp_path: Path) -> None:
    cache = ViolationCache(tmp_path / "cache.db")
    cache.save([], RULES_HASH, ["python"], str(tmp_path))

    assert not cache.is_valid(60, RULES_HASH, [], str(tmp_path))
    cache.save([], RULES_HASH, ["python"], str(tmp_path), [])
    assert cache.is_valid(60, RULES_HASH, [], str(tmp_path))


def test_load_for_files_roundtrip(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj)

    loaded = cache.load_for_files(["a.py"])
    assert len(loaded) == 1
    assert loaded[0].file_path == "a.py"
    assert loaded[0].severity == Severity.WARNING
    assert cache.load_for_files(["b.py"]) == []


def test_full_scope_cache_covers_any_request(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj, scope_files=None)

    assert cache.covers(None)
    assert cache.covers({"a.py"})


def test_filtered_scope_cache_only_covers_subset(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj, scope_files={"a.py"})

    assert cache.covers({"a.py"})
    assert not cache.covers({"a.py", "b.py"})
    assert not cache.covers(None)


def test_unknown_scope_does_not_cover_request(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj, scope_files={"a.py"})
    with sqlite3.connect(str(tmp_path / "cache.db")) as con:
        con.execute("DELETE FROM cache_meta WHERE key = 'scope'")

    assert not cache.covers({"a.py"})


def test_scope_comparison_normalizes_backslashes(tmp_path):
    proj = _make_project(tmp_path)
    cache = _save_cache(tmp_path, proj, scope_files={"sub\\a.py"})

    assert cache.covers({"sub/a.py"})


def test_analyzer_hash_is_deterministic_and_tracks_content(tmp_path):
    source_root = _make_analyzer_source(tmp_path)

    original = compute_analyzer_hash(source_root)
    assert compute_analyzer_hash(source_root) == original

    (source_root / "main.py").write_text("MAIN = 2\n")
    assert compute_analyzer_hash(source_root) != original


def test_analyzer_hash_tracks_file_set_and_relative_paths(tmp_path):
    source_root = _make_analyzer_source(tmp_path)
    original = compute_analyzer_hash(source_root)
    added = source_root / "rules" / "added.py"
    added.write_text("RULE = 2\n")
    added_hash = compute_analyzer_hash(source_root)
    assert added_hash != original

    renamed = source_root / "rules" / "renamed.py"
    added.rename(renamed)
    assert compute_analyzer_hash(source_root) != added_hash

    renamed.unlink()
    assert compute_analyzer_hash(source_root) == original


def test_analyzer_hash_ignores_nonproduction_python_files(tmp_path):
    source_root = _make_analyzer_source(tmp_path)
    original = compute_analyzer_hash(source_root)

    for path in (
        source_root / "conftest.py",
        source_root / "tests" / "ignored.py",
        source_root / "example" / "ignored.py",
        source_root / "venv" / "ignored.py",
        source_root / ".venv" / "ignored.py",
        source_root / "__pycache__" / "ignored.py",
    ):
        path.write_text("CHANGED = 1\n")

    assert compute_analyzer_hash(source_root) == original


@pytest.mark.parametrize(
    "change", ["base", "languages", "rules_path", "rules_content", "analyzer", "log_level"],
)
def test_common_cache_inputs_distinguish_each_analysis_input(tmp_path: Path, change: str) -> None:
    proj = _make_project(tmp_path)
    rules = tmp_path / "rules.json"
    rules.write_text('{"exception_growth": false}', encoding="utf-8")
    analyzer_root = _make_analyzer_source(tmp_path)
    files = [] if change == "base" else _current_files(proj)
    original = capture_cache_inputs(
        Config(str(rules)), proj, ["python"], files, None, analyzer_root=analyzer_root,
    )
    assert original is not None
    assert capture_cache_inputs(
        Config(str(rules)), proj, ["python"], reversed(files), None, analyzer_root=analyzer_root,
    ) == original

    languages = ["python", "flutter"] if change == "languages" else ["python"]
    log_level = LogLevel.ERROR if change == "log_level" else None
    if change == "rules_path":
        rules = rules.rename(tmp_path / "other.json")
    if change == "rules_content":
        rules.write_text('{"exception_growth": false, "log_level": "all"}', encoding="utf-8")
    if change == "analyzer":
        (analyzer_root / "rules" / "sample.py").write_text("RULE = 2\n", encoding="utf-8")

    changed = capture_cache_inputs(
        Config(str(rules)), tmp_path if change == "base" else proj, languages, files, log_level,
        analyzer_root=analyzer_root,
    )
    assert changed is not None
    assert changed.sources == original.sources
    assert changed != original


@pytest.mark.parametrize("enabled", [False, True])
def test_common_cache_inputs_track_active_baseline_presence_and_content(
    tmp_path: Path, enabled: bool,
) -> None:
    proj = _make_project(tmp_path)
    rules = tmp_path / "rules.json"
    rules.write_text("{}", encoding="utf-8")
    config = Config(str(rules))
    analyzer_root = _make_analyzer_source(tmp_path)
    files = _current_files(proj)
    active_missing = capture_cache_inputs(config, proj, ["python"], files, None, analyzer_root=analyzer_root)
    config.rules["exception_growth"] = enabled

    def capture() -> CacheInputs | None:
        return capture_cache_inputs(config, proj, ["python"], files, None, analyzer_root=analyzer_root)

    missing = capture()
    assert missing is not None
    assert (missing == active_missing) is enabled
    baseline = baseline_path_for(rules)
    baseline.write_text('{"version": 1, "entries": []}', encoding="utf-8")
    created = capture()
    assert created is not None
    assert (created != missing) is enabled
    baseline.write_text('{"version": 1, "entries": []}\n', encoding="utf-8")
    edited = capture()
    assert edited is not None
    assert (edited != created) is enabled
    baseline.unlink()
    assert capture() == missing
    baseline.mkdir()
    assert capture() == (None if enabled else missing)


def test_common_cache_inputs_are_unavailable_when_discovery_or_a_source_is_missing(tmp_path: Path) -> None:
    proj = _make_project(tmp_path)
    rules = tmp_path / "rules.json"
    rules.write_text("{}", encoding="utf-8")
    config = Config(str(rules))
    analyzer_root = _make_analyzer_source(tmp_path)
    assert capture_cache_inputs(config, proj, ["python"], None, None, analyzer_root=analyzer_root) is None
    files = _current_files(proj)
    files[0].unlink()
    assert capture_cache_inputs(config, proj, ["python"], files, None, analyzer_root=analyzer_root) is None
