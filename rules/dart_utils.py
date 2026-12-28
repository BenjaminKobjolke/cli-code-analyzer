"""
Shared Dart/Flutter utilities for import parsing and file collection.
"""

import os
import re
from pathlib import Path

import yaml

DART_SKIP_DIRECTORIES = frozenset({'.dart_tool', 'build', '.git', 'ios', 'android',
                                   'web', 'linux', 'macos', 'windows'})
PUBSPEC_NAME = 'pubspec.yaml'


def has_flutter_dependency(package_root: Path) -> bool:
    """Whether the package declares Flutter as a dependency."""
    with (package_root / PUBSPEC_NAME).open(encoding="utf-8") as stream:
        pubspec = yaml.safe_load(stream) or {}
    if not isinstance(pubspec, dict):
        raise ValueError("Expected a pubspec mapping")
    return 'flutter' in pubspec.get('dependencies', {}) or 'flutter' in pubspec.get('dev_dependencies', {})


def find_enclosing_dart_package(directory: Path) -> Path | None:
    """Find the nearest Dart package containing the working directory."""
    for candidate in (directory, *directory.parents):
        if (candidate / PUBSPEC_NAME).is_file():
            return candidate
    return None


def dart_analysis_package_roots(base_path: Path) -> list[Path]:
    """Use the enclosing package or discover the packages in a rootless project."""
    enclosing = find_enclosing_dart_package(base_path)
    if enclosing is not None:
        return [enclosing]
    return find_dart_package_roots(base_path)


def find_dart_package_roots(base_path: Path) -> list[Path]:
    """Find pub packages without descending into a package's nested directories."""
    roots = []

    def raise_walk_error(error: OSError) -> None:
        raise error

    for root, dirs, _ in os.walk(base_path, onerror=raise_walk_error):
        current = Path(root)
        if (current / PUBSPEC_NAME).is_file():
            roots.append(current)
            dirs.clear()
            continue
        dirs[:] = [name for name in dirs
                   if name not in DART_SKIP_DIRECTORIES
                   and name != 'node_modules'
                   and not name.startswith('.')]

    return sorted(roots)


def collect_project_dart_files(project_root: Path) -> list[Path]:
    """All .dart files of a project, skipping build, cache and platform folders."""
    files = []

    def raise_walk_error(error: OSError) -> None:
        raise error

    for root, dirs, names in os.walk(project_root, onerror=raise_walk_error):
        dirs[:] = [name for name in dirs if name not in DART_SKIP_DIRECTORIES]
        files.extend(Path(root) / name for name in names if name.endswith('.dart'))
    return sorted(files)


def get_package_name(project_root: Path) -> str | None:
    """Read the package name from pubspec.yaml.

    Args:
        project_root: Path to the project root containing pubspec.yaml

    Returns:
        Package name string or None if not found
    """
    pubspec_path = project_root / PUBSPEC_NAME
    if not pubspec_path.exists():
        return None
    try:
        with open(pubspec_path, encoding='utf-8') as f:
            data = yaml.safe_load(f)
        return data.get('name') if data else None
    except Exception:
        return None


def parse_imports(file_path: Path) -> list[dict]:
    """Parse import/export/part statements from a Dart file.

    Args:
        file_path: Path to the .dart file

    Returns:
        List of dicts with keys: type ('import'|'export'|'part'), uri, line
    """
    results = []
    pattern = re.compile(
        r"^\s*(import|export|part)\s+'([^']+)'\s*;", re.MULTILINE
    )
    try:
        content = file_path.read_text(encoding='utf-8', errors='replace')
    except Exception:
        return results

    for match in pattern.finditer(content):
        stmt_type = match.group(1)
        uri = match.group(2)
        line = content[:match.start()].count('\n') + 1
        results.append({'type': stmt_type, 'uri': uri, 'line': line})

    return results


def resolve_package_import(uri: str, package_name: str, project_root: Path) -> Path | None:
    """Resolve a package: import URI to a local file path.

    Only resolves imports for the project's own package.

    Args:
        uri: The import URI (e.g., 'package:myapp/widgets/foo.dart')
        package_name: The project's package name from pubspec.yaml
        project_root: Path to the project root

    Returns:
        Resolved Path or None if not a local package import
    """
    prefix = f'package:{package_name}/'
    if not uri.startswith(prefix):
        return None
    relative = uri[len(prefix):]
    resolved = project_root / 'lib' / relative
    return resolved if resolved.exists() else None


def resolve_relative_import(uri: str, importing_file: Path) -> Path | None:
    """Resolve a relative import URI to an absolute file path.

    Args:
        uri: The relative import URI (e.g., '../models/user.dart')
        importing_file: Path to the file containing the import

    Returns:
        Resolved Path or None if the file doesn't exist
    """
    if uri.startswith('dart:') or uri.startswith('package:'):
        return None
    resolved = (importing_file.parent / uri).resolve()
    return resolved if resolved.exists() else None


def collect_dart_files(directory: Path, exclude_patterns: list[str] | None = None) -> list[Path]:
    """Collect all .dart files in a directory, applying exclusion patterns.

    Args:
        directory: Directory to search
        exclude_patterns: List of glob patterns to exclude (e.g., ['*.g.dart', '*.freezed.dart'])

    Returns:
        List of Path objects for matching .dart files
    """
    if not directory.exists():
        return []

    exclude_patterns = exclude_patterns or []
    files = []

    for dart_file in directory.rglob('*.dart'):
        excluded = False
        for pattern in exclude_patterns:
            if dart_file.match(pattern):
                excluded = True
                break
        if not excluded:
            files.append(dart_file)

    return sorted(files)
