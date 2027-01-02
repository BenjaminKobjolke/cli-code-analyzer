"""Focused coverage for the uncached --only-changed analysis path."""

import io
from argparse import Namespace
from pathlib import Path

import pytest

import cli_analysis
from file_discovery import FileDiscovery
from logger import Logger


def _args(path: Path, *, only_changed: bool = True, output_format: str = "text") -> Namespace:
    rules_file = path / "rules.json"
    rules_file.write_text("{}", encoding="utf-8")
    return Namespace(
        rules=str(rules_file),
        path=str(path),
        file=None,
        only_changed=only_changed,
        output=None,
        cache_max_age=60,
        build_cache=False,
        maxamountoferrors=5,
        verbosity="minimal",
        loglevel="all",
        format=output_format,
        fail_on_findings=False,
        fail_on_warnings=False,
        list_files=False,
    )


def _run_analysis(
    monkeypatch, tmp_path: Path, *, only_changed: bool = True, output_format: str = "text",
    only_analyzers: set[str] | None = None, cache_hit: bool = False,
) -> str:
    source = tmp_path / "src" / "Changed.kt"
    source.parent.mkdir()
    source.write_text("fun changed() = 1\n", encoding="utf-8")

    import git_changes

    monkeypatch.setattr(git_changes, "find_repo_root", lambda _path: tmp_path)
    monkeypatch.setattr(git_changes, "get_changed_files", lambda _root, _base: {source.resolve()})

    discover_calls = 0
    original_discover = FileDiscovery.discover

    def count_discover(discovery):
        nonlocal discover_calls
        discover_calls += 1
        return original_discover(discovery)

    monkeypatch.setattr(FileDiscovery, "discover", count_discover)
    stream = io.StringIO()
    args = _args(tmp_path, only_changed=only_changed, output_format=output_format)
    if cache_hit:
        args.output = str(tmp_path / "reports")
        with pytest.raises(SystemExit) as result:
            cli_analysis.run_analysis(args, ["kotlin"], Logger(quiet=True), only_analyzers)
        assert result.value.code == 0
        discover_calls = 0

    with pytest.raises(SystemExit) as result:
        cli_analysis.run_analysis(
            args,
            ["kotlin"],
            Logger(quiet=output_format == "json", stream=stream),
            only_analyzers,
        )

    assert result.value.code == 0
    assert discover_calls == 1
    return stream.getvalue()


def test_only_changed_reuses_candidate_discovery_and_reports_stage_timings(monkeypatch, tmp_path):
    output = _run_analysis(monkeypatch, tmp_path)

    assert "Changed-file selection:" in output
    assert "Candidate discovery:" in output
    assert "Project-wide checks:" in output
    assert "Per-file checks:" in output
    assert "Exception-baseline finalization:" in output


def _run_changed_analysis_selection(monkeypatch, tmp_path: Path, *, repo_root: Path | None, changed_files=None):
    import git_changes

    monkeypatch.setattr(git_changes, "find_repo_root", lambda _path: repo_root)
    if changed_files is not None:
        monkeypatch.setattr(git_changes, "get_changed_files", lambda _root, _base: changed_files)

    with pytest.raises(SystemExit) as result:
        cli_analysis.run_analysis(
            _args(tmp_path),
            ["python"],
            Logger(quiet=True),
            None,
        )
    return result.value.code


def test_only_changed_with_no_matching_files_keeps_existing_message(monkeypatch, tmp_path, capsys):
    assert _run_changed_analysis_selection(
        monkeypatch,
        tmp_path,
        repo_root=tmp_path,
        changed_files=set(),
    ) == 0

    assert capsys.readouterr().err == f"No changed files for language(s) python under {tmp_path}\n"


def test_only_changed_without_git_repo_keeps_existing_error(monkeypatch, tmp_path, capsys):
    assert _run_changed_analysis_selection(monkeypatch, tmp_path, repo_root=None) == 1

    assert capsys.readouterr().err == (
        f"Error: --only-changed requires a git repo; '{tmp_path}' is not inside one\n"
    )


def test_only_changed_git_error_keeps_existing_error(monkeypatch, tmp_path, capsys):
    import git_changes

    def fail_get_changed_files(_root, _base):
        raise git_changes.GitNotAvailableError("git diff failed: denied")

    monkeypatch.setattr(git_changes, "find_repo_root", lambda _path: tmp_path)
    monkeypatch.setattr(git_changes, "get_changed_files", fail_get_changed_files)

    assert _run_changed_analysis_selection(monkeypatch, tmp_path, repo_root=tmp_path) == 1

    assert capsys.readouterr().err == "Error: git diff failed: denied\n"


@pytest.mark.parametrize(
    ("only_changed", "output_format", "only_analyzers", "cache_hit"),
    [
        (False, "text", None, False),
        (True, "json", None, False),
        (True, "text", {"max_lines_per_file"}, False),
        (True, "text", None, True),
    ],
)
def test_fresh_stage_summaries_only_appear_in_full_text_only_changed_runs(
    monkeypatch, tmp_path, only_changed, output_format, only_analyzers, cache_hit,
):
    output = _run_analysis(
        monkeypatch, tmp_path,
        only_changed=only_changed,
        output_format=output_format,
        only_analyzers=only_analyzers,
        cache_hit=cache_hit,
    )
    assert "Stage timing:" not in output
    if cache_hit:
        assert "Cache timing: lookup done outcome=hit elapsed=" in output
        assert "post-run-" not in output
    else:
        assert "Cache timing:" not in output
