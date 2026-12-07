"""Focused tests for selecting changed source files."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

import changed_file_selection
from file_discovery import FileDiscovery


def test_select_changed_files_returns_paths_candidates_and_separate_timings(monkeypatch, tmp_path):
    repo_root = tmp_path / "repo"
    source = tmp_path / "src" / "changed.py"
    candidate = source.resolve()
    discovery = MagicMock(spec=FileDiscovery)
    discovery.discover.return_value = [source]
    monkeypatch.setattr(changed_file_selection.git_changes, "find_repo_root", lambda _path: repo_root)
    monkeypatch.setattr(
        changed_file_selection.git_changes,
        "get_changed_files",
        lambda _root, _since: {candidate, repo_root / "other.py"},
    )
    ticks = iter([0.0, 2.0, 3.0, 7.0])
    monkeypatch.setattr(changed_file_selection, "perf_counter", lambda: next(ticks))

    result = changed_file_selection.select_changed_files(
        str(tmp_path), ["python"], discovery
    )

    assert result.filter_files == {"src/changed.py"}
    assert result.discovered_files == [source]
    assert result.candidate_discovery_seconds == 2.0
    assert result.changed_file_selection_seconds == 4.0
    discovery.discover.assert_called_once_with()


def test_select_changed_files_without_matches_keeps_existing_message(monkeypatch, tmp_path, capsys):
    discovery = MagicMock(spec=FileDiscovery)
    discovery.discover.return_value = []
    monkeypatch.setattr(changed_file_selection.git_changes, "find_repo_root", lambda _path: tmp_path)
    monkeypatch.setattr(changed_file_selection.git_changes, "get_changed_files", lambda _root, _since: set())

    with pytest.raises(SystemExit) as result:
        changed_file_selection.select_changed_files(str(tmp_path), ["python", "kotlin"], discovery)

    assert result.value.code == 0
    assert capsys.readouterr().err == (
        f"No changed files for language(s) python, kotlin under {tmp_path}\n"
    )


def test_select_changed_files_without_repository_keeps_existing_error(monkeypatch, tmp_path, capsys):
    discovery = MagicMock(spec=FileDiscovery)
    monkeypatch.setattr(changed_file_selection.git_changes, "find_repo_root", lambda _path: None)

    with pytest.raises(SystemExit) as result:
        changed_file_selection.select_changed_files(str(tmp_path), ["python"], discovery)

    assert result.value.code == 1
    assert capsys.readouterr().err == (
        f"Error: --only-changed requires a git repo; '{tmp_path}' is not inside one\n"
    )
    discovery.discover.assert_not_called()


def test_select_changed_files_git_error_keeps_existing_error(monkeypatch, tmp_path, capsys):
    discovery = MagicMock(spec=FileDiscovery)
    monkeypatch.setattr(changed_file_selection.git_changes, "find_repo_root", lambda _path: tmp_path)

    def fail_get_changed_files(_root: Path, _since: str | None) -> set[Path]:
        raise changed_file_selection.git_changes.GitNotAvailableError("git diff failed: denied")

    monkeypatch.setattr(changed_file_selection.git_changes, "get_changed_files", fail_get_changed_files)

    with pytest.raises(SystemExit) as result:
        changed_file_selection.select_changed_files(str(tmp_path), ["python"], discovery)

    assert result.value.code == 1
    assert capsys.readouterr().err == "Error: git diff failed: denied\n"
    discovery.discover.assert_not_called()
