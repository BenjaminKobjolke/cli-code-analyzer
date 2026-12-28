"""Record selected SDK files and their resolved locations without running them."""

import hashlib
import json
import os
import stat
import sys
from collections.abc import Callable
from pathlib import Path

from cache_inputs import hash_file

_MACH_O_MAGIC = {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",
                 b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"}


class SdkFingerprint:
    """Keep file and directory resolution evidence for a single capture."""

    def __init__(self) -> None:
        self._locations: dict[Path, Path | None] = {}
        self._hashes: dict[Path, str] = {}
        self._contents: dict[Path, bytes] = {}

    def directory(self, path: Path, *, optional: bool = False) -> Path | None:
        return self._locate(path, stat.S_ISDIR, optional)

    def read(self, path: Path, *, optional: bool = False) -> bytes | None:
        target = self._locate(path, stat.S_ISREG, optional)
        if target is None:
            return None
        if target not in self._contents:
            self._contents[target] = target.read_bytes()
            self._hashes[target] = hashlib.sha256(self._contents[target]).hexdigest()
        return self._contents[target]

    def file(self, path: Path, *, optional: bool = False) -> Path | None:
        target = self._locate(path, stat.S_ISREG, optional)
        if target is not None and target not in self._hashes:
            self._hashes[target] = hash_file(target)
        return target

    def _locate(self, path: Path, valid_type: Callable[[int], bool], optional: bool) -> Path | None:
        try:
            path.lstat()
        except FileNotFoundError:
            if not optional:
                raise
            self._locations[path] = None
            return None
        target = path.resolve(strict=True)
        if not valid_type(target.stat().st_mode):
            raise ValueError(f"Unexpected SDK input type: {path}")
        self._locations[path] = target
        return target

    def digest(self) -> str:
        records = [
            (path.as_posix(), None if target is None else (target.as_posix(), self._hashes.get(target)))
            for path, target in sorted(self._locations.items())
        ]
        encoded = json.dumps(records, separators=(",", ":")).encode("ascii")
        return hashlib.sha256(encoded).hexdigest()


def is_native_executable(path: Path) -> bool:
    """Recognize the binary formats used by the supported SDK installations."""
    with path.open("rb") as stream:
        header = stream.read(4)
    if os.name == "nt":
        return header.startswith(b"MZ")
    if not os.access(path, os.X_OK):
        return False
    return header in _MACH_O_MAGIC if sys.platform == "darwin" else header == b"\x7fELF"
