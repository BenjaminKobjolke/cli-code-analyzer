"""Tests for the Dart package and analysis-options inputs to the Flutter cache."""

import json
from pathlib import Path

import pytest

from flutter_cache_inputs import capture_flutter_inputs


def _write(base: Path, relative: str, content: str) -> Path:
    path = base / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _package_map(base: Path, *packages: dict[str, str]) -> Path:
    return _write(base, ".dart_tool/package_config.json", json.dumps({
        "configVersion": 2, "packages": packages,
    }))


def _package(base: Path, name: str = "app") -> Path:
    _write(base, "pubspec.yaml", f"name: {name}\n")
    _package_map(base, {"name": name, "rootUri": "../", "packageUri": "lib/"})
    return _write(base, f"lib/{name}.dart", "void main() {}\n")


@pytest.mark.parametrize(("relative", "body"), [
    ("pubspec.lock", "packages: {}\n"),
    ("pubspec_overrides.yaml", "dependency_overrides: {}\n"),
    ("analysis_options.yaml", "analyzer: {}\n"),
    ("lib/analysis_options.yaml", "linter: {}\n"),
])
def test_optional_inputs_change_on_creation_edit_and_removal(tmp_path, relative, body):
    source = _package(tmp_path)
    absent = capture_flutter_inputs(tmp_path, [source])
    assert absent is not None
    assert capture_flutter_inputs(tmp_path, [source]) == absent

    optional = _write(tmp_path, relative, body)
    present = capture_flutter_inputs(tmp_path, [source])
    assert present is not None and present != absent
    optional.write_text(body + "# changed\n", encoding="utf-8")
    edited = capture_flutter_inputs(tmp_path, [source])
    assert edited is not None and edited != present
    optional.unlink()
    assert capture_flutter_inputs(tmp_path, [source]) == absent


def test_standalone_dart_can_have_no_package_inputs(tmp_path):
    source = _write(tmp_path, "standalone.dart", "void main() {}\n")
    initial = capture_flutter_inputs(tmp_path, [source])
    assert initial is not None
    manifest = _write(tmp_path, "pubspec.yaml", "name: app\n")
    assert capture_flutter_inputs(tmp_path, [source]) is None
    manifest.unlink()
    assert capture_flutter_inputs(tmp_path, [source]) == initial


def test_parent_package_inputs_apply_to_deep_analysis_base(tmp_path):
    package = tmp_path / "app"
    _package(package)
    source = _write(package, "lib/src/main.dart", "void main() {}\n")
    options = _write(tmp_path, "analysis_options.yaml", "include: shared.yaml\n")
    included = _write(tmp_path, "shared.yaml", "analyzer: {}\n")
    base = source.parent
    first = capture_flutter_inputs(base, [source])
    assert first is not None

    included.write_text("analyzer: {}\n# changed\n", encoding="utf-8")
    second = capture_flutter_inputs(base, [source])
    assert second is not None and second != first
    _write(package, "pubspec.yaml", "name: app\nversion: 1.0.0\n")
    third = capture_flutter_inputs(base, [source])
    assert third is not None and third != second
    options.unlink()
    assert capture_flutter_inputs(base, [source]) not in (None, third)


def test_rootless_project_tracks_other_rule_packages(tmp_path):
    source = _package(tmp_path / "packages/a", "a")
    _package(tmp_path / "packages/b", "b")
    foreign = _write(tmp_path, "tools/python.py", "")
    first = capture_flutter_inputs(tmp_path, [source, foreign])
    assert first is not None
    assert capture_flutter_inputs(tmp_path, [foreign, source]) == first
    assert capture_flutter_inputs(tmp_path, [source]) == first

    _write(tmp_path, "packages/b/pubspec.lock", "packages: {}\n")
    assert capture_flutter_inputs(tmp_path, [source]) not in (None, first)


