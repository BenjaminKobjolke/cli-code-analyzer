"""Full CLI scans with the repository's own config skip tickets, tmp and venvs.

Every fixture file holds a length, duplicate, Ruff and Semgrep finding, so each
analyzer must report exactly the kept files: an empty result fails too.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from path_utils import to_relative_posix
from tests.integration.test_pmd_languages import pmd_required
from tests.self_analysis_tree import KEPT_FILES, RULES_FILE, write_tree

ROOT = Path(__file__).resolve().parents[2]

SOURCE = "\n".join([
    "import os",
    "",
    "",
    "def check(a, b, c):",
    "    if a and b and c:",
    "        return 1",
    "    return 0",
    "",
    "",
    *(f"value_{number} = {number}" for number in range(300)),
    "",
])


def _requires(tool: str) -> pytest.MarkDecorator:
    return pytest.mark.skipif(shutil.which(tool) is None, reason=f"{tool} is not installed")


@pytest.mark.parametrize("analyzer", [
    "max_lines_per_file",
    pytest.param("pmd_duplicates", marks=pmd_required),
    pytest.param("ruff_analyze", marks=_requires("ruff")),
    pytest.param("semgrep_analyze", marks=_requires("semgrep")),
])
def test_full_scan_reports_only_maintained_sources(analyzer: str, tmp_path: Path):
    project = write_tree(tmp_path / "project", SOURCE)
    # A copy, because the exception baseline is written beside the rules file.
    rules = Path(shutil.copy(RULES_FILE, tmp_path))

    result = subprocess.run(
        [
            sys.executable, str(ROOT / "main.py"),
            "--language", "python",
            "--path", str(project),
            "--rules", str(rules),
            "--only-analyzer", analyzer,
            "--format", "json",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.stdout, result.stderr
    output = json.loads(result.stdout)
    assert not output.get("failures"), output["failures"]
    violations = output["violations"]
    assert {violation["rule_name"] for violation in violations} == {analyzer}
    assert {to_relative_posix(project / violation["file_path"], project) for violation in violations} == KEPT_FILES
    # PMD names the duplicate peer only in the message.
    assert not [violation for violation in violations if "excluded.py" in violation["message"]]
