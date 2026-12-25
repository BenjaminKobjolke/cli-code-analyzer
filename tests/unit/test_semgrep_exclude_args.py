"""Semgrep excludes reach the command line as one literal argument per pattern."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from models import RuleStatus
from tests.unit.test_semgrep_analyze import _rule

PATTERNS = ["**/tickets/**", "tickets/**", "**/tickets", "*.g.dart", "tickets", ".venv", "my folder/**"]


def _commands(tmp_path: Path, config: dict, filter_files: set[str] | None = None) -> list[list[str]]:
    """Run the rule against a clean Semgrep result and return every command it built."""
    rule = _rule(tmp_path, config, filter_files=filter_files)
    commands: list[list[str]] = []

    def run(cmd, _cwd):
        commands.append(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"results": [], "errors": []}), stderr="")

    rule._run_subprocess = run
    assert rule._run(tmp_path).status == RuleStatus.OK
    return commands


def _excludes(command: list[str]) -> list[str]:
    return [argument for argument in command if argument.startswith("--exclude")]


def _write_sources(root: Path, names: set[str]) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


@pytest.mark.parametrize("patterns", [[], *([pattern] for pattern in PATTERNS), PATTERNS])
def test_full_scan_joins_each_pattern_to_its_flag(tmp_path: Path, patterns: list[str]):
    [command] = _commands(tmp_path, {"exclude_patterns": patterns})

    assert _excludes(command) == [f"--exclude={pattern}" for pattern in patterns]
    assert not set(patterns) & set(command)
    assert command[-1] == str(tmp_path)


def test_missing_patterns_add_no_exclude(tmp_path: Path):
    [command] = _commands(tmp_path, {})

    assert _excludes(command) == []


def test_selected_file_keeps_joined_patterns(tmp_path: Path):
    _write_sources(tmp_path, {"lib/kept.dart", "tickets/excluded.dart"})

    [command] = _commands(
        tmp_path, {"exclude_patterns": PATTERNS}, {"lib/kept.dart", "tickets/excluded.dart"},
    )

    assert _excludes(command) == [f"--exclude={pattern}" for pattern in PATTERNS]
    assert [argument for argument in command if argument.endswith(".dart") and "=" not in argument] == [
        str(tmp_path / "lib/kept.dart"),
    ]


def test_every_batch_keeps_all_patterns_and_only_its_own_targets(tmp_path: Path, monkeypatch):
    names = {f"deep/{number:03d}_long_name.py" for number in range(4)}
    _write_sources(tmp_path, names)
    config = {"exclude_patterns": PATTERNS}
    [single] = _commands(tmp_path, config, names)
    # One character less than the single command needs, so it must split.
    monkeypatch.setattr("rules.filter_scope.MAX_COMMAND_CHARS", len(" ".join(single)) - 1)

    commands = _commands(tmp_path, config, names)

    assert len(commands) > 1
    for command in commands:
        assert _excludes(command) == [f"--exclude={pattern}" for pattern in PATTERNS]
    targets = [argument for command in commands for argument in command if argument.endswith(".py")]
    assert sorted(targets) == sorted(str(tmp_path / name) for name in names)
