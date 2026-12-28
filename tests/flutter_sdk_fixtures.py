"""Temporary Flutter and Dart SDK layouts shared by unit and CLI tests."""

import json
import os
import sys
from pathlib import Path

import pytest

FLUTTER_VERSION = "3.47.4"
FRAMEWORK_REVISION = "1" * 40
NATIVE_STUB = b"MZfixture" if os.name == "nt" else b"\x7fELFfixture"
if sys.platform == "darwin":
    NATIVE_STUB = b"\xcf\xfa\xed\xfefixture"
DART_BINARY = "dart.exe" if os.name == "nt" else "dart"
DART_LAUNCHER = "dart.bat" if os.name == "nt" else "dart"
FLUTTER_LAUNCHER = "flutter.bat" if os.name == "nt" else "flutter"
SHARED_SCRIPT = "shared.bat" if os.name == "nt" else "shared.sh"
FVM_BINARY = "fvm.exe" if os.name == "nt" else "fvm"


def write_fixture(path: Path, data: str | bytes, *, executable: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    if executable:
        path.chmod(0o755)
    return path


def make_dart_sdk(root: Path) -> Path:
    write_fixture(root / "version", "3.13.3\n")
    write_fixture(root / "revision", "2" * 40)
    return write_fixture(root / "bin" / DART_BINARY, NATIVE_STUB, executable=True)


def make_flutter_sdk(root: Path, version: str = FLUTTER_VERSION) -> Path:
    for launcher in (FLUTTER_LAUNCHER, DART_LAUNCHER):
        write_fixture(root / "bin" / launcher, f"fixture launcher using internal/{SHARED_SCRIPT}", executable=True)
    write_fixture(root / "bin/internal" / SHARED_SCRIPT, "fixture shared script")
    write_fixture(root / "bin/cache/flutter.version.json", json.dumps({
        "frameworkVersion": version, "frameworkRevision": FRAMEWORK_REVISION,
        "dartSdkVersion": "3.13.3",
    }))
    write_fixture(root / "bin/cache/flutter_tools.snapshot", b"Flutter snapshot")
    make_dart_sdk(root / "bin/cache/dart-sdk")
    return root


def pin_flutter(directory: Path, version: str = FLUTTER_VERSION, **options: str) -> Path:
    return write_fixture(directory / ".fvmrc", json.dumps({"flutter": version, **options}))


def link_fixture(path: Path, target: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as error:
        pytest.skip(f"Creating symlinks is unavailable: {error}")


def unlink_fixture_directory(path: Path) -> None:
    if os.name == "nt":
        path.rmdir()
    else:
        path.unlink()
