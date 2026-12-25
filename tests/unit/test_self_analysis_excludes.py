"""The repository's own analysis config skips ticket archives, temp work and venvs."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from analyzer_support import discovery_exclude_patterns
from config import Config
from file_discovery import FileDiscovery, matches_exclude_pattern
from logger import Logger
from models import RuleStatus
from path_utils import resolve_exclude_patterns, to_relative_posix
from rules import PMDDuplicatesRule, RuffAnalyzeRule, SemgrepAnalyzeRule
from rules.context import RuleContext
from tests.self_analysis_tree import (
    ARCHIVE_FILES,
    KEPT_FILES,
    RULES_FILE,
    VENV_FILES,
    write_tree,
)

EMPTY_CPD = '<?xml version="1.0"?><pmd-cpd></pmd-cpd>'
TOOL_RULES = [PMDDuplicatesRule, RuffAnalyzeRule, SemgrepAnalyzeRule]
# This config gives Semgrep bare directory names, which only Semgrep's own matcher understands.
PATH_GLOB_RULES = [PMDDuplicatesRule, RuffAnalyzeRule]


@pytest.fixture
def config() -> Config:
    return Config(str(RULES_FILE))


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return write_tree(tmp_path, "value = 1\n")


def _discovered(config: Config, tree: Path) -> set[str]:
    discovery = FileDiscovery("python", str(tree), discovery_exclude_patterns(config, ["python"]))
    return {to_relative_posix(path, tree) for path in discovery.discover()}


def _rule(rule_class, config: Config, tree: Path, filter_files=None):
    """Build a rule from the real config; its tool runs are recorded in `rule.commands`."""
    rule = rule_class(RuleContext(
        config=config.get_rule(rule_class.rule_name), base_path=tree, language="python",
        filter_files=filter_files, logger=Logger(quiet=True),
    ))
    rule.commands = []
    rule.listed_files = set()

    def run(cmd, *_args, **_kwargs):
        rule.commands.append(cmd)
        if '--file-list' in cmd:
            listed = Path(cmd[cmd.index('--file-list') + 1]).read_text(encoding="utf-8")
            rule.listed_files = {to_relative_posix(line, tree) for line in listed.splitlines()}
        return SimpleNamespace(returncode=0, stdout=EMPTY_CPD, stderr="")

    rule._get_tool_path = lambda *_args, **_kwargs: "tool"
    rule._run_subprocess = run
    return rule


def test_discovery_keeps_only_maintained_sources(config: Config, tree: Path):
    assert _discovered(config, tree) == KEPT_FILES


def test_full_pmd_scan_receives_only_maintained_sources(config: Config, tree: Path):
    rule = _rule(PMDDuplicatesRule, config, tree)

    assert rule._run(tree).status == RuleStatus.OK
    assert rule.listed_files == KEPT_FILES


@pytest.mark.parametrize("rule_class", PATH_GLOB_RULES)
def test_scoped_targets_drop_archives(rule_class, config: Config, tree: Path):
    rule = _rule(rule_class, config, tree, filter_files=ARCHIVE_FILES | KEPT_FILES)

    assert {to_relative_posix(path, tree) for path in rule._filtered_paths(('.py',))} == KEPT_FILES


@pytest.mark.parametrize("rule_class", PATH_GLOB_RULES)
def test_archive_only_selection_never_starts_the_tool(rule_class, config: Config, tree: Path):
    rule = _rule(rule_class, config, tree, filter_files=ARCHIVE_FILES)

    assert rule._run(tree).status == RuleStatus.OK
    assert rule.commands == []


@pytest.mark.parametrize("rule_class", TOOL_RULES)
def test_scoped_targets_drop_every_excluded_folder_through_discovery(rule_class, config: Config, tree: Path):
    # The CLI intersects changed files with discovery before a rule sees them.
    candidates = (ARCHIVE_FILES | VENV_FILES | KEPT_FILES) & _discovered(config, tree)
    rule = _rule(rule_class, config, tree, filter_files=candidates)

    assert {to_relative_posix(path, tree) for path in rule._filtered_paths(('.py',))} == KEPT_FILES


@pytest.mark.parametrize("rule_class", TOOL_RULES)
def test_excluded_only_selection_does_not_fall_back_to_a_full_scan(rule_class, config: Config, tree: Path):
    candidates = (ARCHIVE_FILES | VENV_FILES) & _discovered(config, tree)
    rule = _rule(rule_class, config, tree, filter_files=candidates)

    assert rule._run(tree).status == RuleStatus.OK
    assert rule.commands == []


@pytest.mark.parametrize("rule_name", ["max_lines_per_file", *(rule.rule_name for rule in PATH_GLOB_RULES)])
@pytest.mark.parametrize(("path", "excluded"), [
    ("tickets/done/x.py", True),
    ("nested\\tickets\\x.py", True),
    ("tmp\\x.py", True),
    ("nested/tmp/x.py", True),
    ("tickets_archive/x.py", False),
    ("nested\\tmp_helpers\\x.py", False),
    ("tickets.py", False),
])
def test_path_glob_analyzers_carry_the_archive_policy(rule_name: str, path: str, excluded: bool, config: Config):
    patterns = resolve_exclude_patterns(config.get_rule(rule_name)["exclude_patterns"], ["python"])

    assert config.is_rule_enabled(rule_name)
    assert matches_exclude_pattern(path, patterns) is excluded


def test_semgrep_excludes_archives_by_directory_name(config: Config):
    patterns = config.get_rule("semgrep_analyze")["exclude_patterns"]

    assert config.is_rule_enabled("semgrep_analyze")
    assert {"tickets", "tmp", "venv", ".venv"} <= set(patterns)
    assert not [pattern for pattern in patterns if "/" in pattern]
