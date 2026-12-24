"""Folder selection for filtered dart_code_linter runs."""

from pathlib import Path

from rules.dart_code_linter_scope import select_analysis_scope


def test_unfiltered_scope_keeps_the_configured_analysis_directory(tmp_path: Path) -> None:
    scope = select_analysis_scope(None, "lib", tmp_path)

    assert scope.filtered is False
    assert scope.files is None
    assert scope.directories == (tmp_path / "lib",)


def test_filtered_scope_uses_unique_parent_directories_inside_analyze_path(tmp_path: Path) -> None:
    lib = tmp_path / "lib"
    files = [lib / "feature" / "a.dart", lib / "feature" / "nested" / "b.dart",
             lib / "other" / "c.dart", tmp_path / "lib_extra" / "d.dart"]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    scope = select_analysis_scope(files, "lib", tmp_path)

    assert scope.filtered is True
    assert scope.files == tuple(path.resolve() for path in files[:3])
    assert scope.directories == ((lib / "feature").resolve(), (lib / "other").resolve())


def test_empty_filtered_scope_is_distinct_from_unfiltered_scope(tmp_path: Path) -> None:
    scope = select_analysis_scope([], "lib", tmp_path)

    assert scope.filtered is True
    assert scope.files == ()
    assert scope.directories == ()


def test_files_outside_configured_analysis_path_do_not_expand_scope(tmp_path: Path) -> None:
    outside = tmp_path / "lib_extra" / "a.dart"
    outside.parent.mkdir()
    outside.touch()

    scope = select_analysis_scope([outside], "lib", tmp_path)

    assert scope.files == ()
    assert scope.directories == ()


def test_file_directly_under_lib_selects_lib_tree(tmp_path: Path) -> None:
    file_path = tmp_path / "lib" / "root.dart"
    file_path.parent.mkdir()
    file_path.touch()

    scope = select_analysis_scope([file_path], "lib", tmp_path)

    assert scope.directories == ((tmp_path / "lib").resolve(),)


def test_custom_absolute_analysis_path_and_option_like_directory(tmp_path: Path) -> None:
    analyze_path = tmp_path / "-custom path-ø"
    file_path = analyze_path / "a.dart"
    file_path.parent.mkdir()
    file_path.touch()

    scope = select_analysis_scope([file_path], str(analyze_path), tmp_path)

    assert scope.directories == (analyze_path.resolve(),)
    assert scope.command_paths(tmp_path) == ("./-custom path-ø",)


def test_nested_analysis_options_broaden_to_the_folder_above_them(tmp_path: Path) -> None:
    lib = tmp_path / "lib"
    nested = lib / "feature" / "own_options" / "deep" / "a.dart"
    plain = lib / "other" / "b.dart"
    for path in (nested, plain):
        path.parent.mkdir(parents=True)
        path.touch()
    for folder in (tmp_path, lib, nested.parent, nested.parent.parent):
        (folder / "analysis_options.yaml").touch()

    scope = select_analysis_scope([nested, plain], "lib", tmp_path)

    assert scope.files == (nested.resolve(), plain.resolve())
    assert scope.directories == ((lib / "feature").resolve(), (lib / "other").resolve())


def test_command_paths_use_forward_slashes(tmp_path: Path) -> None:
    file_path = tmp_path / "lib" / "feature" / "a.dart"
    file_path.parent.mkdir(parents=True)
    file_path.touch()

    assert select_analysis_scope([file_path], "lib", tmp_path).command_paths(tmp_path) == ("lib/feature",)


def test_generated_files_are_not_selected(tmp_path: Path) -> None:
    files = [tmp_path / "lib" / name for name in ("a.g.dart", "a.freezed.dart")]
    files[0].parent.mkdir()
    for path in files:
        path.touch()

    assert select_analysis_scope(files, "lib", tmp_path).directories == ()
