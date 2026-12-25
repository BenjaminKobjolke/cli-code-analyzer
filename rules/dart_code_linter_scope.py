"""Resolve filtered Dart files to the smallest safe analyzer folders."""

import os
from dataclasses import dataclass
from pathlib import Path

# dart_code_linter never measures these, in a full run either.
GENERATED_SUFFIXES = (".g.dart", ".freezed.dart")


@dataclass(frozen=True)
class DartAnalysisScope:
    """A filtered file selection and the folders needed to analyze it."""

    filtered: bool
    files: tuple[Path, ...] | None
    directories: tuple[Path, ...]
    original_analyze_path: str

    def command_paths(self, working_dir: Path) -> tuple[str, ...]:
        """Return cwd-relative arguments, protecting paths that look like options."""
        if not self.filtered:
            return (self.original_analyze_path,)
        paths = self.directories
        values = []
        for path in paths:
            try:
                argument = os.path.relpath(path, working_dir)
            except ValueError:
                argument = str(path)
            # The linter reads folders as glob patterns, where a backslash escapes and matches no files.
            argument = argument.replace(os.sep, "/")
            if argument.startswith("-"):
                argument = f"./{argument}"
            values.append(argument)
        return tuple(values)


def select_analysis_scope(
    candidates: list[Path] | None,
    analyze_path: str,
    working_dir: Path,
) -> DartAnalysisScope:
    """Keep whole-project mode distinct from a filtered scope with no Dart files."""
    root = Path(analyze_path)
    if not root.is_absolute():
        root = working_dir / root
    root = root.resolve()
    if candidates is None:
        return DartAnalysisScope(False, None, (root,), analyze_path)

    selected: set[Path] = set()
    for candidate in candidates:
        path = candidate.resolve()
        is_measured = path.suffix.lower() == ".dart" and not path.name.endswith(GENERATED_SUFFIXES)
        if is_measured and path.is_relative_to(root):
            selected.add(path)

    directories: list[Path] = []
    for parent in sorted({_folder_with_root_options(path.parent, root) for path in selected},
                         key=lambda path: path.as_posix().casefold()):
        if not any(parent.is_relative_to(ancestor) for ancestor in directories):
            directories.append(parent)
    return DartAnalysisScope(True, tuple(sorted(selected)), tuple(directories), analyze_path)


def _folder_with_root_options(folder: Path, root: Path) -> Path:
    """Broaden above nested analysis options, which a full run of root does not apply."""
    result = folder
    while folder != root:
        if (folder / "analysis_options.yaml").is_file():
            result = folder.parent
        folder = folder.parent
    return result


def canonical_report_path(raw_path: str, package_root: Path) -> Path:
    """Resolve a report path to a canonical package file identity."""
    normalized = raw_path.replace("\\", os.sep).replace("/", os.sep)
    path = Path(normalized)
    if not path.is_absolute():
        path = package_root / path
    return path.resolve()

