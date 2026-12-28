"""Read-only snapshots of common analysis inputs used to validate saved results."""

import hashlib
import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from analyzer_fingerprint import ANALYZER_ROOT, compute_analyzer_hash
from config import Config
from exception_baseline import baseline_digest, baseline_path_for
from models import LogLevel

CACHE_INPUTS_VERSION = 2


@dataclass(frozen=True)
class SourceInputs:
    """Identity of the complete discovered source set."""

    digest: str
    newest_mtime: float


@dataclass(frozen=True)
class BaselineInput:
    """Identity of the active baseline, whose file may be absent."""

    path: str
    digest: str | None


@dataclass(frozen=True)
class FlutterCacheInputs:
    """Identities of the Flutter project configuration and the selected SDKs."""

    package_hash: str
    sdk_hash: str


@dataclass(frozen=True)
class CacheInputs:
    """Versioned identity of the common inputs to one analysis."""

    base_path: str
    languages: tuple[str, ...]
    rules_path: str
    rules_hash: str
    analyzer_hash: str
    cli_log_level: LogLevel | None
    sources: SourceInputs
    baseline: BaselineInput | None
    flutter: FlutterCacheInputs | None = None
    version: int = CACHE_INPUTS_VERSION

    @property
    def includes_flutter(self) -> bool:
        return any(language.lower() == "flutter" for language in self.languages)

    @property
    def is_complete(self) -> bool:
        return self.version == CACHE_INPUTS_VERSION and self.includes_flutter == (self.flutter is not None)


def capture_cache_inputs(
    config: Config,
    base_path: Path,
    languages: Iterable[str],
    current_files: Iterable[Path] | None,
    cli_log_level: LogLevel | None,
    *,
    analyzer_root: Path = ANALYZER_ROOT,
) -> CacheInputs | None:
    """Capture comparable inputs, or return None if any required input is unavailable."""
    if current_files is None:
        return None
    sources = capture_source_inputs(base_path, current_files)
    if sources is None:
        return None
    try:
        # Exception paths and the companion baseline are relative to the supplied rules location.
        rules_path = Path(config.rules_file).absolute()
        if hash_file(rules_path) != config.rules_hash:
            return None
        return CacheInputs(
            base_path=base_path.resolve(strict=True).as_posix(),
            languages=tuple(languages),
            rules_path=rules_path.as_posix(),
            rules_hash=config.rules_hash,
            analyzer_hash=compute_analyzer_hash(analyzer_root),
            cli_log_level=cli_log_level,
            sources=sources,
            baseline=_capture_baseline(rules_path) if config.is_exception_growth_enabled() else None,
        )
    except (OSError, RuntimeError):
        return None


def _capture_baseline(rules_path: Path) -> BaselineInput:
    path = baseline_path_for(rules_path)
    return BaselineInput(path.as_posix(), baseline_digest(path))


def capture_source_inputs(base_path: Path | None, files: Iterable[Path]) -> SourceInputs | None:
    """Fingerprint paths, timestamps and contents in a stable order."""
    base = Path(os.path.abspath(base_path)) if base_path is not None else None
    try:
        records = sorted(_source_record(path, base) for path in files)
    except (OSError, RuntimeError):
        return None
    encoded = json.dumps(records, separators=(",", ":")).encode("ascii")
    newest_mtime_ns = max((record[2] for record in records), default=0)
    return SourceInputs(hashlib.sha256(encoded).hexdigest(), newest_mtime_ns / 1_000_000_000)


def _source_record(path: Path, base: Path | None) -> tuple[str, str, int, str]:
    absolute = Path(os.path.abspath(path))
    name = absolute.relative_to(base) if base and absolute.is_relative_to(base) else absolute
    # Keep both the discovered name and the target so renamed or retargeted links invalidate.
    target = path.resolve(strict=True)
    return name.as_posix(), target.as_posix(), target.stat().st_mtime_ns, hash_file(target)


def hash_file(path: Path) -> str:
    """Hash the bytes of a file without loading the entire file into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
