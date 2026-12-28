"""Identify native Dart and stock Flutter SDK layouts from on-disk files."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from rules.dart_analysis_config import read_dart_json
from rules.dart_sdk_selection import SDK_VERSION_PATTERN, SdkTool
from rules.sdk_fingerprint import SdkFingerprint, is_native_executable

_DART_BINARY = "dart.exe" if os.name == "nt" else "dart"
_FLUTTER_CACHE = Path("bin/cache")
_SHARED_SCRIPT = "shared.bat" if os.name == "nt" else "shared.sh"
_GIT_REVISION = re.compile(r"[0-9a-f]{7,64}")
_DART_ANALYSIS_FILES = (
    "bin/snapshots/analysis_server.dart.snapshot",
    "bin/snapshots/analysis_server_aot.dart.snapshot",
    "bin/snapshots/dartdev.dart.snapshot",
    "bin/snapshots/dartdev_aot.dart.snapshot",
)


@dataclass(frozen=True)
class FlutterVersion:
    version: str
    revision: str
    dart_version: str | None


def flutter_launcher_name(tool: SdkTool) -> str:
    return tool.value + (".bat" if os.name == "nt" else "")


def capture_direct_sdk(tool: SdkTool, launcher: Path, evidence: SdkFingerprint) -> None:
    target = evidence.file(launcher)
    if tool is SdkTool.DART and target is not None and is_native_executable(target):
        _capture_dart_sdk(launcher, evidence)
    else:
        capture_flutter_sdk(tool, launcher, evidence)


def capture_flutter_sdk(tool: SdkTool, launcher: Path, evidence: SdkFingerprint, *,
                        expected_root: Path | None = None) -> FlutterVersion:
    root = _flutter_root(tool, launcher, evidence)
    if expected_root is not None and root != expected_root:
        raise ValueError("Flutter launcher belongs to another installation")
    cache = root / _FLUTTER_CACHE
    version = _flutter_version(cache, evidence)
    _capture_flutter_git(root, version.revision, evidence)
    bundled_dart = evidence.directory(cache / "dart-sdk")
    if bundled_dart is None:
        raise ValueError("Bundled Dart SDK is unavailable")
    dart = _capture_dart_sdk(bundled_dart / "bin" / _DART_BINARY, evidence, expected_root=bundled_dart)
    if version.dart_version is not None and version.dart_version != dart:
        raise ValueError("Bundled Dart version disagrees with Flutter SDK metadata")
    for path in ("flutter_tools.snapshot", "engine.stamp", "engine-dart-sdk.stamp"):
        evidence.file(cache / path, optional=True)
    return version


def _flutter_root(tool: SdkTool, launcher: Path, evidence: SdkFingerprint) -> Path:
    target = evidence.file(launcher)
    if target is None or target.parent.name.lower() != "bin" or target.name.lower() != flutter_launcher_name(tool):
        raise ValueError("Launcher is not in a Flutter SDK layout")
    if os.name == "nt" and launcher.parent.resolve(strict=True) != target.parent:
        raise ValueError("A batch launcher cannot locate Flutter through a file symlink")
    if os.name != "nt" and not os.access(target, os.X_OK):
        raise ValueError("Flutter launcher is not executable")
    script = (evidence.read(launcher) or b"").lower().replace(b"\\", b"/")
    if f"internal/{_SHARED_SCRIPT}".encode() not in script:
        raise ValueError("Flutter launcher is an unresolved wrapper")
    evidence.file(target.parent / "internal" / _SHARED_SCRIPT)
    return target.parent.parent


def _flutter_version(cache: Path, evidence: SdkFingerprint) -> FlutterVersion:
    metadata = read_dart_json(evidence.read(cache / "flutter.version.json") or b"")
    version = metadata.get("frameworkVersion", metadata.get("flutterVersion"))
    revision = metadata.get("frameworkRevision")
    if not isinstance(version, str) or not SDK_VERSION_PATTERN.fullmatch(version):
        raise ValueError("Flutter version metadata is unavailable")
    if "flutterVersion" in metadata and metadata["flutterVersion"] != version:
        raise ValueError("Flutter metadata disagrees about the installed version")
    if not isinstance(revision, str) or not _GIT_REVISION.fullmatch(revision):
        raise ValueError("Flutter revision metadata is unavailable")
    dart = metadata.get("dartSdkVersion")
    if dart is not None and (not isinstance(dart, str) or not dart.split()):
        raise ValueError("Invalid bundled Dart version metadata")
    return FlutterVersion(version, revision, dart.split()[0] if isinstance(dart, str) else None)


def _capture_dart_sdk(binary: Path, evidence: SdkFingerprint, *, expected_root: Path | None = None) -> str:
    actual = evidence.file(binary)
    if (actual is None or actual.name.lower() != _DART_BINARY or actual.parent.name.lower() != "bin"
            or not is_native_executable(actual)):
        raise ValueError("Dart launcher is not in a native Dart SDK layout")
    root = actual.parent.parent
    if expected_root is not None and root != expected_root:
        raise ValueError("Bundled Dart binary belongs to another installation")
    version = (evidence.read(root / "version") or b"").decode("ascii").strip()
    if not SDK_VERSION_PATTERN.fullmatch(version):
        raise ValueError("Dart version metadata is unavailable")
    evidence.file(root / "revision", optional=True)
    for name in _DART_ANALYSIS_FILES:
        evidence.file(root / name, optional=True)
    return version


def _capture_flutter_git(root: Path, framework_revision: str, evidence: SdkFingerprint) -> None:
    dot_git = root / ".git"
    if dot_git.is_file():
        gitfile = (evidence.read(dot_git) or b"").decode().strip()
        prefix, separator, path = gitfile.partition(": ")
        if prefix != "gitdir" or not separator or not path:
            raise ValueError("Invalid Flutter SDK Git directory")
        dot_git = root / path
    git_dir = evidence.directory(dot_git, optional=dot_git == root / ".git")
    if git_dir is None:
        return
    head = (evidence.read(git_dir / "HEAD") or b"").decode("ascii").strip()
    if head.startswith("ref: "):
        head = _read_git_ref(git_dir, head.removeprefix("ref: "), evidence)
    if not _GIT_REVISION.fullmatch(head) or not head.startswith(framework_revision):
        raise ValueError("Flutter framework revision disagrees with the SDK checkout")


def _read_git_ref(git_dir: Path, ref: str, evidence: SdkFingerprint) -> str:
    if not re.fullmatch(r"refs/(?:[a-zA-Z0-9_.\-/]+)", ref) or any(
        part in {"", ".", ".."} for part in ref.split("/")
    ):
        raise ValueError("Unsupported Flutter SDK Git reference")
    common = evidence.read(git_dir / "commondir", optional=True)
    ref_dir = git_dir / common.decode().strip() if common else git_dir
    loose = evidence.read(ref_dir / ref, optional=True)
    if loose is not None:
        return loose.decode("ascii").strip()
    packed = evidence.read(ref_dir / "packed-refs") or b""
    for line in packed.decode().splitlines():
        revision, _, name = line.partition(" ")
        if name == ref:
            return revision
    raise ValueError("Flutter SDK Git reference is unavailable")