def test_workspace_tracks_shared_inputs_and_members_outside_the_analysis_base(tmp_path):
    _write(tmp_path, "pubspec.yaml", "name: workspace\nworkspace: [apps/main, shared/*]\n")
    app = tmp_path / "apps/main"
    _write(app, "pubspec.yaml", "name: app\nresolution: workspace\n")
    source = _write(app, "lib/app.dart", "void main() {}\n")
    _write(tmp_path, "shared/common/pubspec.yaml", "name: common\nresolution: workspace\n")
    _package_map(tmp_path, {"name": "app", "rootUri": "../apps/main", "packageUri": "lib/"})
    lock = _write(tmp_path, "pubspec.lock", "packages: {}\n")
    first = capture_flutter_inputs(app, [source])
    assert first is not None

    lock.write_text("packages: {}\n# changed\n", encoding="utf-8")
    second = capture_flutter_inputs(app, [source])
    assert second is not None and second != first
    _write(tmp_path, "shared/common/pubspec_overrides.yaml", "dependency_overrides: {}\n")
    third = capture_flutter_inputs(app, [source])
    assert third is not None and third != second
    _write(tmp_path, "shared/new/pubspec.yaml", "name: new\nresolution: workspace\n")
    assert capture_flutter_inputs(app, [source]) not in (None, third)


def test_unreadable_workspace_glob_cannot_hide_a_member(tmp_path, monkeypatch):
    source = _package(tmp_path)
    _write(tmp_path, "pubspec.yaml", "name: app\nworkspace: [packages/**]\n")
    member = tmp_path / "packages/sub/member"
    _write(member, "pubspec.yaml", "name: member\nresolution: workspace\n")
    assert capture_flutter_inputs(tmp_path, [source]) is not None
    iterdir = Path.iterdir

    def scan(path: Path):
        if path == member.parent:
            raise PermissionError(path)
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", scan)
    assert capture_flutter_inputs(tmp_path, [source]) is None


