"""Fingerprint the package and analyzer options used by a Flutter analysis."""

import hashlib
import json
import os
import stat
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatch
from glob import has_magic
from pathlib import Path

import yaml

from rules.dart_analysis_config import (
    analysis_option_includes,
    read_dart_yaml,
    read_package_config,
)
from rules.dart_utils import PUBSPEC_NAME, dart_analysis_package_roots

_OPTIONS_NAME = "analysis_options.yaml"
_PUBSPEC_OVERRIDES_NAME = "pubspec_overrides.yaml"
_LOCK_NAME = "pubspec.lock"
_PACKAGE_CONFIG = Path(".dart_tool/package_config.json")


@dataclass(frozen=True)
class _FileInput:
    target: Path
    data: bytes


class _InputFiles:
    """Read each candidate once and retain the distinction between absent and empty."""

    def __init__(self) -> None:
        self._files: dict[Path, _FileInput | None] = {}
        self._targets: dict[Path, _FileInput] = {}

    def get(self, path: Path) -> _FileInput | None:
        if path not in self._files:
            self._files[path] = self._read(path)
        return self._files[path]

    def require(self, path: Path) -> _FileInput:
        item = self.get(path)
        if item is None:
            raise ValueError(f"Missing Dart analysis input: {path}")
        return item

    def _read(self, path: Path) -> _FileInput | None:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        target = path.resolve(strict=True)
        if target not in self._targets:
            if not target.is_file():
                raise ValueError(f"Expected a regular file: {path}")
            self._targets[target] = _FileInput(target, target.read_bytes())
        return self._targets[target]

    def digest(self) -> str:
        records = [
            (path.as_posix(), None if item is None
             else (item.target.as_posix(), hashlib.sha256(item.data).hexdigest()))
            for path, item in sorted(self._files.items())
        ]
        encoded = json.dumps(records, separators=(",", ":")).encode("ascii")
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class _DirectoryContext:
    """Closest Dart manifest, package config and options along a directory path."""

    manifest: Path | None = None
    package_config: Path | None = None
    options: Path | None = None

    def in_directory(self, directory: Path, inputs: _InputFiles) -> "_DirectoryContext":
        manifest = directory / PUBSPEC_NAME
        package_config = directory / _PACKAGE_CONFIG
        options = directory / _OPTIONS_NAME
        return _DirectoryContext(
            manifest if inputs.get(manifest) is not None else self.manifest,
            package_config if inputs.get(package_config) is not None else self.package_config,
            options if inputs.get(options) is not None else self.options,
        )


def capture_flutter_inputs(base_path: Path, source_files: Iterable[Path]) -> str | None:
    """Fingerprint Flutter configuration using the complete discovered Dart source set."""
    inputs = _InputFiles()
    try:
        base = Path(os.path.abspath(base_path))
        if base.is_file():
            base = base.parent
        if not base.is_dir():
            return None
        scopes = _analysis_directories(base, source_files)
        directories = _resolve_workspace_directories(scopes, inputs)
        contexts = _directory_contexts(directories, inputs)
        _capture_configuration(base, scopes, contexts, inputs)
        return inputs.digest()
    except (OSError, RuntimeError, TypeError, ValueError, yaml.YAMLError):
        return None


def _analysis_directories(base: Path, source_files: Iterable[Path]) -> set[Path]:
    directories = {base, *dart_analysis_package_roots(base)}
    for path in source_files:
        if path.suffix == ".dart":
            directories.add(Path(os.path.abspath(path)).parent)
    return directories


def _add_ancestry(directories: set[Path], start: Path) -> list[Path]:
    added: list[Path] = []
    for directory in (start, *start.parents):
        if directory in directories:
            break
        directories.add(directory)
        added.append(directory)
    return added


def _resolve_workspace_directories(scopes: set[Path], inputs: _InputFiles) -> set[Path]:
    directories: set[Path] = set()
    pending = [parent for scope in sorted(scopes) for parent in _add_ancestry(directories, scope)]
    while pending:
        directory = pending.pop()
        inputs.get(directory / _LOCK_NAME)
        for member in _workspace_members(directory, inputs):
            scopes.add(member)
            pending.extend(_add_ancestry(directories, member))
    return directories


