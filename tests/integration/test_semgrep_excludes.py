"""Real Semgrep scans honor name and path-style exclude patterns.

Every source holds the same finding, so each scan must report exactly the kept
files: an empty result fails too. Separate `--exclude <pattern>` arguments break
the path-style cases on Windows.
"""

import json
import shutil
from pathlib import Path

import pytest

from logger import Logger
from models import RuleStatus
from path_utils import to_relative_posix
from rules import SemgrepAnalyzeRule
from rules.context import RuleContext

pytestmark = pytest.mark.skipif(shutil.which("semgrep") is None, reason="Semgrep executable is optional")

SCAN_TIMEOUT_SECONDS = 60
PYTHON_SOURCE = "def check(a, b, c):\n    if a and b and c:\n        return 1\n    return 0\n"
DART_SOURCE = "int check(bool a, bool b, bool c) {\n  if (a && b && c) {\n    return 1;\n  }\n  return 0;\n}\n"

ROOT_TICKETS = frozenset({"tickets/archived.py", "tickets/done/1/archived.py"})
NESTED_TICKETS = frozenset({"nested/tickets/archived.py"})
ALL_TICKETS = ROOT_TICKETS | NESTED_TICKETS
GENERATED = frozenset({"model.g.dart", "nested/model.g.dart"})
REGULAR = frozenset({"app.py", "nested/app.py", "model.dart", "nested/model.dart", "tickets_archive/app.py"})
ALL_FILES = REGULAR | ALL_TICKETS | GENERATED


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A target folder with spaces in its name, beside a source no scan may reach."""
    root = tmp_path / "project with spaces"
    for path in [tmp_path / "outside" / "outside.py", *(root / name for name in ALL_FILES)]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DART_SOURCE if path.suffix == ".dart" else PYTHON_SOURCE, encoding="utf-8")
    return root


def _scan(project: Path, patterns: list[str], filter_files: set[str] | None = None) -> tuple[set[str], int]:
    """Run the rule with the real tool; return the reported files and the number of tool runs."""
    rule = SemgrepAnalyzeRule(RuleContext(
        config={"exclude_patterns": patterns}, base_path=project,
        filter_files=filter_files, logger=Logger(quiet=True),
    ))
    run_tool = rule._run_subprocess
    outputs = []

    def record(cmd, cwd):
        result = run_tool(cmd, cwd, timeout=SCAN_TIMEOUT_SECONDS)
        outputs.append(result.stdout)
        return result

    rule._run_subprocess = record
    result = rule._run(project)

    assert result.status == RuleStatus.OK, result.message
    reported = {to_relative_posix(project / violation.file_path, project) for violation in result.violations}
    for output in outputs:
        document = json.loads(output)
        assert document["errors"] == []
        scanned = [to_relative_posix(project / path, project) for path in document["paths"]["scanned"]]
        # Equality also rejects paths outside the target and files scanned twice.
        assert sorted(scanned) == sorted(reported)
    return reported, len(outputs)


@pytest.mark.parametrize(("patterns", "excluded"), [
    pytest.param([], frozenset(), id="no-exclusion"),
    pytest.param(["**/tickets/**"], ALL_TICKETS, id="any-depth-tree"),
    pytest.param(["tickets/**"], ROOT_TICKETS, id="root-tree"),
    pytest.param(["**/tickets"], ALL_TICKETS, id="any-depth-folder"),
    pytest.param(["*.g.dart"], GENERATED, id="generated-files"),
    pytest.param(["tickets"], ALL_TICKETS, id="folder-name"),
    pytest.param(["**/tickets/**", "*.g.dart"], ALL_TICKETS | GENERATED, id="combined"),
])
def test_full_scan_reports_exactly_the_kept_files(project: Path, patterns: list[str], excluded: frozenset[str]):
    assert _scan(project, patterns) == (ALL_FILES - excluded, 1)


def test_selected_files_are_scanned_without_the_excluded_ones(project: Path):
    selection = {"app.py", "nested/model.dart", "tickets/archived.py", "nested/tickets/archived.py"}

    assert _scan(project, ["**/tickets/**"], selection) == ({"app.py", "nested/model.dart"}, 1)


def test_selection_of_only_excluded_files_starts_no_scan(project: Path):
    assert _scan(project, ["**/tickets/**"], set(ALL_TICKETS)) == (set(), 0)