def test_workspace_member_cannot_point_back_to_its_workspace(tmp_path):
    source = _package(tmp_path)
    _write(tmp_path, "pubspec.yaml", "name: app\nworkspace: [recursive]\n")
    try:
        (tmp_path / "recursive").symlink_to(tmp_path, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Cannot create a symbolic link: {error}")
    assert capture_flutter_inputs(tmp_path, [source]) is None


def test_nested_packages_and_nearer_maps_override_ancestor_package_resolution(tmp_path):
    root_source = _package(tmp_path)
    nested = tmp_path / "example"
    source = _write(nested, "lib/app.dart", "void main() {}\n")
    _write(nested, "pubspec.yaml", "name: example\n")
    first_target = _write(tmp_path, "lib/rules.yaml", "analyzer: {}\n")
    second_target = _write(nested, "config/rules.yaml", "analyzer: {}\n")
    _write(nested, "lib/analysis_options.yaml", "include: package:app/rules.yaml\n")
    files = [root_source, source]
    inherited = capture_flutter_inputs(tmp_path, files)
    assert inherited is not None
    first_target.write_text("analyzer: {}\n# changed\n", encoding="utf-8")
    changed = capture_flutter_inputs(tmp_path, files)
    assert changed is not None and changed != inherited

    local_map = _package_map(nested, {"name": "app", "rootUri": "../", "packageUri": "config"})
    overridden = capture_flutter_inputs(tmp_path, files)
    assert overridden is not None and overridden != changed
    first_target.write_text("analyzer: {}\n", encoding="utf-8")
    assert capture_flutter_inputs(tmp_path, files) == overridden
    second_target.write_text("analyzer: {}\n# changed\n", encoding="utf-8")
    assert capture_flutter_inputs(tmp_path, files) not in (None, overridden)
    local_map.unlink()
    assert capture_flutter_inputs(tmp_path, files) == inherited


def test_scalar_and_list_includes_resolve_relative_file_and_package_uris(tmp_path):
    root = tmp_path / "app"
    source = _package(root)
    dependency = tmp_path / "shared package"
    first = _write(dependency, "configs/first.yaml", "include: ./common.yaml\n")
    common = _write(dependency, "configs/common.yaml", "analyzer: {}\n")
    local = _write(root, "rules/base.yaml", f"include: '{common.as_uri()}'\n")
    _write(root, "analysis_options.yaml",
           f"include: [rules/{local.name}, package:shared/first.yaml]\n")
    _package_map(root, {"name": "shared", "rootUri": dependency.as_uri(), "packageUri": "configs/"})
    initial = capture_flutter_inputs(root, [source])
    assert initial is not None

    common.write_text("analyzer: {}\n# changed\n", encoding="utf-8")
    updated = capture_flutter_inputs(root, [source])
    assert updated is not None and updated != initial
    first.write_text("include: missing.yaml\n", encoding="utf-8")
    assert capture_flutter_inputs(root, [source]) is None


def test_inherited_options_can_resolve_different_targets_in_nested_contexts(tmp_path):
    root_source = _package(tmp_path)
    nested = tmp_path / "example"
    nested_source = _package(nested, "example")
    _package_map(nested, {"name": "app", "rootUri": "../", "packageUri": "lib/"})
    _write(tmp_path, "analysis_options.yaml", "include: package:app/options.yaml\n")
    _write(tmp_path, "lib/options.yaml", "analyzer: {}\n")
    nested_target = _write(nested, "lib/options.yaml", "analyzer: {}\n")
    files = [root_source, nested_source]
    original = capture_flutter_inputs(tmp_path, files)
    assert original is not None

    nested_target.write_text("analyzer: {}\n# changed\n", encoding="utf-8")
    assert capture_flutter_inputs(tmp_path, files) not in (None, original)
    nested_target.unlink()
    assert capture_flutter_inputs(tmp_path, files) is None


def test_include_link_retarget_changes_fingerprint_with_identical_bytes(tmp_path):
    source = _package(tmp_path)
    _write(tmp_path, "analysis_options.yaml", "include: config.yaml\n")
    first = _write(tmp_path, "first.yaml", "analyzer: {}\n")
    second = _write(tmp_path, "second.yaml", "analyzer: {}\n")
    link = tmp_path / "config.yaml"
    try:
        link.symlink_to(first)
    except OSError as error:
        pytest.skip(f"Cannot create a symbolic link: {error}")
    original = capture_flutter_inputs(tmp_path, [source])
    assert original is not None

    link.unlink()
    link.symlink_to(second)
    assert capture_flutter_inputs(tmp_path, [source]) not in (None, original)
    second.unlink()
    assert capture_flutter_inputs(tmp_path, [source]) is None


def test_unreadable_required_include_is_unavailable(tmp_path, monkeypatch):
    source = _package(tmp_path)
    _write(tmp_path, "analysis_options.yaml", "include: config.yaml\n")
    target = _write(tmp_path, "config.yaml", "analyzer: {}\n")
    assert capture_flutter_inputs(tmp_path, [source]) is not None
    read_bytes = Path.read_bytes

    def read(path: Path) -> bytes:
        if path == target:
            raise PermissionError(path)
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    assert capture_flutter_inputs(tmp_path, [source]) is None


@pytest.mark.parametrize("body", [
    "{",
    '{"configVersion": true, "packages": []}',
    '{"configVersion": 3, "packages": []}',
    '{"configVersion": 2, "packages": {}}',
    '{"configVersion": 2, "packages": [], "packages": []}',
    '{"configVersion": 2, "packages": [{"name": "app"}]}',
    '{"configVersion": 2, "packages": [{"name": "app", "rootUri": "https://example.com/"}]}',
    '{"configVersion": 2, "packages": [{"name": "app", "rootUri": "../", "packageUri": "../"}]}',
    '{"configVersion": 2, "packages": [{"name": "app", "rootUri": "../", "languageVersion": 3}]}',
])
def test_malformed_or_unsupported_package_map_is_unavailable(tmp_path, body):
    source = _package(tmp_path)
    _write(tmp_path, ".dart_tool/package_config.json", body)
    assert capture_flutter_inputs(tmp_path, [source]) is None


def test_duplicate_package_names_are_ambiguous(tmp_path):
    source = _package(tmp_path)
    _package_map(tmp_path, {"name": "app", "rootUri": "../"},
                 {"name": "app", "rootUri": "../lib/"})
    assert capture_flutter_inputs(tmp_path, [source]) is None


@pytest.mark.parametrize("body", [
    "include: [",
    "include: {path: config.yaml}",
    "include: null",
    "include: [config.yaml, 1]",
    "include: https://example.com/tool.yaml",
    "include: package:missing/tool.yaml",
    "include: missing.yaml\ninclude: config.yaml",
    "include: config.yaml",
    "!!python/object/apply:builtins.str [x]",
])
def test_unresolved_or_ambiguous_options_are_unavailable(tmp_path, body):
    source = _package(tmp_path)
    (tmp_path / "config.yaml").mkdir()
    _write(tmp_path, "analysis_options.yaml", body)
    assert capture_flutter_inputs(tmp_path, [source]) is None


def test_transitive_include_cycle_is_unavailable(tmp_path):
    source = _package(tmp_path)
    options = _write(tmp_path, "analysis_options.yaml", "include: config.yaml\n")
    _write(tmp_path, "config.yaml", f"include: [{options.as_uri()}]\n")
    assert capture_flutter_inputs(tmp_path, [source]) is None
