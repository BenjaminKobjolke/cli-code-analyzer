"""Describe actual Dart linter batches within the watcher's line excerpt limit."""

import os
from dataclasses import dataclass
from pathlib import PurePath

METRICS_EXIT_CODES = frozenset({0, 1, 2, 3})
_MAX_LINE_LENGTH = 200
_MAX_PACKAGE_LENGTH = 36
_ELLIPSIS = "..."


@dataclass(frozen=True)
class DartLinterExecution:
    """Display context shared by the batches in one pass over a package."""

    analysis_root: PurePath
    package_root: PurePath
    selected_count: int | None
    fallback: bool = False

    def format_batch(
        self, index: int, total: int, targets: list[str], *, elapsed: float | None = None,
        returncode: int | None = None, report_file_count: int | None = None,
    ) -> str:
        """Render scope, subprocess timing, and validated report coverage before the path preview."""
        selected = "all" if self.selected_count is None else str(self.selected_count)
        fallback = "yes" if self.fallback else "no"
        phase = "start"
        timing = ""
        if elapsed is not None:
            phase = "done" if returncode in METRICS_EXIT_CODES else "failed"
            exit_label = "error" if returncode is None else str(returncode)
            report_files = "unavailable" if report_file_count is None else str(report_file_count)
            timing = f" elapsed={elapsed:.3f}s exit={exit_label} report_files={report_files}"
        package = _abbreviate(_relative_label(self.package_root, self.analysis_root), _MAX_PACKAGE_LENGTH)
        prefix = (f"Dart Code Linter {phase} batch={index}/{total} selected={selected} fallback={fallback}"
                  f"{timing} package={package} targets={len(targets)} [")
        preview = ", ".join(_relative_label(self.package_root / target, self.package_root) for target in targets)
        return f"{prefix}{_abbreviate(preview, _MAX_LINE_LENGTH - len(prefix) - 1)}]"


def _relative_label(path: PurePath, root: PurePath) -> str:
    try:
        relative = os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return "<relative unavailable>"
    return "".join(character if character.isprintable() else "?" for character in relative)


def _abbreviate(label: str, limit: int) -> str:
    if len(label) <= limit:
        return label
    return label[:limit - len(_ELLIPSIS)] + _ELLIPSIS
