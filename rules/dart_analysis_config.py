"""Read Dart YAML and map package and file URIs to local analysis inputs."""

import json
import os
import re
from pathlib import Path
from urllib.parse import SplitResult, unquote, urljoin, urlsplit
from urllib.request import url2pathname

import yaml

_BAD_URI_ESCAPE = re.compile(r"%(?![0-9a-f]{2})|%(?:2f|5c)", re.IGNORECASE)
_LANGUAGE_VERSION = re.compile(r"[0-9]+\.[0-9]+")
_PACKAGE_NAME = re.compile(r"[a-zA-Z0-9_]+")


def _unique_mapping(pairs: list[tuple[object, object]]) -> dict[object, object]:
    mapping: dict[object, object] = {}
    for key, value in pairs:
        if key in mapping:
            raise ValueError(f"Duplicate configuration key: {key!r}")
        mapping[key] = value
    return mapping


class _UniqueSafeLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys before a later value can hide an earlier one."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[object, object]:
        self.flatten_mapping(node)
        return _unique_mapping(self.construct_pairs(node, deep=deep))


def read_dart_yaml(data: bytes) -> dict[object, object]:
    """Read an unambiguous YAML mapping, allowing an empty document."""
    loader = _UniqueSafeLoader(data)
    try:
        value = loader.get_single_data()
    finally:
        loader.dispose()
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Expected a Dart YAML mapping")
    return value


def read_package_config(data: bytes, path: Path) -> dict[str, Path]:
    """Read a version 2 package map and resolve each package's library path."""
    document = read_dart_json(data)
    if type(document.get("configVersion")) is not int:
        raise ValueError("Missing package config version")
    packages = document.get("packages")
    if document["configVersion"] != 2 or not isinstance(packages, list):
        raise ValueError("Invalid package config")

    locations: dict[str, Path] = {}
    for entry in packages:
        if not isinstance(entry, dict):
            raise ValueError("Invalid package config entry")
        name = entry.get("name")
        if not isinstance(name, str) or not _PACKAGE_NAME.fullmatch(name) or name in locations:
            raise ValueError("Missing, invalid or duplicate package name")
        version = entry.get("languageVersion")
        if "languageVersion" in entry and (
            not isinstance(version, str) or not _LANGUAGE_VERSION.fullmatch(version)
        ):
            raise ValueError("Invalid package language version")
        root = _file_path(_parse_uri(entry.get("rootUri")), path.as_uri())
        libraries = _resolve_below(root, _parse_uri(entry.get("packageUri", "")))
        locations[name] = libraries
    return locations


def read_dart_json(data: bytes) -> dict[str, object]:
    """Read a JSON object and reject conflicting duplicate keys."""
    value = json.loads(data, object_pairs_hook=_unique_mapping)
    if not isinstance(value, dict):
        raise ValueError("Expected a Dart JSON object")
    return value


def analysis_option_includes(data: bytes, owner: Path, packages: dict[str, Path]) -> list[Path]:
    """Resolve scalar and list includes using the originating analysis context."""
    config = read_dart_yaml(data)
    if "include" not in config:
        return []
    setting = config["include"]
    references = setting if isinstance(setting, list) else [setting]
    return [_include_path(reference, owner, packages) for reference in references]


def _include_path(reference: object, owner: Path, packages: dict[str, Path]) -> Path:
    if not reference:
        raise ValueError(f"Empty analysis options include: {owner}")
    uri = _parse_uri(reference)
    if uri.scheme != "package":
        return _file_path(uri, owner.as_uri())
    name, _, relative = uri.path.partition("/")
    root = packages.get(name)
    if root is None or not relative:
        raise ValueError(f"Unresolved package include: {reference}")
    return _resolve_below(root, _parse_uri(relative))


def _parse_uri(value: object) -> SplitResult:
    if not isinstance(value, str) or _BAD_URI_ESCAPE.search(value):
        raise ValueError("Invalid Dart configuration URI")
    if value.startswith(" ") or any(char in value for char in "\\?#"):
        raise ValueError("Unsupported Dart configuration URI")
    if any(ord(char) < 32 for char in value):
        raise ValueError("Unsupported Dart configuration URI")
    uri = urlsplit(value)
    if uri.netloc or value.startswith("//"):
        raise ValueError("Nonlocal Dart configuration URI")
    unquote(uri.path, errors="strict")
    return uri


def _file_path(uri: SplitResult, base_uri: str) -> Path:
    if uri.scheme not in ("", "file"):
        raise ValueError("Expected a local file URI")
    if uri.scheme == "file" and not uri.path.startswith("/"):
        raise ValueError("Expected an absolute file URI")
    path = Path(url2pathname(urlsplit(urljoin(base_uri, uri.geturl())).path))
    if not path.is_absolute() or path.as_posix().startswith("//") or "\0" in str(path):
        raise ValueError("Expected an absolute local path")
    return Path(os.path.abspath(path))


def _resolve_below(root: Path, uri: SplitResult) -> Path:
    if uri.scheme or uri.path.startswith("/"):
        raise ValueError("Expected a package-relative path")
    path = _file_path(uri, root.as_uri().rstrip("/") + "/")
    if not path.is_relative_to(root):
        raise ValueError("Path leaves the package root")
    return path