def _workspace_members(directory: Path, inputs: _InputFiles) -> Iterable[Path]:
    manifest = inputs.get(directory / PUBSPEC_NAME)
    if manifest is None:
        return
    config = read_dart_yaml(manifest.data)
    overrides = inputs.get(directory / _PUBSPEC_OVERRIDES_NAME)
    if overrides is not None:
        config.update(read_dart_yaml(overrides.data))
    if "workspace" not in config:
        return
    patterns = config["workspace"]
    if not isinstance(patterns, list):
        raise ValueError("Expected workspace package paths")
    for pattern in patterns:
        yield from _workspace_matches(directory, pattern, inputs)


def _workspace_matches(directory: Path, pattern: object, inputs: _InputFiles) -> Iterable[Path]:
    if not isinstance(pattern, str) or not pattern or any(char in pattern for char in "\\{}"):
        raise ValueError("Unsupported Dart workspace path")
    relative = Path(pattern)
    if relative.anchor or not relative.parts or ".." in relative.parts:
        raise ValueError("Expected a workspace path below the pubspec")

    wildcard = has_magic(pattern)
    candidates = _workspace_glob(directory, relative.parts) if wildcard else (directory / relative,)
    workspace_root = directory.resolve(strict=True)
    for candidate in candidates:
        if wildcard and candidate == directory:
            continue
        target = candidate.resolve()
        if target == workspace_root or not target.is_relative_to(workspace_root):
            raise ValueError(f"Workspace member leaves the workspace: {candidate}")
        if inputs.get(candidate / PUBSPEC_NAME) is None:
            if wildcard:
                continue
            raise ValueError(f"Missing workspace member: {candidate}")
        yield candidate


def _workspace_glob(directory: Path, parts: tuple[str, ...]) -> Iterable[Path]:
    # Path.glob suppresses scan errors, which could hide an unreadable workspace member.
    if not parts:
        yield directory
        return
    part, rest = parts[0], parts[1:]
    if part == "**":
        yield from _workspace_glob(directory, rest)
    elif "**" in part:
        raise ValueError(f"Unsupported recursive workspace pattern: {part}")

    candidates = directory.iterdir() if has_magic(part) else (directory / part,)
    canonical = directory.resolve(strict=True)
    for candidate in candidates:
        if not fnmatch(candidate.name, part) or not _is_directory(candidate):
            continue
        if candidate.resolve(strict=True) != canonical / candidate.name:
            raise ValueError(f"Ambiguous directory in workspace pattern: {candidate}")
        yield from _workspace_glob(candidate, parts if part == "**" else rest)


def _is_directory(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except FileNotFoundError:
        return False


def _directory_contexts(
    directories: set[Path], inputs: _InputFiles,
) -> dict[Path, _DirectoryContext]:
    contexts: dict[Path, _DirectoryContext] = {}
    empty = _DirectoryContext()
    for directory in sorted(directories, key=lambda path: len(path.parts)):
        inherited = contexts.get(directory.parent, empty)
        contexts[directory] = inherited.in_directory(directory, inputs)
    return contexts


def _capture_configuration(
    base: Path, scopes: set[Path], contexts: dict[Path, _DirectoryContext], inputs: _InputFiles,
) -> None:
    options = _OptionsInputs(inputs)
    for folder, context in contexts.items():
        # A nested context can exclude descendants even when they have nearer options.
        has_local_config = (context.options == folder / _OPTIONS_NAME
                            or context.package_config == folder / _PACKAGE_CONFIG)
        if folder not in scopes and not (has_local_config and folder.is_relative_to(base)):
            continue
        if context.manifest is not None and context.package_config is None:
            raise ValueError(f"Missing package config for {folder}")
        options.capture(context)


class _OptionsInputs:
    """Collect include graphs separately for each effective package map."""

    def __init__(self, inputs: _InputFiles) -> None:
        self._inputs = inputs
        self._maps: dict[Path | None, dict[str, Path]] = {None: {}}
        self._seen: set[tuple[Path, Path | None]] = set()
        self._active: set[Path] = set()

    def capture(self, context: _DirectoryContext) -> None:
        config = context.package_config
        if config is not None and config not in self._maps:
            self._maps[config] = read_package_config(self._inputs.require(config).data, config)
        if context.options is not None:
            self._visit(context.options, config)

    def _visit(self, path: Path, config: Path | None) -> None:
        key = path, config
        item = self._inputs.require(path)
        if item.target in self._active:
            raise ValueError(f"Cyclic Dart analysis options include: {path}")
        if key in self._seen:
            return
        self._active.add(item.target)
        for included in analysis_option_includes(item.data, path, self._maps[config]):
            self._visit(included, config)
        self._active.remove(item.target)
        self._seen.add(key)
