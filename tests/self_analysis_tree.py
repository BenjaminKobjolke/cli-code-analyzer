"""Shared source tree for the self-analysis exclusion tests.

Every file under an excluded directory is called ``excluded.py`` and every
other file ``kept.py``, so a leak is visible in any analyzer output.
"""

from pathlib import Path

RULES_FILE = Path(__file__).resolve().parents[1] / "code_analysis_rules.json"

ARCHIVE_FILES = frozenset({
    "tickets/excluded.py",
    "tickets/done/1/excluded.py",
    "nested/tickets/excluded.py",
    "tmp/excluded.py",
    "nested/tmp/excluded.py",
})
VENV_FILES = frozenset({
    "venv/excluded.py",
    "nested/venv/excluded.py",
    ".venv/excluded.py",
    "nested/.venv/excluded.py",
})
KEPT_FILES = frozenset({
    "kept.py",
    "nested/kept.py",
    "tickets_archive/kept.py",
    "tmp_helpers/kept.py",
    "venv_helpers/kept.py",
})


def write_tree(root: Path, content: str) -> Path:
    """Write the same content to every excluded and kept file below root."""
    for name in ARCHIVE_FILES | VENV_FILES | KEPT_FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root
