"""Read the Flutter SDK location selected by a pinned FVM project."""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from rules.dart_analysis_config import read_dart_json
from rules.dart_sdk_selection import (
    FVM_CONFIG,
    FVM_LEGACY_CONFIG,
    FVM_SDK_LINK,
    SDK_VERSION_PATTERN,
)
from rules.sdk_fingerprint import SdkFingerprint, is_native_executable

_FVM_CHANNELS = frozenset({"stable", "beta", "dev", "main", "master"})
_PINNED_REVISION = re.compile(r"[0-9a-f]{7,40}")


@dataclass(frozen=True)
class FvmInstallation:
    root: Path
    pin: str

    def matches(self, version: str, revision: str) -> bool:
        if self.pin in _FVM_CHANNELS:
            return True
        if _PINNED_REVISION.fullmatch(self.pin):
            return revision.startswith(self.pin)
        return version == self.pin


def capture_fvm_selection(working_dir: Path, evidence: SdkFingerprint,
                          launcher: Path | None) -> FvmInstallation | None:
    """Record selector presence even when command selection falls back to PATH."""
    links: set[Path] = set()
    for directory in (working_dir, *working_dir.parents):
        modern = evidence.read(directory / FVM_CONFIG, optional=True)
        legacy = evidence.read(directory / FVM_LEGACY_CONFIG, optional=True)
        if launcher is not None:
            link = evidence.directory(directory / FVM_SDK_LINK, optional=True)
            if link is not None:
                links.add(link)
        if modern is not None or legacy is not None:
            if launcher is None:
                return None
            _check_fvm_launcher(launcher, evidence)
            installation = _pinned_installation(modern, legacy, evidence)
            if links.difference({installation.root}):
                raise ValueError("FVM link disagrees with the pinned cache installation")
            return installation
    if launcher is not None:
        raise ValueError("FVM has no identifiable project pin")
    return None


def _check_fvm_launcher(path: Path, evidence: SdkFingerprint) -> None:
    executable = evidence.file(path)
    if executable is None or not is_native_executable(executable):
        raise ValueError("FVM launcher is an unresolved wrapper")
    for launcher in {path, executable}:
        if any(evidence.file(sidecar, optional=True) is not None for sidecar in (
            launcher.with_suffix(".shim"), launcher.with_suffix(launcher.suffix + ".shim"),
        )):
            raise ValueError("FVM launcher redirects through a shim")


def _pinned_installation(modern: bytes | None, legacy: bytes | None,
                         evidence: SdkFingerprint) -> FvmInstallation:
    old = read_dart_json(legacy) if legacy is not None else {}
    current = read_dart_json(modern) if modern is not None else old
    pin = _setting(current, "flutter", "flutterSdkVersion")
    if pin is None or not (pin in _FVM_CHANNELS or SDK_VERSION_PATTERN.fullmatch(pin)
                           or _PINNED_REVISION.fullmatch(pin)):
        raise ValueError("FVM pin is absent or unsupported")
    old_pin = _setting(old, "flutter", "flutterSdkVersion")
    if old_pin is not None and pin != old_pin:
        raise ValueError("FVM selectors disagree about the pinned version")
    cache_path = _setting(current, "cachePath") or _configured_cache_path(evidence)
    cache_dir = Path(cache_path) if cache_path is not None else Path.home() / "fvm"
    if not cache_dir.is_absolute():
        raise ValueError("FVM cache location is not absolute")
    old_cache = _setting(old, "cachePath")
    if old_cache is not None and Path(old_cache) != cache_dir:
        raise ValueError("FVM selectors disagree about the cache location")
    root = evidence.directory(cache_dir / "versions" / pin)
    if root is None:
        raise ValueError("FVM installation is unavailable")
    return FvmInstallation(root, pin)


def _setting(document: dict[str, object], *keys: str) -> str | None:
    values: set[str] = set()
    for key in keys:
        if key in document:
            value = document[key]
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"Malformed FVM setting: {key}")
            values.add(value)
    if len(values) > 1:
        raise ValueError(f"Conflicting FVM setting: {keys[0]}")
    return next(iter(values), None)


def _configured_cache_path(evidence: SdkFingerprint) -> str | None:
    cache_path = os.environ.get("FVM_CACHE_PATH", os.environ.get("FVM_HOME"))
    if cache_path is not None:
        return cache_path
    config = evidence.read(_config_home() / "fvm" / FVM_CONFIG, optional=True)
    return _setting(read_dart_json(config), "cachePath") if config is not None else None


def _config_home() -> Path:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise ValueError("FVM configuration directory is unavailable")
        return Path(appdata)
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
